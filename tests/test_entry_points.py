# this_file: tests/test_entry_points.py
"""Every console script declared in pyproject.toml must point at a real callable."""

import sys
import tomllib
from importlib.metadata import EntryPoint
from pathlib import Path
from unittest.mock import patch

import pytest

SCRIPTS = tomllib.loads((Path(__file__).parents[1] / "pyproject.toml").read_text())["project"]["scripts"]
URL = "https://files.invalid/result"


def invoke(script: str, *args: str) -> None:
    entry = EntryPoint(name=script, value=SCRIPTS[script], group="console_scripts")
    with patch.object(sys, "argv", [script, *args]):
        entry.load()()


@pytest.mark.parametrize("script", SCRIPTS)
def test_console_script_help(script: str, capsys: pytest.CaptureFixture[str]) -> None:
    invoke(script, "--help")
    assert script in capsys.readouterr().out


@pytest.fixture(params=["twat-fs", "twat-fs-upload", "file2url"])
def command(request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    monkeypatch.chdir(tmp_path)
    Path("2024_01").touch()
    return [request.param, "upload", "2024_01"] if request.param == "twat-fs" else [request.param, "2024_01"]


@pytest.mark.parametrize("option", ["--unsupported", "-p"])
def test_unknown_option_prevents_upload(command: list[str], option: str, capsys: pytest.CaptureFixture[str]) -> None:
    with patch("twat_fs.cli._upload_file", return_value=URL) as upload, pytest.raises(SystemExit) as exc:
        invoke(*command, "--no_check", option)
    upload.assert_not_called()
    assert exc.value.code == 2
    assert not capsys.readouterr().out


def test_help_prevents_upload(command: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    with patch("twat_fs.cli._upload_file", return_value=URL) as upload:
        invoke(*command, "--no_check", "--help")
    upload.assert_not_called()
    assert "FILE_PATH" in capsys.readouterr().out


def test_numeric_filename_and_url_only_stdout(command: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    with patch("twat_fs.cli._upload_file", return_value=URL) as upload, patch("twat_fs.cli._verify_download"):
        invoke(*command)
    upload.assert_called_once()
    assert upload.call_args.args == ("2024_01",)
    assert capsys.readouterr().out == URL + "\n"
