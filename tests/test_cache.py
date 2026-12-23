# this_file: tests/test_cache.py
"""The optional twat-cache integration, with and without the package."""

import importlib.util
from pathlib import Path

import pytest

from tests import run_python

HAS_TWAT_CACHE = importlib.util.find_spec("twat_cache") is not None


def test_ucache_when_twat_cache_absent_then_bare_and_called_forms_are_noops() -> None:
    run_python(
        "import sys; sys.modules['twat_cache'] = None\n"
        "from twat_fs.upload_providers.core import ucache\n"
        "def f(): return 1\n"
        "assert ucache(f) is f\n"
        "assert ucache(maxsize=1, ttl=1)(f) is f\n"
    )


@pytest.mark.skipif(not HAS_TWAT_CACHE, reason="twat-cache not installed")
def test_import_when_twat_cache_present_then_cache_directory_is_untouched(tmp_path: Path) -> None:
    run_python(
        "import os, twat_cache\n"
        "before = twat_cache.get_cache_dir()\n"
        "import twat_fs\n"
        "assert twat_cache.get_cache_dir() == before\n"
        "assert str(before) == os.environ['TWAT_CACHE_DIR']\n",
        TWAT_CACHE_DIR=str(tmp_path),
    )


@pytest.mark.skipif(
    not HAS_TWAT_CACHE or importlib.util.find_spec("dropbox") is None,
    reason="twat-cache or dropbox not installed",
)
def test_dropbox_credentials_when_cached_then_kept_in_memory_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from twat_fs.upload_providers.dropbox import DropboxClient

    monkeypatch.setenv("TWAT_CACHE_DIR", str(tmp_path))
    monkeypatch.setenv("DROPBOX_ACCESS_TOKEN", "first")
    first = DropboxClient.get_credentials()
    monkeypatch.setenv("DROPBOX_ACCESS_TOKEN", "second")
    second = DropboxClient.get_credentials()

    assert first is not None
    assert second is not None
    assert second["access_token"] == "first", "credentials should be served from the cache"  # noqa: S105
    assert list(tmp_path.iterdir()) == [], "credentials must never be written to disk"


def test_child_interpreter_has_no_credentials_or_network(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "synthetic")
    run_python(
        "import os, sys\n"
        "assert 'AWS_SECRET_ACCESS_KEY' not in os.environ\n"
        "try: sys.audit('socket.connect', None, ('example.invalid', 443))\n"
        "except PermissionError: pass\n"
        "else: raise AssertionError('socket guard missing')\n"
    )
