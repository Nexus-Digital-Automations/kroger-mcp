"""Tests for the single-client OAuth provider used for remote MCP access."""

import pytest
from mcp.shared.auth import InvalidRedirectUriError
from pydantic import AnyUrl

from kroger_mcp.remote_auth import SingleClientOAuthProvider, provider_from_env


def _provider() -> SingleClientOAuthProvider:
    return SingleClientOAuthProvider("https://x.example", "cid", "sec")


@pytest.mark.asyncio
async def test_only_preregistered_client_exists():
    p = _provider()
    assert await p.get_client("cid") is not None
    assert await p.get_client("other") is None
    assert p.client_registration_options is None


@pytest.mark.asyncio
async def test_redirect_must_be_https_google_host():
    client = await _provider().get_client("cid")
    ok = AnyUrl("https://gemini.google.com/mcp/oauth/callback")
    assert client.validate_redirect_uri(ok) == ok
    for bad in (
        "http://gemini.google.com/cb",
        "https://evil.example/cb",
        "https://notgoogle.com/cb",
    ):
        with pytest.raises(InvalidRedirectUriError):
            client.validate_redirect_uri(AnyUrl(bad))


def test_provider_from_env_requires_all_vars(monkeypatch):
    for k in ("BASE_URL", "CLIENT_ID", "CLIENT_SECRET"):
        monkeypatch.delenv(f"REMOTE_MCP_{k}", raising=False)
    assert provider_from_env() is None
    monkeypatch.setenv("REMOTE_MCP_BASE_URL", "https://x.example")
    monkeypatch.setenv("REMOTE_MCP_CLIENT_ID", "cid")
    assert provider_from_env() is None
    monkeypatch.setenv("REMOTE_MCP_CLIENT_SECRET", "sec")
    assert provider_from_env() is not None
