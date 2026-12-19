"""The local cart is a log, not the live Kroger cart: stale rows must expire.

Regression for the cart that grew to 181 rows over seven months because
checkouts were never followed by mark_placed, and for a preview response an
assistant reported as if it might have added items.
"""

import asyncio
import importlib
import json
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest
from _pg_support import skip_on_pg

from kroger_mcp.analytics.database import ensure_initialized, reset_initialization
from kroger_mcp.auth.dependencies import default_user_id
from kroger_mcp.tools import cart_tools as ct

pytestmark = skip_on_pg


@pytest.fixture
def user(tmp_path, monkeypatch):
    db = importlib.import_module("kroger_mcp.analytics.database")
    monkeypatch.setattr(db, "DB_FILE", str(tmp_path / "cart_expiry.db"))
    monkeypatch.delenv("KROGER_MCP_USER_ID", raising=False)
    reset_initialization()
    ensure_initialized()
    yield default_user_id()
    reset_initialization()


def call(tool: str, **args: Any) -> dict[str, Any]:
    from fastmcp import Client

    from kroger_mcp.server import create_server

    async def run() -> dict[str, Any]:
        async with Client(create_server()) as client:
            result = await client.call_tool(tool, args)
            return dict(json.loads(result.content[0].text))

    return asyncio.run(run())


def _row(product_id: str, added_at: str) -> dict[str, Any]:
    return {"product_id": product_id, "description": product_id, "added_at": added_at}


def _days_ago(days: float) -> str:
    return (datetime.now() - timedelta(days=days)).isoformat()


def test_rows_past_ttl_are_dropped_once_and_reported(user):
    stale = ct.CART_ROW_TTL_DAYS + 1
    ct._save_cart_data(
        {"current_cart": [_row("old", _days_ago(stale)), _row("new", _days_ago(1))]},
        user_id=user,
    )

    first = ct._load_cart_data(user_id=user)

    assert [i["product_id"] for i in first["current_cart"]] == ["new"]
    assert [i["product_id"] for i in first["expired_items"]] == ["old"]
    assert first["current_cart"][0]["age_days"] == 1.0
    # Deleted for real, not just filtered: the next load has nothing to report.
    second = ct._load_cart_data(user_id=user)
    assert [i["product_id"] for i in second["current_cart"]] == ["new"]
    assert "expired_items" not in second


def test_row_with_unreadable_timestamp_is_kept(user):
    ct._save_cart_data({"current_cart": [_row("odd", "not-a-date")]}, user_id=user)

    loaded = ct._load_cart_data(user_id=user)

    assert [i["product_id"] for i in loaded["current_cart"]] == ["odd"]
    assert loaded["current_cart"][0]["age_days"] is None


def test_age_handles_postgres_tz_aware_datetimes():
    # Postgres hands back tz-aware datetimes; subtracting a naive now() from
    # one raises TypeError, which would break every cart read in production.
    added = datetime.now(timezone(timedelta(hours=-6))) - timedelta(days=5)

    age = ct._cart_row_age_days(added)

    assert age == pytest.approx(5, abs=0.01)


def test_view_says_it_is_a_local_log_and_lists_expired_rows(user):
    ct._save_cart_data(
        {"current_cart": [_row("old", _days_ago(ct.CART_ROW_TTL_DAYS + 1))]},
        user_id=user,
    )

    result = call("cart", action="view")

    assert "not the live Kroger cart" in result["note"]
    assert result["current_cart"] == []
    assert [i["product_id"] for i in result["expired_items"]] == ["old"]


def test_add_preview_states_nothing_was_added(user):
    result = call("cart", action="add", product_id="0001111050312", quantity=1)

    assert result["preview_only"] is True
    assert result["added_to_cart"] is False
    assert "nothing was added" in result["message"]
    assert ct._load_cart_data(user_id=user)["current_cart"] == []
