# this_file: src/twat_fs/__init__.py
"""twat-fs: File system utilities for twat."""

from __future__ import annotations

from .__version__ import __version__


from twat_fs.cli import main, setup_provider, setup_providers, upload_file
from twat_fs.exceptions import (
    FileValidationError,
    ProviderAuthError,
    ProviderConfigError,
    ProviderError,
    ProviderUnavailableError,
    TwatFsError,
)
from twat_fs.upload import PROVIDERS_PREFERENCE, ProviderType

__all__ = [
    "PROVIDERS_PREFERENCE",
    "FileValidationError",
    "ProviderAuthError",
    "ProviderConfigError",
    "ProviderError",
    "ProviderType",
    "ProviderUnavailableError",
    "TwatFsError",
    "__version__",
    "main",
    "setup_provider",
    "setup_providers",
    "upload_file",
]
