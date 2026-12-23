"""Shared test safeguards: no real credentials and no outbound network access."""

import socket
from collections.abc import Iterator

import pytest

PROVIDER_ENV_VARS = ("OPENAI_API_KEY", "MARKETAUX_API_KEY", "FINAGENT_OPENAI_MODEL")
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "testserver"}
_real_connect = socket.socket.connect
_real_connect_ex = socket.socket.connect_ex


class NetworkAccessError(RuntimeError):
    """Raised when a test tries to open an outbound network connection."""


def _is_local(address: object) -> bool:
    if isinstance(address, (str, bytes)):  # AF_UNIX socket path
        return True
    if isinstance(address, tuple) and address:
        return str(address[0]) in _LOCAL_HOSTS
    return False


def _guarded_connect(self: socket.socket, address: object) -> None:
    if not _is_local(address):
        raise NetworkAccessError(f"Tests must not open network connections (to {address!r})")
    _real_connect(self, address)


def _guarded_connect_ex(self: socket.socket, address: object) -> int:
    if not _is_local(address):
        raise NetworkAccessError(f"Tests must not open network connections (to {address!r})")
    return _real_connect_ex(self, address)


@pytest.fixture(autouse=True)
def _isolate_from_providers(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Hide real provider credentials and block outbound sockets for every test.

    Tests that need a credential set a fake one explicitly with ``monkeypatch.setenv``.
    """
    for name in PROVIDER_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(socket.socket, "connect", _guarded_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", _guarded_connect_ex)
    yield
