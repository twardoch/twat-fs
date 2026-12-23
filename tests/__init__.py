# this_file: tests/__init__.py
"""Test package for twat_fs."""

import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import twat
import twat_fs


def run_python(code: str, **env: str) -> str:
    """Run code in a fresh interpreter so that import-time behaviour is visible."""
    guard = """
import sys
def offline(event, args):
    if event in {"socket.connect", "socket.getaddrinfo", "socket.sendto"}:
        raise PermissionError("network disabled in test interpreter")
sys.addaudithook(offline)
"""
    pythonpath = os.pathsep.join(
        (str(Path(__file__).resolve().parents[1] / "src"), str(Path(twat.__file__).parents[1]))
    )
    # Windows needs SystemRoot to start sockets and hashing.
    system = {key: value for key, value in os.environ.items() if key.upper() == "SYSTEMROOT"}
    result = subprocess.run(
        [sys.executable, "-c", guard + code],
        check=True,
        capture_output=True,
        text=True,
        env={"PATH": "", "PYTHONPATH": pythonpath, **system, **env},
        timeout=60,
    )
    return result.stdout + result.stderr


def run_fs(*args: str) -> None:
    with patch.object(sys, "argv", ["twat-fs", *args]):
        twat_fs.main()
