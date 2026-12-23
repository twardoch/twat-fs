# this_file: tests/test_pastebin_tester.py
"""Refuse unsafe registry updates before even constructing an HTTP client."""

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest


@pytest.mark.parametrize("alias", ["same", "hardlink", "symlink", "existing", "false", "dangling"])
def test_unsafe_registry_path_stops_before_upload(
    tmp_path: Path, alias: str, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "input"
    source.write_text("original")
    output = tmp_path / "result.toml"
    if alias == "same":
        output = source
    elif alias == "hardlink":
        output.hardlink_to(source)
    elif alias == "symlink":
        output.symlink_to(source)
    elif alias == "dangling":
        output.symlink_to(tmp_path / "missing")
    else:
        output.write_text("original")
    args = ["tester", "--file", str(source), "--toml", str(output)]
    if alias == "false":
        args.append("--overwrite=FaLsE")
    elif alias not in ("existing", "dangling"):
        args.append("--overwrite")
    with patch.dict(sys.modules, httpx=MagicMock(), tomli_w=MagicMock(), toml=MagicMock()):
        from tests.tools import pastebin_tester as tester

        with (
            patch.object(sys, "argv", args),
            patch.object(tester, "UPLOAD_FUNCTIONS", []),
            patch.object(tester, "update_toml") as update,
            pytest.raises(SystemExit, match="2") as exit_info,
        ):
            tester.main()
        assert exit_info.value.code == 2
        expected = "--overwrite" if alias in ("existing", "false") else "Output is also an input"
        if alias == "dangling":
            expected = "Output is a dangling symlink"
        assert expected in capsys.readouterr().err
        tester.httpx.Client.assert_not_called()
        update.assert_not_called()
    assert source.read_text() == "original"
    if alias == "dangling":
        assert output.is_symlink() and not output.exists()
    else:
        assert output.read_text() == "original"


def test_explicit_overwrite_updates_only_registry(tmp_path: Path) -> None:
    source = tmp_path / "input"
    source.write_text("original")
    output = tmp_path / "result.toml"
    output.write_text("untouched")
    args = ["tester", "--file", str(source), "--toml", str(output), "--overwrite=TRUE"]
    with patch.dict(sys.modules, httpx=MagicMock(), tomli_w=MagicMock(), toml=MagicMock()):
        from tests.tools import pastebin_tester as tester

        with (
            patch.object(sys, "argv", args),
            patch.object(tester, "UPLOAD_FUNCTIONS", []),
            patch.object(tester.tomli_w, "dump", side_effect=lambda data, f: f.write(b"updated")),
        ):
            tester.main()
    assert output.read_text() == "updated"
    assert source.read_text() == "original"
