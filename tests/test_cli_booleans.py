# this_file: tests/test_cli_booleans.py
"""Boolean flags through the real Fire parser; Fire passes ``--flag=false`` as a string."""

from pathlib import Path
from unittest.mock import MagicMock, patch

import fire
import pytest

from twat_fs.cli import TwatFS

URL = "https://files.invalid/x"


@pytest.fixture(autouse=True)
def no_pager(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fire pages help text; never let a test wait for a keypress."""
    monkeypatch.setenv("PAGER", "cat")


def run(*command: str) -> None:
    fire.Fire(TwatFS(), command=list(command))


@pytest.fixture
def source(tmp_path: Path) -> Path:
    path = tmp_path / "file.txt"
    path.write_text("x")
    return path


@pytest.mark.parametrize("flag", ["unique", "force", "fragile"])
@pytest.mark.parametrize(("text", "expected"), [("false", False), ("FALSE", False), ("true", True), ("True", True)])
def test_upload_when_boolean_flag_given_as_text_then_bool_reaches_uploader(
    source: Path, flag: str, text: str, expected: bool
) -> None:
    with patch("twat_fs.cli._upload_file", return_value=URL) as upload, patch("twat_fs.cli._verify_download"):
        run("upload", str(source), "--provider=x0at", f"--{flag}={text}", "--no_check=true")

    assert getattr(upload.call_args.kwargs["options"], flag) is expected


@pytest.mark.parametrize(("text", "verified"), [("false", True), ("true", False)])
def test_upload_when_no_check_given_as_text_then_verification_follows_it(
    source: Path, text: str, verified: bool
) -> None:
    with patch("twat_fs.cli._upload_file", return_value=URL) as upload, patch("twat_fs.cli._verify_download") as verify:
        run("upload", str(source), "--provider=x0at", f"--no_check={text}")

    assert verify.called is verified
    assert upload.call_args.kwargs["options"].fragile is False


def test_upload_when_verbose_false_then_no_progress_output(source: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with patch("twat_fs.cli._upload_file", return_value=URL), patch("twat_fs.cli._verify_download"):
        run("upload", str(source), "--provider=x0at", "--verbose=false")

    assert "Uploading" not in capsys.readouterr().err


@pytest.mark.parametrize("flag", ["unique", "force", "fragile", "verbose", "no_check"])
@pytest.mark.parametrize("text", ["no", "0", ""])
def test_upload_when_boolean_flag_is_not_true_or_false_then_exits_without_uploading(
    source: Path, flag: str, text: str
) -> None:
    with (
        patch("twat_fs.cli._upload_file", return_value=URL) as upload,
        patch("twat_fs.cli._verify_download"),
        pytest.raises(SystemExit, match=f"--{flag} must be true or false"),
    ):
        run("upload", str(source), "--provider=x0at", f"--{flag}={text}")

    upload.assert_not_called()


@pytest.mark.parametrize(("command", "extra"), [("status", ["x0at"]), ("list", [])])
def test_provider_command_when_online_false_then_no_online_test(command: str, extra: list[str]) -> None:
    info = MagicMock(success=True, help_info={}, timing=None)
    with patch("twat_fs.cli._setup_provider", return_value=info) as setup:
        try:
            run("upload_provider", command, *extra, "--online=false")
        except SystemExit as e:
            assert e.code == 0

    assert setup.call_args.kwargs["online"] is False


@pytest.mark.parametrize("command", ["status", "list"])
def test_provider_command_when_online_is_junk_then_exits_without_testing(command: str) -> None:
    with (
        patch("twat_fs.cli._setup_provider") as setup,
        patch("twat_fs.cli._setup_providers") as setup_all,
        pytest.raises(SystemExit, match="--online must be"),
    ):
        run("upload_provider", command, "--online=yes")

    setup.assert_not_called()
    setup_all.assert_not_called()
