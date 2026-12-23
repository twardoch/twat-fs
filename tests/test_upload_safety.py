# this_file: tests/test_upload_safety.py
"""Offline upload and verification boundaries, including CLI argument parsing."""

import os
import socket
import traceback
from pathlib import Path
from unittest.mock import ANY, MagicMock, patch

import pytest
from loguru import logger

from tests import run_fs
from twat_fs.upload import UploadOptions, upload_file
from twat_fs.upload_providers import NonRetryableError, RetryableError, UploadResult
from twat_fs.upload_providers.filebin import FilebinProvider

URL = "https://files.invalid/name?X-Amz-Signature=synthetic-signature&part=1"


@pytest.fixture
def source(tmp_path: Path) -> Path:
    path = tmp_path / "source.txt"
    path.write_text("test")
    return path


@pytest.mark.parametrize(
    "error", [TimeoutError(), ConnectionResetError(), RetryableError("lost"), NonRetryableError("failed")]
)
def test_uncertain_submission_stops(source: Path, error: Exception) -> None:
    with (
        patch("twat_fs.upload.ProviderFactory.create_provider") as create,
        patch("time.sleep"),
        pytest.raises(NonRetryableError, match="outcome unknown"),
    ):
        create.return_value.upload_file.side_effect = error
        upload_file(source, provider=["x0at", "catbox"])
    create.assert_called_once_with("x0at")
    create.return_value.upload_file.assert_called_once()


@pytest.mark.parametrize("failure", [ConnectionRefusedError(), socket.gaierror()])
def test_connection_setup_failure_can_fall_back(source: Path, failure: Exception) -> None:
    with (
        patch("twat_fs.upload.ProviderFactory.create_provider") as create,
        patch("requests.head", return_value=MagicMock(status_code=200)),
    ):
        create.return_value.upload_file.side_effect = [failure, URL]
        assert upload_file(source, provider=["x0at", "catbox"]) == URL
    assert [call.args[0] for call in create.call_args_list] == ["x0at", "catbox"]


@pytest.mark.parametrize("failure", [ConnectionRefusedError(), TimeoutError(), MagicMock(status_code=403)])
def test_head_failure_retains_url_without_fallback(source: Path, failure: object) -> None:
    with (
        patch("twat_fs.upload.ProviderFactory.create_provider") as create,
        patch("requests.head", side_effect=[failure]),
        pytest.raises(NonRetryableError, match="uploaded but unverified") as raised,
    ):
        create.return_value.upload_file.return_value = URL
        upload_file(source, provider=["x0at", "catbox"])
    assert raised.value.url == URL
    assert "synthetic-signature" not in str(raised.value)
    create.assert_called_once_with("x0at")


def test_failed_result_with_url_stops(source: Path) -> None:
    with (
        patch("twat_fs.upload.ProviderFactory.create_provider") as create,
        pytest.raises(NonRetryableError, match="uploaded but unverified") as raised,
    ):
        create.return_value.upload_file.return_value = UploadResult(URL, {"success": False, "error": "failed check"})
        upload_file(source, provider=["x0at", "catbox"])
    assert raised.value.url == URL
    create.assert_called_once_with("x0at")


@pytest.mark.parametrize("option", ["remote_path", "unique", "force"])
def test_unsupported_options_fail_before_any_submission(source: Path, option: str) -> None:
    options = {option: "target" if option == "remote_path" else True}
    with (
        patch("twat_fs.upload._try_upload_with_provider", return_value=UploadResult(URL)) as submit,
        pytest.raises(ValueError, match=option),
    ):
        upload_file(source, provider=["s3", "x0at"], options=UploadOptions(**options))
    submit.assert_not_called()


def test_simple_provider_rejects_destination(source: Path) -> None:
    with (
        patch.object(FilebinProvider, "upload_file_impl", return_value=UploadResult(URL)) as submit,
        pytest.raises(ValueError, match="force"),
    ):
        FilebinProvider().upload_file(source, force=True)
    submit.assert_not_called()


@pytest.mark.parametrize("no_check", ["true", "false"])
def test_cli_passes_destination_once_and_prints_signed_url(
    source: Path, capsys: pytest.CaptureFixture[str], no_check: str
) -> None:
    with patch("twat_fs.cli._upload_file", return_value=URL) as submit, patch("twat_fs.cli._verify_download"):
        run_fs(
            "upload",
            str(source),
            "--provider=[s3,dropbox]",
            "--remote_path=folder/file.txt",
            "--force=true",
            "--unique=true",
            f"--no_check={no_check}",
        )
    submit.assert_called_once_with(
        str(source),
        provider=["s3", "dropbox"],
        options=UploadOptions(remote_path="folder/file.txt", force=True, unique=True),
    )
    assert capsys.readouterr().out.strip() == URL


def test_cli_failed_verification_reports_url_and_stops(source: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with (
        patch("twat_fs.cli._upload_file", return_value=URL) as submit,
        patch("twat_fs.cli._verify_download", side_effect=TimeoutError(URL)),
        patch("twat_fs.cli.logger") as log,
        pytest.raises(SystemExit) as raised,
    ):
        run_fs("upload", str(source), "--provider=[s3,catbox]")
    assert raised.value.code == 1
    submit.assert_called_once()
    assert capsys.readouterr().out.strip() == URL
    assert "uploaded but unverified" in str(log.error.call_args)
    assert "synthetic-signature" not in str(log.mock_calls)


def test_errors_are_redacted_before_logging_and_raising(source: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "environment-secret")
    message = (
        "https://user:password@invalid domain environment-secret "
        "https://files.invalid/?sig=query-secret&Signature=another-secret "
        "Authorization: Bearer bearer-secret\n{'Authorization': 'Basic basic-secret'}"
    )
    logs: list[str] = []
    sink = logger.add(logs.append)
    try:
        with (
            patch("twat_fs.upload.ProviderFactory.create_provider") as create,
            pytest.raises(NonRetryableError) as raised,
        ):
            create.return_value.upload_file.side_effect = RuntimeError(message)
            upload_file(source, provider="x0at")
    finally:
        logger.remove(sink)
    output = "".join(logs + traceback.format_exception(raised.value))
    assert "invalid domain" in output
    assert "secret" not in output
    assert "user:password" not in output


def test_async_provider_requires_async_implementation() -> None:
    from twat_fs.upload_providers.simple import AsyncBaseProvider

    with pytest.raises(TypeError, match="async_upload_file"):
        AsyncBaseProvider()


def test_dropbox_link_keys_are_redacted() -> None:
    from twat_fs.upload_providers.core import redact

    assert "private" not in redact("https://dropbox.invalid/file?rlkey=private&dl=1")


def test_header_tuples_and_invalid_provider_are_redacted() -> None:
    from twat_fs.upload import setup_provider
    from twat_fs.upload_providers.core import redact

    assert "private" not in redact([("Authorization", "Bearer private")])
    assert "private" not in setup_provider("https://name:private@invalid host").explanation


@pytest.mark.parametrize("key", ["0", "False", "None", "foo,bar"])
def test_cli_preserves_literal_key_when_overwriting(source: Path, key: str) -> None:
    with patch("twat_fs.cli._upload_file", return_value=URL) as submit:
        run_fs("upload", str(source), "--provider=s3", f"--remote_path={key}", "--force", "--no_check")
    assert submit.call_args.kwargs["options"].remote_path == key


def test_empty_destination_never_overwrites_basename(source: Path) -> None:
    with (
        patch("twat_fs.upload._try_upload_with_provider", return_value=UploadResult(URL)) as submit,
        pytest.raises(ValueError, match="remote_path"),
    ):
        upload_file(source, provider="s3", options=UploadOptions(remote_path="", force=True))
    submit.assert_not_called()


def test_wrapped_dns_failure_can_fall_back(source: Path) -> None:
    import aiohttp

    failure = aiohttp.ClientConnectorError(MagicMock(), socket.gaierror(-2, "cannot resolve host"))
    with (
        patch("aiohttp.ClientSession.post", side_effect=failure) as first,
        patch.object(FilebinProvider, "upload_file", return_value=UploadResult(URL)) as second,
        patch("requests.head", return_value=MagicMock(status_code=200)),
    ):
        assert upload_file(source, provider=["litterbox", "filebin"]) == URL
    first.assert_called_once()
    second.assert_called_once()


def test_wrapped_refusal_can_fall_back(source: Path) -> None:
    import requests
    from urllib3.exceptions import MaxRetryError, NewConnectionError

    refusal = NewConnectionError(MagicMock(), "refused")
    refusal.__cause__ = ConnectionRefusedError()
    failure = requests.ConnectionError(MaxRetryError(None, "/", refusal))
    with (
        patch("requests.put", side_effect=failure) as first,
        patch(
            "twat_fs.upload_providers.litterbox.LitterboxProvider.upload_file", return_value=UploadResult(URL)
        ) as second,
        patch("requests.head", return_value=MagicMock(status_code=200)),
    ):
        assert upload_file(source, provider=["filebin", "litterbox"]) == URL
    first.assert_called_once()
    second.assert_called_once()


def test_verbose_provider_redaction(source: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with patch("twat_fs.cli._enable_verbose_logging"), patch("twat_fs.cli.logger") as log, pytest.raises(SystemExit):
        run_fs("upload", str(source), "--verbose", "--provider=https://name:SYNTH_PASS@invalid.host")
    captured = capsys.readouterr()
    assert "Uploading" in captured.err
    assert "SYNTH_PASS" not in captured.err + captured.out + str(log.mock_calls)


@pytest.mark.parametrize("provider", ["s3", "dropbox"])
def test_status_requests_unique_destination(provider: str) -> None:
    from twat_fs.upload import _test_provider_online

    with (
        patch("twat_fs.upload.ProviderFactory.get_provider_module"),
        patch("twat_fs.upload.ProviderFactory.create_provider") as create,
    ):
        create.return_value.upload_file.return_value = None
        _test_provider_online(provider)
    create.return_value.upload_file.assert_called_once_with(ANY, unique=True)


@pytest.mark.parametrize(
    "key", [".", "..", "a/./b", "a/../b", "/a", "a//b", "a/", r"a\..\b", r"a\./b", r"\a", r"a\\b", "a\\"]
)
@pytest.mark.parametrize("provider", ["s3", "dropbox"])
def test_invalid_remote_segments(source: Path, key: str, provider: str) -> None:
    with (
        patch("twat_fs.upload._try_upload_with_provider") as submit,
        pytest.raises(ValueError, match="remote_path"),
    ):
        upload_file(source, provider=provider, options=UploadOptions(remote_path=key, force=True))
    submit.assert_not_called()


def test_status_redacts_identifier_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    from twat_fs.upload import setup_provider

    monkeypatch.setenv("SYNTH_TOKEN", "private_provider_id")
    with patch("twat_fs.upload_providers.factory.logger") as log:
        result = setup_provider("private_provider_id")
    assert "private_provider_id" not in result.explanation + str(log.mock_calls)


@pytest.mark.skipif(os.name == "nt", reason="A backslash separates folders on Windows")
@pytest.mark.parametrize("provider", ["s3", "dropbox"])
def test_invalid_local_name_is_rejected_before_any_provider(tmp_path: Path, provider: str) -> None:
    path = tmp_path / r"archive\..\file.txt"
    path.touch()
    with (
        patch("twat_fs.upload.ProviderFactory.create_provider") as create,
        pytest.raises(ValueError, match="remote_path must be relative"),
    ):
        upload_file(path, provider=["x0at", provider])
    create.assert_not_called()
