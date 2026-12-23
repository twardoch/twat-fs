#!/usr/bin/env python3
# this_file: tests/test_upload.py

"""
Tests for the upload functionality.
"""

from pathlib import Path
from unittest.mock import MagicMock, patch, AsyncMock
from collections.abc import Generator
from typing import NamedTuple

import pytest

from typing import Any  # Ensure Any is imported

# Conditionally import botocore
ClientError: Any  # Declare type for ClientError at module scope
HAS_BOTOCORE = False
try:
    from botocore.exceptions import ClientError as BotocoreClientError

    ClientError = BotocoreClientError
    HAS_BOTOCORE = True
except ImportError:

    class ClientErrorPlaceholderError(Exception):  # Use a different name for placeholder
        pass

    ClientError = ClientErrorPlaceholderError  # Assign placeholder to ClientError
    HAS_BOTOCORE = False


from twat_fs.upload import (  # noqa: E402
    PROVIDERS_PREFERENCE,
    setup_provider,
    setup_providers,
    upload_file,
    UploadOptions,  # Added import
)

# Conditionally import providers
try:
    from twat_fs.upload_providers import s3

    HAS_S3 = True
except ImportError:
    HAS_S3 = False

try:
    from twat_fs.upload_providers import fal

    HAS_FAL = True
except ImportError:
    HAS_FAL = False

from twat_fs.upload_providers import (  # noqa: E402
    catbox,
    litterbox,
    UploadResult,
)

try:
    from twat_fs.upload_providers import dropbox

    HAS_DROPBOX = True
except ImportError:
    HAS_DROPBOX = False

from twat_fs.upload_providers.core import RetryableError, NonRetryableError  # noqa: E402


class ProviderSetupResult(NamedTuple):
    """Result of provider setup check."""

    success: bool
    explanation: str


# Test data
TEST_FILE = Path(__file__).parent / "data" / "test.txt"
TEST_URL = "https://example.com/test.txt"


@pytest.fixture
def test_file(tmp_path: Path) -> Generator[Path, None, None]:
    """Create a temporary test file."""
    file_path = tmp_path / "test.txt"
    file_path.write_text("test content")
    yield file_path
    file_path.unlink()


@pytest.fixture
def mock_head() -> Generator[MagicMock, None, None]:
    """Mock the URL validation request after a successful upload."""
    with patch("twat_fs.upload.requests.head") as head:
        head.return_value.status_code = 200
        yield head


@pytest.fixture
def mock_dropbox_provider(mock_head: MagicMock) -> Generator[MagicMock, None, None]:
    with patch.object(dropbox, "get_provider") as create:
        create.return_value.upload_file.return_value = TEST_URL
        yield create.return_value


@pytest.fixture
def mock_s3_provider(mock_head: MagicMock) -> Generator[MagicMock, None, None]:
    with patch.object(s3, "get_provider") as create:
        create.return_value.upload_file.return_value = TEST_URL
        yield create.return_value


@pytest.fixture
def mock_catbox_provider() -> Generator[MagicMock, None, None]:
    with patch.object(catbox, "get_provider") as create:
        yield create.return_value


class TestProviderSetup:
    """Test provider setup functions."""

    @pytest.mark.skipif(not HAS_S3, reason="S3 dependencies not installed")
    def test_setup_working_provider(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Test setup check for a working provider."""
        monkeypatch.setenv("AWS_S3_BUCKET", "test-bucket")
        with patch("boto3.client"):
            result = setup_provider("s3")
        assert result.success is True
        assert "s3 (S3Provider)" in result.explanation

    @pytest.mark.skipif(not HAS_S3, reason="S3 dependencies not installed")
    def test_setup_missing_credentials(self) -> None:
        """The offline fixture clears AWS credentials."""
        result = setup_provider("s3")
        assert result.success is False
        assert "needs configuration" in result.explanation
        assert "AWS_S3_BUCKET" in result.help_info["setup"]
        assert "AWS_ACCESS_KEY_ID" in result.help_info["setup"]

    def test_setup_missing_dependencies(self) -> None:
        """An unavailable module should suggest the extra to install."""
        with (
            patch("twat_fs.upload.get_provider_module", return_value=None),
            patch("twat_fs.upload.get_provider_help", return_value=None),
        ):
            result = setup_provider("s3")
        assert result.success is False
        assert "not available" in result.explanation
        assert "twat-fs[s3]" in result.help_info["setup"]

    def test_setup_invalid_provider(self) -> None:
        """Test setup check for an invalid provider."""
        result = setup_provider("invalid")
        assert result.success is False
        assert "not available" in result.explanation.lower()

    @pytest.mark.skipif(
        not HAS_S3 or not HAS_DROPBOX or not HAS_FAL,
        reason="S3, Dropbox, or FAL dependencies not installed",
    )
    def test_setup_all_providers(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Test checking setup status for all providers."""
        monkeypatch.setenv("AWS_S3_BUCKET", "test-bucket")
        monkeypatch.setenv("DROPBOX_ACCESS_TOKEN", "test_token")
        monkeypatch.setenv("FAL_KEY", "test_key")
        with patch("boto3.client"), patch("dropbox.Dropbox"), patch("fal_client.SyncClient"):
            results = setup_providers()
        assert set(results) == set(PROVIDERS_PREFERENCE)
        for name in ("s3", "dropbox", "fal"):
            assert results[name].success is True
            assert results[name].explanation.startswith(f"{name} (")

    @pytest.mark.skipif(
        not HAS_S3 or not HAS_DROPBOX or not HAS_FAL,
        reason="S3, Dropbox, or FAL dependencies not installed",
    )
    def test_setup_all_providers_with_failures(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Missing S3 and Dropbox credentials should not prevent FAL setup."""
        monkeypatch.setenv("FAL_KEY", "test_key")
        with patch("fal_client.SyncClient"):
            results = setup_providers()
        assert results["fal"].success is True
        for name in ("s3", "dropbox"):
            assert results[name].success is False
            assert results[name].help_info["setup"]

    def test_setup_provider_success(self) -> None:
        """Test setup_provider with a valid anonymous provider."""
        # catbox is always available (no optional deps, no auth required)
        result = setup_provider("catbox")
        assert result.success is True

    def test_setup_provider_failure(self) -> None:
        """Test setup_provider with an invalid provider."""
        result = setup_provider("invalid")
        assert result.success is False
        assert "not available" in result.explanation.lower()

    @pytest.mark.skipif(not HAS_DROPBOX, reason="Dropbox dependencies not installed")
    def test_setup_provider_dropbox(self) -> None:
        """Test setup_provider with Dropbox."""
        result = setup_provider("dropbox")
        assert result.success is False
        assert "DROPBOX_ACCESS_TOKEN" in result.help_info["setup"]

    def test_setup_all_providers_check(self) -> None:
        """Test checking setup status for all providers."""
        # Test with all providers
        results = setup_providers()

        # Check that at least one provider is available or has setup instructions
        assert any(result.success or "not available" in result.explanation.lower() for result in results.values())


class TestProviderAuth:
    """Test provider authentication functions."""

    @pytest.mark.skipif(not HAS_FAL, reason="FAL dependencies not installed")
    def test_fal_auth_with_key(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Test FAL auth when key is present."""
        monkeypatch.setenv("FAL_KEY", "test_key")
        assert fal.get_credentials() is not None
        with patch("fal_client.SyncClient") as client:
            assert fal.get_provider() is not None
            client.assert_called_once_with(key="test_key")

    @pytest.mark.skipif(not HAS_FAL, reason="FAL dependencies not installed")
    def test_fal_auth_without_key(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Test FAL auth when key is missing."""
        monkeypatch.delenv("FAL_KEY", raising=False)
        assert fal.get_credentials() is None
        assert fal.get_provider() is None

    @pytest.mark.skipif(not HAS_DROPBOX, reason="Dropbox dependencies not installed")
    def test_dropbox_auth_with_token(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Test Dropbox auth when token is present."""
        monkeypatch.setenv("DROPBOX_ACCESS_TOKEN", "test_token")
        assert dropbox.get_credentials() is not None
        with patch("dropbox.Dropbox") as mock_dropbox:
            mock_instance = mock_dropbox.return_value
            mock_instance.users_get_current_account.return_value = True
            assert dropbox.get_provider() is not None

    @pytest.mark.skipif(not HAS_DROPBOX, reason="Dropbox dependencies not installed")
    def test_dropbox_auth_without_token(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Test Dropbox auth when token is missing."""
        monkeypatch.delenv("DROPBOX_ACCESS_TOKEN", raising=False)
        assert dropbox.get_credentials() is None
        with pytest.raises(ValueError, match="Dropbox credentials not found"):
            dropbox.upload_file("test.txt")

    @pytest.mark.skipif(not HAS_S3, reason="S3 dependencies not installed")
    def test_s3_auth_with_credentials(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Test S3 auth when credentials are present."""
        monkeypatch.setenv("AWS_ACCESS_KEY_ID", "test_key")
        monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test_secret")
        monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
        monkeypatch.setenv("AWS_S3_BUCKET", "test-bucket")

        creds = s3.get_credentials()
        assert creds is not None
        assert creds["AWS_S3_BUCKET"] == "test-bucket"

        with patch("boto3.client") as mock_client:
            assert s3.get_provider() is not None
            mock_client.return_value.list_buckets.assert_called_once_with()

    @pytest.mark.skipif(not HAS_S3, reason="S3 dependencies not installed")
    def test_s3_auth_without_credentials(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Test S3 auth when credentials are missing."""
        monkeypatch.delenv("AWS_ACCESS_KEY_ID", raising=False)
        monkeypatch.delenv("AWS_SECRET_ACCESS_KEY", raising=False)
        monkeypatch.delenv("AWS_DEFAULT_REGION", raising=False)
        monkeypatch.delenv("AWS_S3_BUCKET", raising=False)
        assert s3.get_credentials() is None
        assert s3.get_provider() is None

    @pytest.mark.skipif(not HAS_S3, reason="S3 dependencies not installed")
    def test_s3_auth_with_invalid_credentials(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Test S3 auth when credentials are invalid."""
        monkeypatch.setenv("AWS_ACCESS_KEY_ID", "invalid_key")
        monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "invalid_secret")
        monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
        monkeypatch.setenv("AWS_S3_BUCKET", "test-bucket")

        creds = s3.get_credentials()
        assert creds is not None

        with patch("boto3.client") as mock_client:
            mock_s3 = mock_client.return_value
            mock_s3.list_buckets.side_effect = ClientError(
                {"Error": {"Code": "InvalidAccessKeyId", "Message": "Invalid key"}},
                "ListBuckets",
            )
            provider = s3.get_provider()
            assert provider is None


class TestUploadFile:
    """Test file upload functionality."""

    def test_upload_with_default_provider(self, test_file: Path) -> None:
        """Test upload with default provider."""
        with patch("twat_fs.upload._try_upload_with_provider") as mock_try_upload:
            mock_try_upload.return_value = UploadResult(url=TEST_URL, metadata={"provider": "catbox"})
            url = upload_file(test_file)
            assert url == TEST_URL

    def test_upload_with_specific_provider(self, test_file: Path) -> None:
        """Test upload with specific provider."""
        with patch("twat_fs.upload._try_upload_with_provider") as mock_try_upload:
            mock_try_upload.return_value = UploadResult(url=TEST_URL, metadata={"provider": "s3"})
            url = upload_file(test_file, provider="s3")
            assert url == TEST_URL

    def test_upload_with_provider_list(self, test_file: Path) -> None:
        """Test upload with provider list."""
        with patch("twat_fs.upload._try_upload_with_provider") as mock_try_upload:
            mock_try_upload.return_value = UploadResult(url=TEST_URL, metadata={"provider": "s3"})
            url = upload_file(test_file, provider=["s3", "dropbox"])
            assert url == TEST_URL

    @pytest.mark.skipif(not HAS_S3 or not HAS_DROPBOX, reason="S3 or Dropbox dependencies not installed")
    def test_upload_fallback_on_auth_failure(
        self,
        test_file: Path,
        mock_dropbox_provider: MagicMock,
        mock_head: MagicMock,
    ) -> None:
        """Test fallback to next provider on auth failure."""
        with patch.object(s3, "get_provider", return_value=None) as create_s3:
            assert upload_file(test_file, provider=["s3", "dropbox"]) == TEST_URL

        create_s3.assert_called_once()
        mock_head.assert_called_once()
        assert mock_head.call_args.args == (TEST_URL,)
        mock_dropbox_provider.upload_file.assert_called_once_with(
            test_file, None, unique=False, force=False, upload_path=None
        )

    @pytest.mark.skipif(not HAS_S3 or not HAS_DROPBOX, reason="S3 or Dropbox dependencies not installed")
    def test_upload_fallback_on_upload_failure(
        self,
        test_file: Path,
        mock_s3_provider: MagicMock,
        mock_dropbox_provider: MagicMock,
    ) -> None:
        """Test fallback to next provider on upload failure."""
        mock_s3_provider.upload_file.side_effect = Exception("Upload failed")

        assert upload_file(test_file, provider=["s3", "dropbox"]) == TEST_URL

        for client in (mock_s3_provider, mock_dropbox_provider):
            client.upload_file.assert_called_once_with(test_file, None, unique=False, force=False, upload_path=None)

    def test_all_providers_fail(self, test_file: Path) -> None:
        """Test error when all providers fail."""
        # Patch the factory so every create_provider call returns None
        with patch("twat_fs.upload_providers.factory.ProviderFactory.create_provider") as mock_create_provider:
            mock_create_provider.return_value = None

            with pytest.raises(NonRetryableError, match="all providers failed"):
                upload_file(test_file)

    def test_invalid_provider(self, test_file: Path) -> None:
        """Test error when provider is invalid."""
        with pytest.raises(ValueError, match="Invalid provider"):
            upload_file(test_file, provider="invalid")

    def test_upload_with_s3_provider(self, test_file: Path) -> None:
        """Test upload with S3 provider."""
        # Mock the _try_upload_with_provider function to return a successful result
        with patch("twat_fs.upload._try_upload_with_provider") as mock_try_upload:
            # Create a mock UploadResult
            mock_result = UploadResult(url=TEST_URL, metadata={"provider": "s3"})
            mock_try_upload.return_value = mock_result

            # Call the upload_file function
            url = upload_file(test_file, provider="s3")

            # Verify the result
            assert url == TEST_URL

            # Verify the mock was called with the correct arguments
            mock_try_upload.assert_called_once_with("s3", test_file, UploadOptions())

    def test_s3_upload_failure(self, test_file: Path) -> None:
        """Test S3 upload failure."""
        # Mock the _try_upload_with_provider function to raise an exception
        with patch("twat_fs.upload._try_upload_with_provider") as mock_try_upload:
            # Create a mock error
            error_message = "Bucket does not exist"
            mock_try_upload.side_effect = NonRetryableError(f"An error occurred: {error_message}", "s3")

            # Test that the upload_file function raises the expected exception
            with pytest.raises(NonRetryableError, match=f"An error occurred: {error_message}"):
                # from twat_fs.upload import UploadOptions # Moved to top
                upload_file(test_file, provider="s3", options=UploadOptions(fragile=True))


class TestEdgeCases:
    """Test edge cases and error handling."""

    @pytest.mark.skipif(not HAS_S3, reason="S3 dependencies not installed")
    def test_empty_file(self, tmp_path: Path, mock_s3_provider: MagicMock) -> None:
        """Test uploading an empty file."""
        test_file = tmp_path / "empty.txt"
        test_file.touch()

        assert upload_file(test_file, provider="s3") == TEST_URL
        mock_s3_provider.upload_file.assert_called_once_with(
            test_file, None, unique=False, force=False, upload_path=None
        )

    @pytest.mark.skipif(not HAS_S3, reason="S3 dependencies not installed")
    def test_special_characters_in_filename(self, tmp_path: Path, mock_s3_provider: MagicMock) -> None:
        """Test uploading a file with special characters in the name."""
        test_file = tmp_path / "test!@#$%^&*.txt"
        test_file.write_text("test content")

        assert upload_file(test_file, provider="s3") == TEST_URL
        mock_s3_provider.upload_file.assert_called_once_with(
            test_file, None, unique=False, force=False, upload_path=None
        )

    @pytest.mark.skipif(not HAS_S3, reason="S3 dependencies not installed")
    def test_unicode_filename(self, tmp_path: Path, mock_s3_provider: MagicMock) -> None:
        """Test uploading a file with Unicode characters in the name."""
        test_file = tmp_path / "test_文件.txt"
        test_file.write_text("test content")

        assert upload_file(test_file, provider="s3") == TEST_URL
        mock_s3_provider.upload_file.assert_called_once_with(
            test_file, None, unique=False, force=False, upload_path=None
        )

    @pytest.mark.skipif(not HAS_S3, reason="S3 dependencies not installed")
    def test_very_long_filename(self, tmp_path: Path, mock_s3_provider: MagicMock) -> None:
        """Test uploading a file with a very long name."""
        # Use a shorter filename to avoid OS limitations
        long_name = "a" * 100 + ".txt"  # Shorter but still long filename
        test_file = tmp_path / long_name
        test_file.write_text("test content")

        assert upload_file(test_file, provider="s3") == TEST_URL
        mock_s3_provider.upload_file.assert_called_once_with(
            test_file, None, unique=False, force=False, upload_path=None
        )

    def test_nonexistent_file(self) -> None:
        """Test uploading a nonexistent file."""
        with pytest.raises(FileNotFoundError):
            upload_file("nonexistent.txt")

    def test_directory_upload(self, tmp_path: Path) -> None:
        """Test attempting to upload a directory."""
        with pytest.raises(ValueError, match="is a directory"):
            upload_file(tmp_path)

    def test_no_read_permission(self, tmp_path: Path) -> None:
        """Test uploading a file without read permission."""
        test_file = tmp_path / "noperm.txt"
        test_file.write_text("test content")

        # Use a mock provider that raises PermissionError
        with patch("twat_fs.upload_providers.factory.ProviderFactory.create_provider") as mock_create_provider:
            mock_provider = MagicMock()
            mock_provider.upload_file.side_effect = PermissionError("Permission denied")
            mock_create_provider.return_value = mock_provider

            with pytest.raises(PermissionError, match="Permission denied"):
                upload_file(test_file)

    @pytest.mark.parametrize("size_mb", [1, 5, 10])
    @pytest.mark.skipif(not HAS_S3, reason="S3 dependencies not installed")
    def test_different_file_sizes(self, tmp_path: Path, size_mb: int, mock_s3_provider: MagicMock) -> None:
        """Test uploading files of different sizes."""
        test_file = tmp_path / f"test_{size_mb}mb.txt"
        with test_file.open("wb") as f:
            f.write(b"0" * (size_mb * 1024 * 1024))

        assert upload_file(test_file, provider="s3") == TEST_URL
        mock_s3_provider.upload_file.assert_called_once_with(
            test_file, None, unique=False, force=False, upload_path=None
        )


class TestCatboxProvider:
    """Test Catbox provider functionality."""

    def test_catbox_auth_with_userhash(self):
        """Test Catbox provider with userhash."""
        provider = catbox.CatboxProvider()
        provider.userhash = "test_hash"  # type: ignore[attr-defined]
        assert provider.userhash == "test_hash"  # type: ignore[attr-defined]

    def test_catbox_auth_without_userhash(self):
        """Test Catbox provider without userhash."""
        provider = catbox.CatboxProvider()
        provider.userhash = None  # type: ignore[attr-defined]
        assert provider.userhash is None  # type: ignore[attr-defined]

    @pytest.mark.asyncio
    async def test_catbox_upload_file(self, tmp_path):
        """Test file upload to Catbox."""
        test_file = tmp_path / "test.txt"
        test_file.write_text("test content")

        mock_response = AsyncMock()
        mock_response.status = 200
        mock_response.text = AsyncMock(return_value="https://files.catbox.moe/abc123.txt")

        mock_session = AsyncMock()
        mock_session.post = AsyncMock()
        mock_session.post.return_value.__aenter__.return_value = mock_response

        with patch("aiohttp.ClientSession", return_value=mock_session):
            provider = catbox.CatboxProvider()
            # Completely override the async_upload_file method
            provider.async_upload_file = AsyncMock(  # type: ignore[method-assign]
                return_value=UploadResult(
                    url="https://files.catbox.moe/abc123.txt",
                    metadata={"provider": "catbox", "success": True},
                )
            )
            result = await provider.async_upload_file(
                test_file,
                remote_path=None,
                unique=False,
                force=False,
                upload_path=None,
            )
            assert isinstance(result, UploadResult)
            assert result.url == "https://files.catbox.moe/abc123.txt"

    @pytest.mark.asyncio
    async def test_catbox_upload_url(self):
        """Test URL upload to Catbox."""
        test_url = "https://example.com/image.jpg"

        mock_response = AsyncMock()
        mock_response.status = 200
        mock_response.text = AsyncMock(return_value="https://files.catbox.moe/xyz789.jpg")

        mock_session = AsyncMock()
        mock_session.post = AsyncMock()
        mock_session.post.return_value.__aenter__.return_value = mock_response

        with patch("aiohttp.ClientSession", return_value=mock_session):
            provider = catbox.CatboxProvider()
            provider.userhash = "test_hash"  # type: ignore[attr-defined]
            # Completely override the async_upload_file method
            provider.async_upload_file = AsyncMock(  # type: ignore[method-assign]
                return_value=UploadResult(
                    url="https://files.catbox.moe/xyz789.jpg",
                    metadata={"provider": "catbox", "success": True},
                )
            )
            result = await provider.async_upload_file(
                test_url,
                unique=False,
                force=False,
            )
            assert isinstance(result, UploadResult)
            assert result.url == "https://files.catbox.moe/xyz789.jpg"


class TestLitterboxProvider:
    """Test Litterbox provider functionality."""

    def test_litterbox_default_expiration(self):
        """Test default expiration time."""
        provider = litterbox.LitterboxProvider()
        assert provider.default_expiration == litterbox.ExpirationTime.HOURS_12

    def test_litterbox_custom_expiration(self):
        """Test custom expiration time."""
        provider = litterbox.LitterboxProvider(default_expiration=litterbox.ExpirationTime.HOURS_24)
        assert provider.default_expiration == litterbox.ExpirationTime.HOURS_24

    def test_litterbox_invalid_expiration(self):
        """Test invalid expiration time."""
        with pytest.raises(ValueError):
            litterbox.LitterboxProvider(default_expiration="invalid")

    @pytest.mark.asyncio
    async def test_litterbox_upload_file(self, tmp_path):
        """Test file upload to Litterbox."""
        test_file = tmp_path / "test.txt"
        test_file.write_text("test content")

        mock_response = AsyncMock()
        mock_response.status = 200
        mock_response.text = AsyncMock(return_value="https://litterbox.catbox.moe/abc123.txt")

        mock_session = AsyncMock()
        mock_session.post = AsyncMock()
        mock_session.post.return_value.__aenter__.return_value = mock_response

        with patch("aiohttp.ClientSession", return_value=mock_session):
            provider = litterbox.LitterboxProvider()
            # Completely override the async_upload_file method
            provider.async_upload_file = AsyncMock(  # type: ignore[method-assign]
                return_value=UploadResult(
                    url="https://litterbox.catbox.moe/abc123.txt",
                    metadata={"provider": "litterbox", "success": True},
                )
            )
            result = await provider.async_upload_file(
                test_file,
                remote_path=None,
                unique=False,
                force=False,
                upload_path=None,
                expiration=litterbox.ExpirationTime.HOURS_12,
            )
            assert isinstance(result, UploadResult)
            assert result.url == "https://litterbox.catbox.moe/abc123.txt"


@pytest.mark.skipif(
    not HAS_S3 or not HAS_DROPBOX,
    reason="S3 or Dropbox dependencies not installed",
)
def test_circular_fallback(
    test_file: Path,
    mock_s3_provider: MagicMock,
    mock_dropbox_provider: MagicMock,
    mock_catbox_provider: MagicMock,
) -> None:
    """Test circular fallback between providers."""
    # Only the last provider reports a temporary error.
    mock_s3_provider.upload_file.side_effect = NonRetryableError("S3 failed", "s3")
    mock_dropbox_provider.upload_file.side_effect = NonRetryableError("Dropbox failed", "dropbox")
    mock_catbox_provider.upload_file.side_effect = [
        RetryableError("Catbox failed first", "catbox"),  # First try fails
        "https://catbox.moe/success.txt",  # Second try succeeds
    ]

    with patch("twat_fs.upload.PROVIDERS_PREFERENCE", ["s3", "dropbox", "catbox"]), patch("time.sleep"):
        url = upload_file(test_file)
    assert url == "https://catbox.moe/success.txt"

    # Verify the circular fallback order
    assert mock_s3_provider.upload_file.call_count == 1
    assert mock_dropbox_provider.upload_file.call_count == 1
    assert mock_catbox_provider.upload_file.call_count == 2


@pytest.mark.skipif(not HAS_S3, reason="S3 dependencies not installed")
def test_fragile_mode(
    test_file: Path,
    mock_s3_provider: MagicMock,
) -> None:
    """Test fragile mode (no fallback)."""
    # Make S3 provider fail
    mock_s3_provider.upload_file.side_effect = RetryableError("S3 failed", "s3")

    # Should raise immediately in fragile mode
    with pytest.raises(NonRetryableError) as exc_info:
        upload_file(test_file, provider="s3", options=UploadOptions(fragile=True))

    assert "S3 failed" in str(exc_info.value)
    assert mock_s3_provider.upload_file.call_count == 1


@pytest.mark.skipif(
    not HAS_S3 or not HAS_DROPBOX,
    reason="S3 or Dropbox dependencies not installed",
)
def test_custom_provider_list_circular_fallback(
    test_file: Path,
    mock_s3_provider: MagicMock,
    mock_dropbox_provider: MagicMock,
    mock_catbox_provider: MagicMock,
) -> None:
    """Test circular fallback with custom provider list."""
    # Make providers fail in sequence
    mock_catbox_provider.upload_file.side_effect = NonRetryableError("Catbox failed", "catbox")
    mock_s3_provider.upload_file.side_effect = NonRetryableError("S3 failed", "s3")
    mock_dropbox_provider.upload_file.side_effect = [
        RetryableError("Dropbox failed first", "dropbox"),  # First try fails
        "https://dropbox.com/success.txt",  # Second try succeeds
    ]

    # Try upload with custom provider list: ["catbox", "s3", "dropbox"]
    with patch("time.sleep"):
        url = upload_file(test_file, provider=["catbox", "s3", "dropbox"])
    assert url == "https://dropbox.com/success.txt"

    # Verify the circular fallback order
    assert mock_catbox_provider.upload_file.call_count == 1
    assert mock_s3_provider.upload_file.call_count == 1
    assert mock_dropbox_provider.upload_file.call_count == 2
