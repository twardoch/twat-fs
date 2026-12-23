# this_file: src/twat_fs/upload_providers/fal.py

"""
FAL provider for file uploads.
This module provides functionality to upload files to FAL's storage service.
"""

from __future__ import annotations
from typing import Any, BinaryIO, ClassVar, cast
from pathlib import Path

import fal_client
from loguru import logger

from twat_fs.upload_providers.protocols import ProviderClient, ProviderHelp
from twat_fs.upload_providers.simple import BaseProvider
from twat_fs.upload_providers.core import (
    redact,
    NonRetryableError,
    convert_to_upload_result,
)
from twat_fs.upload_providers.utils import (
    create_provider_help,
    get_env_credentials,
    log_upload_attempt,
    standard_upload_wrapper,
)
from twat_fs.upload_providers.provider_types import UploadResult

# Provider-specific help messages
PROVIDER_HELP: ProviderHelp = create_provider_help(
    setup_instructions="""To use FAL storage:
1. Create a FAL account at https://fal.ai
2. Generate an API key from your account settings
3. Set the following environment variable:
   - FAL_KEY: Your FAL API key""",
    dependency_info="""Additional setup needed:
1. Install the FAL client: pip install fal-client
2. Ensure your API key has the necessary permissions""",
    max_size="Unknown",
    retention="Unknown",
    auth_required="FAL_KEY env var",
)


class FalProvider(BaseProvider):
    """Provider for uploading files to FAL."""

    # Class variables
    PROVIDER_HELP: ClassVar[ProviderHelp] = PROVIDER_HELP
    provider_name = "fal"

    # Environment variables
    REQUIRED_ENV_VARS: ClassVar[list[str]] = ["FAL_KEY"]
    OPTIONAL_ENV_VARS: ClassVar[list[str]] = []

    def __init__(self, key: str) -> None:
        """Initialize the FAL provider with the given API key."""
        super().__init__()
        self.key = key
        self.client = self._create_client()

    def _create_client(self) -> Any:
        """Create and return a FAL client instance."""
        try:
            return fal_client.SyncClient(key=self.key)
        except Exception as e:
            msg = f"Failed to create FAL client: {e}"
            raise NonRetryableError(msg, self.provider_name) from None

    @classmethod
    def get_credentials(cls) -> dict[str, str] | None:
        """
        Fetch FAL credentials from environment.

        Returns:
            dict[str, str] | None: Dictionary with FAL key if present, None otherwise
        """
        creds = get_env_credentials(cls.REQUIRED_ENV_VARS, cls.OPTIONAL_ENV_VARS)
        if not creds:
            return None

        return {"key": creds["FAL_KEY"]}

    @classmethod
    def get_provider(cls) -> ProviderClient | None:
        """
        Initialize and return the FAL provider if credentials are present.

        Returns:
            Optional[ProviderClient]: FAL provider instance if credentials are present, None otherwise
        """
        creds = cls.get_credentials()
        if not creds:
            logger.debug("FAL_KEY not set in environment")
            return None

        try:
            # Ensure the key is a clean string by stripping whitespace
            provider = cls(key=str(creds["key"]).strip())
            return cast(ProviderClient, provider)
        except Exception as err:
            logger.warning(f"Failed to initialize FAL provider: {redact(err)}")
            return None

    def _do_upload(self, file: BinaryIO) -> str:
        """Use fal's CDN directly because SyncClient.upload_file retries and switches repositories."""
        # shortcut: the SDK exposes no public single-attempt mode, use it when available.
        with self.client._get_cdn_client() as cdn:
            response = cdn.post(
                "https://v3.fal.media/files/upload",
                content=file,
                headers={"Content-Type": "application/octet-stream"},
                follow_redirects=False,
            )
        if not 200 <= response.status_code < 300:
            msg = f"FAL upload returned status {response.status_code}"
            raise NonRetryableError(msg, self.provider_name)
        url = response.json().get("access_url")
        if not isinstance(url, str) or not url.strip():
            msg = "FAL upload returned no URL"
            raise NonRetryableError(msg, self.provider_name)
        return url.strip()

    def upload_file_impl(self, file: BinaryIO) -> UploadResult:
        """
        Implement the actual file upload logic.

        Args:
            file: Open file handle to upload

        Returns:
            UploadResult: Upload result with URL and metadata

        Raises:
            NonRetryableError: If the upload outcome is unknown
        """
        url = self._do_upload(file)
        log_upload_attempt(self.provider_name, file.name, success=True)

        return convert_to_upload_result(
            url,
            metadata={
                "provider": self.provider_name,
                "success": True,
            },
        )


# Module-level functions that delegate to the FalProvider class
def get_credentials() -> dict[str, str] | None:
    """
    Get FAL credentials from environment.
    Delegates to FalProvider.get_credentials().
    """
    return FalProvider.get_credentials()


def get_provider() -> ProviderClient | None:
    """
    Initialize and return the FAL provider if credentials are present.
    Delegates to FalProvider.get_provider().
    """
    return FalProvider.get_provider()


def upload_file(
    local_path: str | Path,
    remote_path: str | Path | None = None,
    *,
    unique: bool = False,
    force: bool = False,
    upload_path: str | None = None,
) -> UploadResult:
    """
    Upload a file using FAL.

    Args:
        local_path: Path to the file to upload
        remote_path: Unsupported by this provider
        unique: Unsupported by this provider
        force: Unsupported by this provider
        upload_path: Base path for uploads (ignored for FAL)

    Returns:
        UploadResult: Upload result with URL and metadata

    Raises:
        FileNotFoundError: If the file doesn't exist
        NonRetryableError: For permanent failures
        ValueError: If provider initialization fails
    """
    return standard_upload_wrapper(
        provider=get_provider(),
        provider_name="fal",
        local_path=local_path,
        remote_path=remote_path,
        unique=unique,
        force=force,
        upload_path=upload_path,
    )
