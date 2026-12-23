# this_file: tests/test_provider_behaviour.py
"""Offline checks of behaviour the README promises."""

from unittest.mock import MagicMock, patch

import pytest

from twat_fs.cli import TwatFS
from twat_fs.upload import UploadOptions, upload_file
from twat_fs.upload_providers.core import RetryableError


def test_upload_when_fragile_and_first_provider_fails_then_no_fallback(tmp_path) -> None:
    source = tmp_path / "file.txt"
    source.write_text("x")
    provider = MagicMock()
    provider.upload_file.side_effect = RetryableError("boom", "litterbox")

    with (
        patch("twat_fs.upload_providers.factory.ProviderFactory.create_provider", return_value=provider) as create,
        pytest.raises(ValueError, match="all providers failed"),
    ):
        upload_file(source, provider=["litterbox", "x0at"], options=UploadOptions(fragile=True))

    create.assert_called_once_with("litterbox")


@pytest.mark.parametrize("provider", ["dropbox", "fal", "s3"])
def test_status_when_provider_dependencies_missing_then_output_names_extra(
    provider: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with (
        patch("twat_fs.upload._get_provider_module", return_value=None),
        patch("twat_fs.upload.get_provider_help", return_value=None),
    ):
        TwatFS().upload_provider.status(provider)

    assert f"twat-fs[{provider}]" in capsys.readouterr().err
