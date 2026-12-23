# this_file: tests/test_provider_safety.py
"""Exercise each upload transport offline, including hidden replay paths."""

from importlib import import_module
from pathlib import Path
from runpy import run_path
from unittest.mock import MagicMock, patch

import pytest
import requests

from twat_fs.upload_providers import ProviderClient, litterbox
from twat_fs.upload_providers.core import NonRetryableError, UploadError


@pytest.fixture
def source(tmp_path: Path) -> Path:
    path = tmp_path / "input.txt"
    path.write_text("test")
    return path


@pytest.mark.parametrize(
    ("name", "method"),
    [
        ("filebin", "requests.put"),
        ("pixeldrain", "requests.put"),
        ("senditsh", "requests.put"),
        ("tmpfilelink", "requests.post"),
        ("tmpfilesorg", "requests.post"),
        ("uguu", "requests.post"),
        ("www0x0", "requests.post"),
        ("x0at", "requests.post"),
        ("catbox", "aiohttp.ClientSession.post"),
        ("litterbox", "aiohttp.ClientSession.post"),
    ],
)
def test_upload_when_timeout_then_single_request_without_redirects(source: Path, name: str, method: str) -> None:
    provider = import_module(f"twat_fs.upload_providers.{name}")
    with (
        patch("time.sleep"),
        patch(method, side_effect=requests.Timeout("Authorization: Bearer synthetic-token")) as request,
        pytest.raises(UploadError) as error,
    ):
        provider.upload_file(source)
    request.assert_called_once()
    assert request.call_args.kwargs["allow_redirects"] is False
    assert "synthetic-token" not in str(error.value)


def test_litterbox_when_expiration_and_force_then_reject_before_submission(source: Path) -> None:
    with (
        patch.object(litterbox.LitterboxProvider, "_do_upload") as submit,
        pytest.raises(ValueError, match="force"),
    ):
        litterbox.upload_file(source, expiration="1h", force=True)
    submit.assert_not_called()


@pytest.fixture
def fal_provider() -> tuple[ProviderClient, MagicMock]:
    # Load against a fake SDK even in a core-only environment.
    sdk = MagicMock()
    with patch.dict("sys.modules", {"fal_client": sdk}):
        fal = run_path(str(Path(litterbox.__file__).with_name("fal.py")))
        provider = fal["FalProvider"](key="test-key")
    cdn = sdk.SyncClient.return_value._get_cdn_client.return_value.__enter__.return_value
    return provider, cdn.post


@pytest.mark.parametrize("timeout", [True, False])
def test_fal_when_outcome_unknown_then_no_sdk_replay(
    source: Path, fal_provider: tuple[ProviderClient, MagicMock], timeout: bool
) -> None:
    provider, post = fal_provider
    post.return_value.status_code = 200
    post.return_value.json.return_value = {"access_url": ""}
    if timeout:
        post.side_effect = TimeoutError("Authorization: Bearer synthetic-token")
    with pytest.raises(NonRetryableError) as error:
        provider.upload_file(source)
    post.assert_called_once()
    assert post.call_args.kwargs["follow_redirects"] is False
    assert "synthetic-token" not in str(error.value)


def test_fal_when_success_then_use_cdn_url(source: Path, fal_provider: tuple[ProviderClient, MagicMock]) -> None:
    provider, post = fal_provider
    post.return_value.status_code = 200
    post.return_value.json.return_value = {"access_url": "https://example.org/a"}
    assert provider.upload_file(source).url == "https://example.org/a"
    post.assert_called_once()
    assert post.call_args.args == ("https://v3.fal.media/files/upload",)


def test_litterbox_when_invalid_expiration_then_redact_credentials() -> None:
    with pytest.raises(ValueError) as error:
        litterbox.LitterboxProvider(default_expiration="Authorization: Bearer synthetic-token")
    assert "synthetic-token" not in str(error.value)
