"""OAuth for exposing the MCP server over public HTTPS (e.g. Gemini).

Gemini's "Connect to an MCP server" dialog takes a static OAuth Client ID and
secret. This provider is a minimal single-tenant OAuth 2.1 authorization
server: exactly one pre-registered client, no dynamic registration, and the
authorize step auto-approves (the secret is the gate: a code is useless
without the client secret plus the PKCE verifier at the token endpoint).

Tokens are held in memory, so a server restart forces the client to
re-authorize. Redirect URIs are limited to https hosts under an allowlist of
domain suffixes (default: Google's) so codes cannot be sent elsewhere.
"""

import os
from urllib.parse import urlparse

from fastmcp.server.auth.providers.in_memory import InMemoryOAuthProvider
from mcp.shared.auth import InvalidRedirectUriError, OAuthClientInformationFull
from pydantic import AnyUrl

DEFAULT_REDIRECT_SUFFIXES = (
    "google.com",
    "googleusercontent.com",
    "gemini.google.com",
)


class _AllowlistedClient(OAuthClientInformationFull):
    """Client whose redirect URIs are validated against host suffixes."""

    allowed_suffixes: tuple[str, ...] = DEFAULT_REDIRECT_SUFFIXES

    def validate_redirect_uri(self, redirect_uri: AnyUrl | None) -> AnyUrl:
        if redirect_uri is None:
            raise InvalidRedirectUriError("redirect_uri is required")
        parsed = urlparse(str(redirect_uri))
        host = parsed.hostname or ""
        ok = parsed.scheme == "https" and any(
            host == s or host.endswith("." + s) for s in self.allowed_suffixes
        )
        if not ok:
            raise InvalidRedirectUriError(
                f"redirect_uri host not allowed: {host or '(none)'}"
            )
        return redirect_uri


class SingleClientOAuthProvider(InMemoryOAuthProvider):
    """In-memory OAuth server with one fixed client and no registration."""

    def __init__(
        self,
        base_url: str,
        client_id: str,
        client_secret: str,
        redirect_suffixes: tuple[str, ...] = DEFAULT_REDIRECT_SUFFIXES,
    ) -> None:
        super().__init__(base_url=base_url, client_registration_options=None)
        self.clients[client_id] = _AllowlistedClient(
            client_id=client_id,
            client_secret=client_secret,
            redirect_uris=[AnyUrl("https://gemini.google.com/")],
            grant_types=["authorization_code", "refresh_token"],
            response_types=["code"],
            token_endpoint_auth_method="client_secret_post",
            allowed_suffixes=redirect_suffixes,
        )


def provider_from_env() -> SingleClientOAuthProvider | None:
    """Build the provider from env, or None when remote auth is not configured."""
    base_url = os.environ.get("REMOTE_MCP_BASE_URL")
    client_id = os.environ.get("REMOTE_MCP_CLIENT_ID")
    client_secret = os.environ.get("REMOTE_MCP_CLIENT_SECRET")
    if not (base_url and client_id and client_secret):
        return None
    raw = os.environ.get("REMOTE_MCP_REDIRECT_SUFFIXES", "")
    suffixes = tuple(s.strip() for s in raw.split(",") if s.strip())
    return SingleClientOAuthProvider(
        base_url,
        client_id,
        client_secret,
        suffixes or DEFAULT_REDIRECT_SUFFIXES,
    )
