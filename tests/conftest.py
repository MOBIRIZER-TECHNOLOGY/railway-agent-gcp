import socket

import pytest
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider

from railway import mcp_server


@pytest.fixture(autouse=True)
def no_outside_network(monkeypatch):
    """No test may reach Google or anywhere else, so none can cost money."""
    real = socket.getaddrinfo

    def local_only(host, *args, **kwargs):
        if host not in ("127.0.0.1", "localhost", "::1", None):
            raise OSError(f"Tests may not connect to {host}")
        return real(host, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", local_only)
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(scope="session", autouse=True)
def tracer_provider():
    """The libraries keep the first provider they meet, so every test shares this one."""
    provider = TracerProvider()
    trace.set_tracer_provider(provider)
    return provider


@pytest.fixture(autouse=True)
def fresh_tickets():
    mcp_server._chats.clear()
