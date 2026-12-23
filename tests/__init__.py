# this_file: tests/__init__.py
"""Test package for twat_fs."""

import subprocess
import sys
from pathlib import Path


def run_python(code: str, **env: str) -> str:
    """Run code in a fresh interpreter so that import-time behaviour is visible."""
    guard = """
import sys
def offline(event, args):
    if event in {"socket.connect", "socket.getaddrinfo", "socket.sendto"}:
        raise PermissionError("network disabled in test interpreter")
sys.addaudithook(offline)
"""
    result = subprocess.run(
        [sys.executable, "-c", guard + code],
        check=True,
        capture_output=True,
        text=True,
        env={"PATH": "", "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src"), **env},
        timeout=60,
    )
    return result.stdout + result.stderr
