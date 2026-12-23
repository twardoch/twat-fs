# this_file: tests/conftest.py
"""Keep the default test run offline and away from real credentials.

Tests marked ``online`` are exempt; they are deselected by default.
"""

import importlib.util
import os
import socket
from collections.abc import Iterator
from typing import Any

import pytest

_LOCAL_HOSTS = {None, "", "localhost", "127.0.0.1", "::1"}
_CREDENTIAL_PREFIXES = ("AWS_", "CATBOX_", "DROPBOX_", "FAL_", "LITTERBOX_")


@pytest.fixture(autouse=True)
def offline(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Hide credentials and fail any test that reaches for a remote host."""
    if request.node.get_closest_marker("online"):
        yield
        return

    for name in list(os.environ):
        if name.startswith(_CREDENTIAL_PREFIXES):
            monkeypatch.delenv(name)

    attempts: list[str] = []
    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex
    real_getaddrinfo = socket.getaddrinfo

    def check(host: Any) -> None:
        if host not in _LOCAL_HOSTS:
            attempts.append(str(host))
            msg = f"network access blocked in offline tests: {host}"
            raise OSError(msg)

    def connect(sock: socket.socket, address: Any) -> None:
        if sock.family in (socket.AF_INET, socket.AF_INET6):
            check(address[0])
        real_connect(sock, address)

    def connect_ex(sock: socket.socket, address: Any) -> int:
        if sock.family in (socket.AF_INET, socket.AF_INET6):
            check(address[0])
        return real_connect_ex(sock, address)

    def getaddrinfo(host: Any, *args: Any, **kwargs: Any) -> Any:
        check(host)
        return real_getaddrinfo(host, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    yield
    assert not attempts, f"test tried to reach the network: {attempts}"


@pytest.fixture(autouse=True)
def fresh_cache() -> Iterator[None]:
    """Stop memoised providers and credentials leaking from one test to the next."""
    yield
    if importlib.util.find_spec("twat_cache") is not None:
        import twat_cache

        twat_cache.clear_cache()
