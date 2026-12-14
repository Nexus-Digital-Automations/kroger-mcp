import pytest

from kroger_mcp.remote_gateway import build_gateway

_ENV = {
    "REMOTE_MCP_BASE_URL": "https://example.ts.net:10000",
    "REMOTE_MCP_CLIENT_ID": "cid",
    "REMOTE_MCP_CLIENT_SECRET": "secret",
}


def _set_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key, value in _ENV.items():
        monkeypatch.setenv(key, value)


def test_gateway_requires_auth_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in _ENV:
        monkeypatch.delenv(key, raising=False)
    with pytest.raises(SystemExit, match="REMOTE_MCP"):
        build_gateway("http://127.0.0.1:3000/mcp", "hevy")


def test_gateway_rejects_non_loopback_upstream(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_env(monkeypatch)
    with pytest.raises(SystemExit, match="non-loopback"):
        build_gateway("https://evil.example.com/mcp", "hevy")


def test_gateway_is_authenticated_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    _set_env(monkeypatch)
    gateway = build_gateway("http://127.0.0.1:3000/mcp", "hevy")
    assert gateway.name == "hevy"
    assert gateway.auth is not None
