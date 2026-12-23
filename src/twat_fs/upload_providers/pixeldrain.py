# this_file: src/twat_fs/upload_providers/pixeldrain.py

"""
Pixeldrain.com upload provider.
A simple provider that uploads files to pixeldrain.com.
"""

from __future__ import annotations

from pathlib import Path
from typing import BinaryIO, cast, ClassVar

import requests

from twat_fs.upload_providers.protocols import ProviderClient
from twat_fs.upload_providers.provider_types import UploadResult
from twat_fs.upload_providers.utils import (
    handle_http_response,
    log_upload_attempt,
)

from twat_fs.upload_providers.simple import BaseProvider
from twat_fs.upload_providers.protocols import ProviderHelp
from twat_fs.upload_providers.utils import (
    create_provider_help,
    standard_upload_wrapper,
)

# Provider help messages using the standardized helper
PROVIDER_HELP: ProviderHelp = create_provider_help(
    setup_instructions="No setup required.",
    dependency_info="Python package: requests",
    max_size="20 GB",
    retention="~90 days after last download",
    auth_required="None",
)


class PixeldrainProvider(BaseProvider):
    """Provider for pixeldrain.com uploads"""

    PROVIDER_HELP: ClassVar[ProviderHelp] = PROVIDER_HELP
    provider_name: str = "pixeldrain"

    def __init__(self) -> None:
        """Initialize the Pixeldrain provider."""
        self.provider_name = "pixeldrain"
        self.upload_url = "https://pixeldrain.com/api/file/"

    def _process_response(self, response: requests.Response) -> str:
        """Process the HTTP response from Pixeldrain."""
        handle_http_response(response, self.provider_name)
        data = response.json()
        if not data or not data.get("id"):
            msg = "Missing file ID in Pixeldrain response"
            raise ValueError(msg)
        return f"https://pixeldrain.com/u/{data['id']}"

    def _do_upload(self, file: BinaryIO) -> str:
        """Submit one PUT. A missing response cannot establish whether the file was stored."""
        response = requests.put(
            f"{self.upload_url}{Path(file.name).name}",
            data=file,
            headers={"Content-Type": "application/octet-stream", "User-Agent": "twat-fs/1.0"},
            timeout=60,
            allow_redirects=False,
        )
        return self._process_response(response)

    def upload_file_impl(self, file: BinaryIO) -> UploadResult:
        """
        Implement the actual file upload logic.

        Args:
            file: Open file handle to upload

        Returns:
            UploadResult containing the URL and status
        """
        url = self._do_upload(file)

        # Log success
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
                "raw_response": {"id": url.split("/")[-1]},
            },
        )

    @classmethod
    def get_credentials(cls) -> None:
        """Simple providers don't need credentials"""
        return None

    @classmethod
    def get_provider(cls) -> ProviderClient | None:
        """Initialize and return the provider client."""
        return cast(ProviderClient, cls())

    def _get_file_url(self, file_id: str | None) -> str | None:
        """Get the URL for a file ID."""
        if not file_id:
            return None
        return f"https://pixeldrain.com/u/{file_id}"


# Module-level functions to implement the Provider protocol
def get_credentials() -> None:
    """Simple providers don't need credentials"""
    return PixeldrainProvider.get_credentials()


def get_provider() -> ProviderClient | None:
    """Return an instance of the provider"""
    return PixeldrainProvider.get_provider()


def upload_file(
    local_path: str | Path,
    remote_path: str | Path | None = None,
    *,
    unique: bool = False,
    force: bool = False,
    upload_path: str | None = None,
) -> UploadResult:
    """Upload a file and return its URL."""
    return standard_upload_wrapper(
        get_provider(),
        "pixeldrain",
        local_path,
        remote_path,
        unique=unique,
        force=force,
        upload_path=upload_path,
    )
