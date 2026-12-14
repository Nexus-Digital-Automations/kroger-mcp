"""OAuth gateway that publishes a local, unauthenticated MCP server.

Some MCP servers (e.g. hevy-mcp) have no authentication in their HTTP mode.
This proxies one of them behind the same single-client OAuth used for the
Smart Shopper server, so it can be exposed through a tunnel (Tailscale Funnel)
to Gemini without leaving it open to the internet.

    python -m kroger_mcp.remote_gateway --upstream http://127.0.0.1:3000/mcp \
        --name hevy --port 8766

Auth comes from the same REMOTE_MCP_* variables as the main server. The
gateway refuses to start without them, and refuses a non-loopback upstream so
a typo cannot turn it into an open relay to another host.
"""

import argparse
from urllib.parse import urlparse

from fastmcp import FastMCP
from fastmcp.server import create_proxy

from kroger_mcp.remote_auth import provider_from_env

_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def build_gateway(upstream: str, name: str) -> FastMCP:
    """Return a proxy of ``upstream`` that requires the REMOTE_MCP_* OAuth."""
    host = urlparse(upstream).hostname or ""
    if host not in _LOOPBACK_HOSTS:
        raise SystemExit(f"Refusing non-loopback upstream: {host or upstream!r}")
    provider = provider_from_env()
    if provider is None:
        raise SystemExit("Refusing to start gateway without REMOTE_MCP_* auth")
    gateway = create_proxy(upstream, name=name)
    gateway.auth = provider
    return gateway


def main() -> None:
    parser = argparse.ArgumentParser(description="OAuth gateway for a local MCP server")
    parser.add_argument("--upstream", required=True, help="Local MCP URL to proxy")
    parser.add_argument("--name", required=True, help="Name shown to MCP clients")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()
    gateway = build_gateway(args.upstream, args.name)
    gateway.run(transport="streamable-http", host=args.host, port=args.port)


if __name__ == "__main__":
    main()
