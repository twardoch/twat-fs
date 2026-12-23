# this_file: src/twat_fs/upload_providers/dropbox.py

"""
Dropbox file upload provider.
Supports authenticated uploads to Dropbox.
"""

from __future__ import annotations

import os
import posixpath
from pathlib import Path
from typing import Any, ClassVar, cast

from typing import TypedDict, TYPE_CHECKING
from urllib import parse

import dropbox
from requests import Response
from dropbox.exceptions import AuthError
from loguru import logger
from twat_fs.upload_providers.core import DestinationConflictError, UploadError, redact, ucache

from twat_fs.upload_providers.provider_types import UploadResult
from twat_fs.upload_providers.simple import BaseProvider
from twat_fs.upload_providers.protocols import ProviderHelp, ProviderClient
from twat_fs.upload_providers.utils import (
    create_provider_help,
    destination_name,
    get_env_credentials,
    log_upload_attempt,
)

if TYPE_CHECKING:
    from twat_fs.upload_providers.provider_types import UploadResult

# Use standardized provider help format
PROVIDER_HELP: ProviderHelp = create_provider_help(
    setup_instructions="""To use Dropbox storage:
1. Create a Dropbox account if you don't have one
2. Go to https://www.dropbox.com/developers/apps
3. Create a new app or use an existing one
4. Generate an access token from the app console
5. Set the following environment variables:
   - DROPBOX_ACCESS_TOKEN: Your Dropbox access token
   Optional:
   - DROPBOX_REFRESH_TOKEN: OAuth2 refresh token
   - DROPBOX_APP_KEY: Dropbox app key
   - DROPBOX_APP_SECRET: Dropbox app secret""",
    dependency_info="""Setup requirements:
1. Install the Dropbox SDK: pip install dropbox
2. If using OAuth2:
   - Set up your redirect URI in the app console
   - Implement the OAuth2 flow to get refresh tokens""",
    max_size="150 MB",
    retention="Permanent",
    auth_required="DROPBOX_ACCESS_TOKEN env var",
)

# Constants
DEFAULT_UPLOAD_PATH = "/upload"
MAX_FILE_SIZE = 150 * 1024 * 1024  # 150MB
SMALL_FILE_THRESHOLD = 4 * 1024 * 1024  # 4MB threshold for chunked upload


class DropboxCredentials(TypedDict):
    """Type for Dropbox credentials and configuration."""

    access_token: str
    refresh_token: str | None
    app_key: str | None
    app_secret: str | None


def _reject_upload_reauthentication(response: Response, **_kwargs: Any) -> None:
    """The SDK can refresh an expired token and replay a binary POST even with retries disabled."""
    if response.status_code == 401 and "Dropbox-API-Arg" in response.request.headers:
        response.raise_for_status()


class DropboxClient(BaseProvider):
    """Wrapper around Dropbox client that implements our ProviderClient protocol."""

    PROVIDER_HELP: ClassVar[ProviderHelp] = PROVIDER_HELP
    provider_name: str = "dropbox"

    def __init__(self, credentials: DropboxCredentials) -> None:
        """Initialize the Dropbox client."""
        self.provider_name = "dropbox"
        self.credentials = credentials
        try:
            self.dbx = self._create_client()
        except Exception as e:
            msg = f"Failed to initialize Dropbox client: {e}"
            raise DropboxUploadError(msg) from None

    def _create_client(self) -> dropbox.Dropbox:
        """Create and return a Dropbox client instance."""
        session = dropbox.create_session()
        session.max_redirects = 0
        session.hooks["response"].append(_reject_upload_reauthentication)
        return dropbox.Dropbox(
            session=session,
            oauth2_access_token=self.credentials["access_token"],
            oauth2_refresh_token=self.credentials["refresh_token"],
            app_key=self.credentials["app_key"],
            max_retries_on_error=0,
            max_retries_on_rate_limit=0,
        )

    def _refresh_token_if_needed(self) -> None:
        """Refresh the access token if needed and possible."""
        try:
            # Check current token
            self.dbx.users_get_current_account()
        except AuthError as e:
            if "expired_access_token" in str(e):
                if not (self.credentials["refresh_token"] and self.credentials["app_key"]):
                    logger.debug(
                        "Cannot refresh token:\n- Missing refresh token or app key\n- Set DROPBOX_REFRESH_TOKEN and DROPBOX_APP_KEY to enable automatic refresh"
                    )
                    return
                logger.debug("Access token expired, attempting refresh")
                try:
                    self.dbx.refresh_access_token()
                except Exception as refresh_err:
                    logger.debug(f"Unable to refresh access token: {redact(refresh_err)}")
            else:
                logger.debug(f"Authentication error: {redact(e)}")

    def upload_file_impl(
        self,
        file: Any,
        remote_path: str | Path | None = None,
        *,
        force: bool = False,
        unique: bool = False,
        upload_path: str | None = DEFAULT_UPLOAD_PATH,
        **_kwargs: Any,
    ) -> UploadResult:
        """
        Implement the actual file upload logic.

        Args:
            file: Open file handle to upload
            remote_path: Optional remote path to use
            force: Whether to overwrite existing files
            unique: Whether to ensure unique filenames
            upload_path: Custom base upload path
            **kwargs: Additional arguments

        Returns:
            UploadResult containing the URL and status
        """
        try:
            path = Path(file.name)

            # Check and refresh token if needed
            self._refresh_token_if_needed()

            # Normalize paths
            actual_upload_path = DEFAULT_UPLOAD_PATH if upload_path is None else upload_path
            actual_upload_path = _normalize_path(actual_upload_path)

            # Construct full Dropbox path
            target = destination_name(path.name, remote_path, unique)
            db_path = posixpath.join(actual_upload_path, target)
            directory = posixpath.dirname(db_path)
            if directory != "/":
                _ensure_upload_directory(self.dbx, directory)

            # Check if file exists
            exists, _remote_metadata = _check_file_exists(self.dbx, db_path)
            if exists and force is not True:
                msg = f"File already exists at {db_path}. Use --force to overwrite or --unique for a new name."
                raise DropboxFileExistsError(msg)

            # Upload file based on size
            mode = dropbox.files.WriteMode.overwrite if force is True else dropbox.files.WriteMode.add
            file_size = os.path.getsize(path)
            if file_size <= SMALL_FILE_THRESHOLD:
                _upload_small_file(self.dbx, path, db_path, mode)
            else:
                _upload_large_file(self.dbx, path, db_path, SMALL_FILE_THRESHOLD, mode)

            # Get shareable URL
            url = _get_share_url(self.dbx, db_path)

            # Log successful upload
            log_upload_attempt(
                provider_name=self.provider_name,
                file_path=file.name,
                success=True,
            )

            return UploadResult(
                url=url,
                metadata={
                    "provider": self.provider_name,
                    "success": True,
                    "raw_url": url,
                },
            )

        except UploadError:
            raise
        except Exception as e:
            msg = f"Dropbox upload failed: {redact(e)}"
            raise DropboxUploadError(msg) from None

    def get_account_info(self) -> None:
        """Get account information from Dropbox."""
        try:
            self.dbx.users_get_current_account()
        except Exception as e:
            msg = f"Failed to get Dropbox account: {e}"
            raise DropboxUploadError(msg) from None

    @classmethod
    def get_credentials(cls) -> dict[str, Any] | None:
        """Get Dropbox credentials from environment variables."""
        return cls._get_credentials_cached()  # type: ignore[misc]

    @classmethod
    @ucache(maxsize=10, ttl=300)  # Memory only: credentials must never reach disk
    def _get_credentials_cached(cls) -> dict[str, Any] | None:
        """Cached implementation of get_credentials."""
        return cls._get_credentials_uncached()

    @classmethod
    def _get_credentials_uncached(cls) -> dict[str, Any] | None:
        """Uncached implementation of get_credentials."""
        required_vars = ["DROPBOX_ACCESS_TOKEN"]
        optional_vars = [
            "DROPBOX_REFRESH_TOKEN",
            "DROPBOX_APP_KEY",
            "DROPBOX_APP_SECRET",
        ]

        # Use get_env_credentials utility
        creds = get_env_credentials(required_vars, optional_vars)
        if not creds:
            return None

        return cast(
            dict[str, Any] | None,
            {
                "access_token": creds["DROPBOX_ACCESS_TOKEN"],
                "refresh_token": creds.get("DROPBOX_REFRESH_TOKEN"),
                "app_key": creds.get("DROPBOX_APP_KEY"),
                "app_secret": creds.get("DROPBOX_APP_SECRET"),
            },
        )

    @classmethod
    def get_provider(cls) -> ProviderClient | None:
        """Initialize and return a Dropbox client if credentials are available."""
        try:
            credentials = cls.get_credentials()
            if not credentials:
                return None

            client = cls(cast(DropboxCredentials, credentials))
            # Test the client by trying to get account info
            try:
                client.get_account_info()
                return cast(ProviderClient, client)
            except DropboxUploadError as e:
                if "expired_access_token" in str(e):
                    if not (credentials["refresh_token"] and credentials["app_key"]):
                        logger.warning(
                            "Dropbox token has expired and cannot be refreshed automatically.\nTo enable automatic token refresh:\n1. Set DROPBOX_REFRESH_TOKEN environment variable\n2. Set DROPBOX_APP_KEY environment variable\nFor now, please generate a new access token."
                        )
                    else:
                        logger.error("Dropbox access token has expired. Please generate a new token.")
                else:
                    logger.error(f"Dropbox authentication failed: {redact(e)}")
                return None

        except Exception as e:
            logger.error(f"Error initializing Dropbox client: {redact(e)}")
            return None


# Module-level functions to implement the Provider protocol
def get_credentials() -> dict[str, Any] | None:
    """Get Dropbox credentials from environment variables."""
    return DropboxClient.get_credentials()


def get_provider() -> ProviderClient | None:
    """Initialize and return a Dropbox client if credentials are available."""
    return DropboxClient.get_provider()


def upload_file(
    local_path: str | Path,
    remote_path: str | Path | None = None,
    *,
    force: bool = False,
    unique: bool = False,
    upload_path: str | None = DEFAULT_UPLOAD_PATH,
    **kwargs: Any,
) -> UploadResult:
    """
    Upload a file to Dropbox and return its URL.

    Args:
        local_path: Path to the file to upload
        remote_path: Optional remote path to use
        force: Whether to overwrite existing files
        unique: Whether to ensure unique filenames
        upload_path: Custom base upload path
        **kwargs: Additional arguments

    Returns:
        UploadResult: URL to the uploaded file

    Raises:
        ValueError: If credentials are invalid
        UploadError: If upload fails
    """
    client = get_provider()
    if not client:
        help_info = PROVIDER_HELP["setup"]
        msg = f"Dropbox credentials not found. {help_info}"
        raise ValueError(msg)

    return client.upload_file(
        local_path,
        remote_path,
        force=force,
        unique=unique,
        upload_path=upload_path,
        **kwargs,
    )


class DropboxUploadError(UploadError):
    """Base class for Dropbox upload errors."""


class PathConflictError(DropboxUploadError):
    """Raised when a path conflict occurs in safe mode."""


class DropboxFileExistsError(DestinationConflictError):
    """Raised when a file already exists in Dropbox."""

    def __init__(self, message: str, url: str | None = None):
        super().__init__(message)
        self.url = url


class FolderExistsError(DestinationConflictError):
    """Raised when a folder exists where a file should be uploaded."""


def _get_download_url(url: str) -> str | None:
    """
    Convert a Dropbox share URL to a direct download URL.
    Preserves existing query parameters and adds dl=1 for direct download.

    Args:
        url: The Dropbox share URL to convert

    Returns:
        str | None: Direct download URL if successful, None otherwise
    """
    try:
        parsed = parse.urlparse(url)
        # Get existing query parameters
        query = dict(parse.parse_qsl(parsed.query))
        # Add or update dl parameter
        query["dl"] = "1"
        # Reconstruct URL with updated query
        return parsed._replace(netloc="dl.dropboxusercontent.com", query=parse.urlencode(query)).geturl()
    except Exception as e:
        logger.error(f"Failed to generate download URL: {redact(e)}")
        return None


def _get_share_url(dbx: dropbox.Dropbox, db_path: str) -> str:
    """
    Get a shareable URL for a file in Dropbox.

    Args:
        dbx: Dropbox client instance
        db_path: Path to the file in Dropbox

    Returns:
        str: Direct download URL for the file

    Raises:
        DropboxUploadError: If URL creation fails
    """

    try:
        link = dbx.sharing_create_shared_link_with_settings(db_path)
    except Exception as e:
        msg = f"File uploaded but Dropbox could not create a share URL: {e}"
        raise DropboxUploadError(msg) from None
    if not link.url:
        msg = "File uploaded but Dropbox returned no share URL"
        raise DropboxUploadError(msg)
    return str(link.url).replace("?dl=0", "?dl=1").replace("&dl=0", "&dl=1")


def _ensure_upload_directory(dbx: Any, upload_path: str) -> None:
    """
    Ensure the upload directory exists.

    Args:
        dbx: Dropbox client
        upload_path: Path to ensure exists

    Raises:
        DropboxUploadError: If directory cannot be created
    """
    try:
        dbx.files_create_folder_v2(upload_path)
    except dropbox.exceptions.ApiError as e:
        if isinstance(e.error, dropbox.files.CreateFolderError) and e.error.get_path().is_conflict():
            return
        msg = f"Failed to create upload directory: {redact(e)}"
        raise DropboxUploadError(msg) from None


def _get_file_metadata(dbx: Any, db_path: str) -> dict | None:
    """
    Get metadata for a file in Dropbox.

    Args:
        dbx: Dropbox client instance
        db_path: Path to the file in Dropbox

    Returns:
        dict | None: File metadata including size if file exists, None otherwise
    """
    # import dropbox  # type: ignore # Already imported at top level

    try:
        metadata = dbx.files_get_metadata(db_path)
        if isinstance(metadata, dropbox.files.FolderMetadata):
            msg = f"Folder already exists at {db_path}. Choose a different filename."
            raise FolderExistsError(msg)
        return {
            "size": metadata.size,
            "path": metadata.path_display,
            "id": metadata.id,
        }
    except dropbox.exceptions.ApiError as e:
        if e.error.is_path() and e.error.get_path().is_not_found():
            return None
        raise


def _check_file_exists(dbx: Any, db_path: str) -> tuple[bool, dict | None]:
    """
    Check if a file exists in Dropbox and return its metadata.

    Args:
        dbx: Dropbox client instance
        db_path: Path to the file in Dropbox

    Returns:
        tuple[bool, dict | None]: (exists, metadata)
        - exists: True if file exists
        - metadata: File metadata if exists, None otherwise
    """
    try:
        if metadata := _get_file_metadata(dbx, db_path):
            return True, metadata
        return False, None
    except FolderExistsError:
        raise
    except Exception as e:
        msg = f"Error checking file existence: {redact(e)}"
        raise DropboxUploadError(msg) from None


def _upload_small_file(dbx: dropbox.Dropbox, file_path: Path, db_path: str, mode: dropbox.files.WriteMode) -> None:
    """Upload a small file to Dropbox."""
    logger.debug(f"Uploading small file: {file_path} -> {db_path}")
    try:
        with open(file_path, "rb") as f:
            dbx.files_upload(f.read(), db_path, mode=mode)
        logger.debug(f"Successfully uploaded small file: {db_path}")
    except Exception as e:
        logger.error(f"Failed to upload small file: {redact(e)}")
        msg = f"Failed to upload file: {redact(e)}"
        raise DropboxUploadError(msg) from None


def _upload_large_file(
    dbx: dropbox.Dropbox, file_path: Path, db_path: str, chunk_size: int, mode: dropbox.files.WriteMode
) -> None:
    """Upload a large file to Dropbox using chunked upload."""
    logger.debug(f"Starting chunked upload: {file_path} -> {db_path}")
    file_size = os.path.getsize(file_path)
    try:
        with open(file_path, "rb") as f:
            upload_session_start_result = dbx.files_upload_session_start(f.read(chunk_size))
            logger.debug("Upload session started")

            cursor = dropbox.files.UploadSessionCursor(
                session_id=upload_session_start_result.session_id,
                offset=f.tell(),
            )
            commit = dropbox.files.CommitInfo(path=db_path, mode=mode)

            while f.tell() < file_size:
                if (file_size - f.tell()) <= chunk_size:
                    logger.debug("Uploading final chunk")
                    dbx.files_upload_session_finish(f.read(chunk_size), cursor, commit)
                    break
                else:
                    logger.debug(f"Uploading chunk at offset {cursor.offset}")
                    dbx.files_upload_session_append_v2(f.read(chunk_size), cursor)
                    cursor.offset = f.tell()

        logger.debug(f"Successfully uploaded large file: {db_path}")
    except Exception as e:
        logger.error(f"Failed to upload large file: {redact(e)}")
        msg = f"Failed to upload file: {redact(e)}"
        raise DropboxUploadError(msg) from None


def _normalize_path(path: str) -> str:
    """
    Normalize a path for Dropbox (use forward slashes, no leading slash).

    Args:
        path: Path to normalize

    Returns:
        str: Normalized path
    """
    # Convert backslashes to forward slashes
    normalized = path.replace("\\", "/")
    # Remove leading slash if present
    normalized = normalized.lstrip("/")
    # Add leading slash back (Dropbox paths must start with slash)
    return f"/{normalized}"


def _handle_api_error(e: Any, operation: str) -> None:
    """
    Handle Dropbox API errors with proper error messages and logging.

    Args:
        e: The API error
        operation: Description of the operation that failed

    Raises:
        DropboxUploadError: With appropriate error message
    """
    # import dropbox  # type: ignore # Already imported at top level

    if isinstance(e, AuthError):
        logger.error(f"Authentication error during {operation}: {redact(e)}")
        msg = "Authentication failed. Please check your access token or refresh your credentials."
        raise DropboxUploadError(msg) from None
    elif isinstance(e, dropbox.exceptions.ApiError):
        if e.error.is_path():
            path_error = e.error.get_path()
            if path_error.is_not_found():
                logger.error(f"Path not found during {operation}: {redact(e)}")
                msg = f"Path not found: {redact(path_error)}"
                raise DropboxUploadError(msg) from None
            elif path_error.is_not_file():
                logger.error(f"Not a file error during {operation}: {redact(e)}")
                msg = f"Not a file: {redact(path_error)}"
                raise DropboxUploadError(msg) from None
            elif path_error.is_conflict():
                logger.error(f"Path conflict during {operation}: {redact(e)}")
                msg = f"Path conflict: {redact(path_error)}"
                raise DropboxUploadError(msg) from None
        logger.error(f"API error during {operation}: {redact(e)}")
        msg = f"Dropbox API error: {redact(e)}"
        raise DropboxUploadError(msg) from None
    else:
        logger.error(f"Unexpected error during {operation}: {redact(e)}")
        msg = f"Unexpected error: {redact(e)}"
        raise DropboxUploadError(msg) from None
