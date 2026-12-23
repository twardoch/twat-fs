# this_file: src/twat_fs/upload.py

"""
Unified file-upload interface with automatic provider fallback.

``twat-fs`` can upload a file to any of its supported storage providers and
return a public URL.  Fallback requires a known pre-submission failure.

Provider categories
-------------------
*Anonymous* (no credentials needed):
    catbox, litterbox, x0at, tmpfilelink, tmpfilesorg, senditsh, www0x0,
    uguu, pixeldrain, filebin

*Authenticated* (require environment variables):
    fal (``FAL_KEY``), s3 (``AWS_S3_BUCKET`` + AWS credentials),
    dropbox (``DROPBOX_ACCESS_TOKEN``)

Main entry point
----------------
:func:`upload_file` is the only function most callers need::

    from twat_fs.upload import upload_file

    url = upload_file("report.pdf")                  # auto-selects best provider
    url = upload_file("photo.jpg", provider="catbox") # force a specific provider

Fallback behaviour
------------------
Each provider is called once. A missing provider, missing configuration or
failure to establish a connection can safely move to the next provider.
An uncertain outcome or failed verification stops the upload.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, TYPE_CHECKING  # Added cast
from dataclasses import dataclass
from enum import Enum, auto
import hashlib
import requests
import time

from loguru import logger

from twat_fs.upload_providers import (
    PROVIDERS_PREFERENCE,
    get_provider_help,
    get_provider_module,
    NonRetryableError,
    UploadResult,
    ProviderFactory,
    ProviderHelp,  # Added import
)
from twat_fs.upload_providers.core import (
    BeforeSubmissionError,
    DestinationConflictError,
    UnverifiedUploadError,
    connection_not_established,
    redact,
)
from twat_fs.upload_providers.simple import reject_destination_options

if TYPE_CHECKING:
    from collections.abc import Sequence

# Type for provider specification - can be a single provider name or a list of providers
ProviderType = str | list[str] | None


@dataclass
class UploadOptions:
    """Options for file upload operations."""

    remote_path: str | Path | None = None
    unique: bool = False
    force: bool = False
    upload_path: str | None = None
    fragile: bool = False


class ProviderStatus(Enum):
    """Status of a provider's setup."""

    READY = auto()
    NEEDS_CONFIG = auto()
    NOT_AVAILABLE = auto()


@dataclass
class ProviderInfo:
    """Information about a provider's setup status."""

    success: bool
    explanation: str
    help_info: dict[str, str]
    timing: dict[str, float] | None = None


# Removed stub for _test_provider_online, full definition is later.


def _perform_test_upload_and_validation(
    client: Any,
    test_file: Path,
    provider_name: str,
    original_hash: str,
    timing_metrics: dict[str, float],  # Base timing with start_time and read_duration
) -> tuple[bool, str, dict[str, float]]:
    """Helper to perform the upload, validation, and download verification part of the online test."""
    upload_start_time = 0.0
    upload_duration = 0.0
    validation_duration = 0.0
    url = ""

    try:
        upload_start_time = time.time()
        result = (
            client.upload_file(test_file, unique=True)
            if provider_name in ("s3", "dropbox")
            else client.upload_file(test_file)
        )
        upload_duration = time.time() - upload_start_time
        timing_metrics["upload_duration"] = upload_duration

        if not result:
            timing_metrics["end_time"] = time.time()
            timing_metrics["total_duration"] = timing_metrics["end_time"] - timing_metrics["start_time"]
            return False, "Upload failed", timing_metrics

        if isinstance(result, UploadResult):
            url = result.url
            # Potentially merge more detailed timing from provider if available
            if result.metadata.get("timing"):
                timing_metrics.update(result.metadata["timing"])
        else:
            url = result

        time.sleep(1.0)  # Propagation delay

        validation_start_time = time.time()
        response = requests.head(
            url,
            timeout=30,
            allow_redirects=True,
            headers={"User-Agent": "twat-fs/1.0"},
        )
        validation_duration = time.time() - validation_start_time
        timing_metrics["validation_duration"] = validation_duration

        if response.status_code not in (200, 201, 202, 203, 204):
            timing_metrics["end_time"] = time.time()
            timing_metrics["total_duration"] = timing_metrics["end_time"] - timing_metrics["start_time"]
            return (
                False,
                f"uploaded but unverified: {redact(url)} (HTTP {response.status_code})",
                timing_metrics,
            )

    except Exception as e:
        timing_metrics["end_time"] = time.time()
        timing_metrics["total_duration"] = timing_metrics["end_time"] - timing_metrics["start_time"]
        if isinstance(e, DestinationConflictError):
            return False, redact(e), timing_metrics
        outcome = f"uploaded but unverified: {redact(url)}" if url else "upload outcome unknown"
        return False, f"{outcome}: {redact(e)}", timing_metrics

    # Download and verify
    max_retries = 3
    retry_delay = 2.0
    last_error_message = "Download failed after retries"

    for attempt in range(max_retries):
        try:
            dl_response = requests.get(url, timeout=30)
            if dl_response.status_code == 200:
                downloaded_hash = hashlib.sha256(dl_response.content).hexdigest()
                if original_hash == downloaded_hash:
                    timing_metrics["end_time"] = time.time()
                    timing_metrics["total_duration"] = timing_metrics["end_time"] - timing_metrics["start_time"]
                    return True, "Online test passed successfully", timing_metrics
                else:
                    last_error_message = (
                        f"Content verification failed: original {original_hash}, downloaded {downloaded_hash}"
                    )
            else:
                last_error_message = f"Download failed with status {dl_response.status_code}"

            if attempt < max_retries - 1:
                time.sleep(retry_delay)
                retry_delay *= 2
        except Exception as e:
            last_error_message = f"Download attempt {attempt + 1} failed: {redact(e)}"
            if attempt < max_retries - 1:
                time.sleep(retry_delay)
                retry_delay *= 2

    timing_metrics["end_time"] = time.time()
    timing_metrics["total_duration"] = timing_metrics["end_time"] - timing_metrics["start_time"]
    return False, f"uploaded but unverified: {redact(url)} ({last_error_message})", timing_metrics


def _test_provider_online(
    provider_name: str,
) -> tuple[bool, str, dict[str, float] | None]:
    """
    Test a provider by uploading and downloading a small file.

    Args:
        provider_name: Name of the provider to test

    Returns:
        Tuple[bool, str, dict[str, float] | None]: (success, message, timing_metrics)
    """
    test_file = Path(__file__).parent / "data" / "test.jpg"
    if not test_file.exists():
        return False, f"Test file not found: {test_file}", None

    start_time = time.time()

    try:
        # Calculate original file hash
        with open(test_file, "rb") as f:
            original_hash = hashlib.sha256(f.read()).hexdigest()

        # Get the provider module and client using the factory
        provider_module = ProviderFactory.get_provider_module(provider_name)
        if not provider_module:
            return False, f"Provider module {redact(provider_name)} not found", None

        client = ProviderFactory.create_provider(provider_name)
        if not client:
            return False, f"Provider {redact(provider_name)} not configured", None

        # Track timing
        start_time = time.time()
        read_start = time.time()

        # Track file read time
        read_start_time = time.time()
        with open(test_file, "rb") as f:
            _ = f.read()  # Read file to measure read time
        read_duration = time.time() - read_start_time

        base_timing_metrics = {
            "start_time": start_time,  # Overall start time
            "read_duration": read_duration,
            "upload_duration": 0.0,
            "validation_duration": 0.0,
            "provider": float(hash(provider_name)),  # Keep provider hash for consistency if needed
            "end_time": 0.0,  # Will be set by helper or outer catch
            "total_duration": 0.0,  # Will be set by helper or outer catch
        }

        return _perform_test_upload_and_validation(client, test_file, provider_name, original_hash, base_timing_metrics)

    except Exception as e:
        # This catches errors during provider instantiation or initial file hashing
        current_time = time.time()
        final_timing_metrics: dict[str, float] = {
            "start_time": start_time,
            "end_time": current_time,
            "total_duration": current_time - start_time,
            "read_duration": 0.0,  # Could be set if read happened before error
            "upload_duration": 0.0,
            "validation_duration": 0.0,
            "provider": float(hash(provider_name)),
        }
        # Update read_duration if it was measured before exception
        if "read_duration" in locals() and "final_timing_metrics" in locals():
            final_timing_metrics["read_duration"] = read_duration

        return False, f"Unexpected error during test setup: {redact(e)}", final_timing_metrics


def _check_provider_client_readiness(  # Changed help_info type
    client: Any, provider_name: str, help_info: ProviderHelp | None
) -> ProviderInfo:
    """Checks if a provider client has the necessary upload methods."""
    provider_class = client.__class__
    has_async = hasattr(client, "async_upload_file") and not getattr(
        provider_class.async_upload_file, "__isabstractmethod__", False
    )
    has_sync = hasattr(client, "upload_file") and not getattr(provider_class.upload_file, "__isabstractmethod__", False)

    retention_note = ""
    if help_info:
        setup_info_lower = help_info.get("setup", "").lower()
        # Simplified retention note logic for brevity here, can be expanded if needed
        if "note:" in setup_info_lower:
            retention_note = setup_info_lower[setup_info_lower.find("note:") :].strip()

    explanation_base = f"{redact(provider_name)} ({type(client).__name__})" + (
        f" - {retention_note}" if retention_note else ""
    )

    if (has_async and has_sync) or has_sync:
        actual_help_info: dict[str, str]
        if help_info is None:
            actual_help_info = {}
        else:
            actual_help_info = help_info  # type: ignore[assignment]  # ProviderHelp is a TypedDict subtype of dict[str, str]
        return ProviderInfo(
            success=True,
            explanation=explanation_base,
            help_info=actual_help_info,
            timing=None,
        )
    else:
        setup_info_text = (
            help_info.get("setup", "")
            if help_info
            else "Provider methods (upload_file/async_upload_file) not correctly implemented."
        )
        return ProviderInfo(
            success=False,
            explanation=f"Provider '{redact(provider_name)}' needs configuration (method check failed).",
            help_info={"setup": setup_info_text},  # This is dict[str,str]
            timing=None,
        )


def _execute_online_test_for_setup(  # Removed hypothetical unused ignore
    provider_name: str, provider_info_initial: ProviderInfo
) -> ProviderInfo:
    """Executes online test and updates ProviderInfo."""
    online_status, message, timing = _test_provider_online(provider_name)
    if not online_status:
        return ProviderInfo(
            success=False,
            explanation=message,  # This is the error message from _test_provider_online
            help_info=provider_info_initial.help_info,  # Keep original help_info
            timing=timing,
        )
    else:
        # Successfully tested online
        updated_explanation = f"{provider_info_initial.explanation}\nOnline test passed successfully"
        # Ensure timing is a dict, not None, before updating/assigning
        final_timing = timing if timing is not None else provider_info_initial.timing
        return ProviderInfo(
            success=True,
            explanation=updated_explanation,
            help_info=provider_info_initial.help_info,
            timing=final_timing,
        )


def setup_provider(provider: str, *, verbose: bool = False, online: bool = False) -> ProviderInfo:
    """
    Check a provider's setup status and return its information.

    Args:
        provider: Name of the provider to check
        verbose: Whether to include detailed setup instructions (currently unused after refactor, but kept for API)
        online: Whether to perform an online test

    Returns:
        ProviderInfo: Provider status information
    """
    if not provider.isidentifier():
        return ProviderInfo(False, f"Invalid provider: {redact(provider)}", {})

    if provider.lower() == "simple":
        return ProviderInfo(
            success=False,
            explanation=f"Provider '{redact(provider)}' is a base class and not directly usable.",
            help_info={},
        )

    provider_module = get_provider_module(provider)
    if not provider_module:
        help_info = get_provider_help(provider)
        setup_text = help_info.get("setup", "") if help_info else _unavailable_hint(provider)
        return ProviderInfo(
            success=False,
            explanation=f"Provider '{redact(provider)}' is not available.",
            help_info={"setup": setup_text},
        )

    help_info = provider_module.PROVIDER_HELP
    try:
        # Creating a client can contact the service even before an upload.
        if online:
            client = provider_module.get_provider()
            if client:
                info = _check_provider_client_readiness(client, provider, help_info)
                return _execute_online_test_for_setup(provider, info) if info.success else info
        elif help_info.get("auth_required", "None") == "None" or provider_module.get_credentials():
            return ProviderInfo(True, f"{redact(provider)} (configured locally)", dict(help_info))

        return ProviderInfo(
            success=False,
            explanation=f"Provider '{redact(provider)}' needs configuration.",
            help_info={"setup": help_info.get("setup", "Provider needs configuration.")},
        )

    except Exception as e:
        logger.error(f"Error during setup of provider {redact(provider)}: {redact(e)}")
        setup_text = help_info.get("setup", "") if help_info else "Setup failed due to an error."
        return ProviderInfo(
            success=False,
            explanation=f"Provider '{redact(provider)}' setup failed: {redact(e)}",
            help_info={"setup": setup_text},
        )


def setup_providers(*, verbose: bool = False, online: bool = False) -> dict[str, ProviderInfo]:
    """
    Check setup status for all providers.

    Args:
        verbose: If True, print detailed status information
        online: If True, test providers by uploading a test file

    Returns:
        dict[str, ProviderInfo]: Dictionary mapping provider names to their setup status
    """
    results: dict[str, ProviderInfo] = {}

    for provider in PROVIDERS_PREFERENCE:
        result = setup_provider(provider, verbose=verbose, online=online)
        results[provider] = result

    return results


def _unavailable_hint(provider: str) -> str:
    """Say which extra to install when an optional provider cannot be imported."""
    if provider in ("dropbox", "fal", "s3"):
        return f"Install its dependencies with: uv pip install 'twat-fs[{redact(provider)}]'"
    return "Provider module not found."


def _try_upload_with_provider(
    provider_name: str,
    file_path: str | Path,
    options: UploadOptions,
) -> UploadResult:
    """Submit once. Keep verification failures distinct from connection setup failures."""
    if not ProviderFactory.get_provider_module(provider_name):
        msg = f"Provider {redact(provider_name)} not found. {_unavailable_hint(provider_name)}"
        raise BeforeSubmissionError(msg, provider_name)
    provider = ProviderFactory.create_provider(provider_name)
    if not provider:
        msg = f"Provider {redact(provider_name)} not configured"
        raise BeforeSubmissionError(msg, provider_name)

    logger.info(f"Uploading {file_path} to {redact(provider_name)}...")
    start = time.monotonic()
    result = provider.upload_file(
        file_path,
        options.remote_path,
        unique=options.unique,
        force=options.force,
        upload_path=options.upload_path,
    )
    logger.info(f"Upload to {redact(provider_name)} took {time.monotonic() - start:.2f}s")
    if isinstance(result, str):
        result = UploadResult(result)
    if not result or not result.url:
        reason = result.metadata.get("error") if result else None
        raise NonRetryableError(reason or "empty URL returned", provider_name)
    if result.metadata.get("success") is False:
        raise UnverifiedUploadError(result.url, result.metadata.get("error", "failed check"), provider_name)

    try:
        response = requests.head(result.url, timeout=30, allow_redirects=True, headers={"User-Agent": "twat-fs/1.0"})
        if response.status_code not in (200, 201, 202, 203, 204):
            msg = f"URL validation failed: HTTP {response.status_code}"
            raise ValueError(msg)
    except Exception as exc:
        raise UnverifiedUploadError(result.url, exc, provider_name) from None
    return result


def upload_file(
    file_path: str | Path,
    provider: str | Sequence[str] | None = None,
    options: UploadOptions | None = None,  # Replaces individual options
) -> str:
    """
    Upload a file using the specified provider(s) with fallback.

    Args:
        file_path: Path to the file to upload
        provider: Provider name or list of providers to try in order
        options: Upload settings. Fragile mode stops after the first failure.

    Returns:
        str: URL to the uploaded file

    Raises:
        NonRetryableError: If providers are exhausted or fragile mode stops on failure
        FileNotFoundError: If the file doesn't exist
        ValueError: If the path is a directory or the provider selection is invalid
    """
    # Validate file exists
    path = Path(file_path)
    if not path.exists():
        msg = f"File not found: {path}"
        raise FileNotFoundError(msg)
    if not path.is_file():
        msg = f"{path} is a directory"
        raise ValueError(msg)

    current_options = options or UploadOptions()

    # Determine provider list
    providers = []
    if provider is not None:
        providers = [provider] if isinstance(provider, str) else list(provider)
    else:
        providers = PROVIDERS_PREFERENCE

    # Validate providers
    if not providers:
        msg = "No providers specified"
        raise ValueError(msg)
    for p in providers:
        if p not in PROVIDERS_PREFERENCE:
            msg = f"Invalid provider: {redact(p)}"
            raise ValueError(msg)

        destination = current_options.remote_path
        if destination is None and p in ("s3", "dropbox"):
            destination = path.name  # These providers use the local name as the destination.
        reject_destination_options(p, destination, current_options.unique, current_options.force)

    for name in dict.fromkeys(providers):
        try:
            return _try_upload_with_provider(name, file_path, current_options).url
        except (DestinationConflictError, UnverifiedUploadError):
            raise
        except (FileNotFoundError, PermissionError) as exc:
            raise type(exc)(redact(exc)) from None
        except Exception as exc:
            reason = redact(exc)
            if not isinstance(exc, BeforeSubmissionError) and not connection_not_established(exc):
                msg = f"{redact(name)} upload outcome unknown: {reason}"
                raise NonRetryableError(msg, name) from None
            logger.warning(f"Provider {redact(name)} unavailable before submission: {reason}")
            if current_options.fragile:
                break

    msg = f"No provider available or all providers failed: {redact(name)}: {reason}"
    raise NonRetryableError(msg, name)
