"""Route-level cache for GET /api/deals/auto.

The endpoint fans out ~5 Kroger searches per click; the Batch-4 cache must make
a repeat call within the TTL issue ZERO new searches, while still serving live
(uncached) results when Redis is unavailable.
"""

from __future__ import annotations

import asyncio

import kroger_mcp.web.routes.api.deals as deals


class _FakeRedis:
    def __init__(self) -> None:
        self.store: dict[str, str] = {}

    def get(self, key):
        return self.store.get(key)

    def set(self, key, value, ex=None):
        self.store[key] = value


class _CountingProduct:
    def __init__(self, counter: dict) -> None:
        self._counter = counter

    def search_products(self, term, location_id, limit):  # noqa: ARG002 - signature parity
        self._counter["n"] += 1
        return {"data": []}


class _Inner:
    # The per-search cache_read_through keys on client.client.client_id.
    client_id = "testcid"


class _CountingClient:
    def __init__(self, counter: dict) -> None:
        self.client = _Inner()
        self.product = _CountingProduct(counter)


def _wire(monkeypatch, counter, redis):
    monkeypatch.setattr(deals, "current_user_id", lambda req: "u1")
    monkeypatch.setattr(deals, "get_client_credentials_client", lambda user_id: _CountingClient(counter))
    monkeypatch.setattr(deals, "get_preferred_location_id", lambda user_id=None: "LOC1")
    monkeypatch.setattr(deals, "get_redis", lambda: redis)
    # The per-category search now reads through the shared cache; keep it
    # transparent here so these tests measure the route-level cache only.
    monkeypatch.setattr("kroger_mcp.cache.get_redis", lambda: None)


def test_auto_deals_second_call_issues_no_new_searches(monkeypatch):
    counter = {"n": 0}
    _wire(monkeypatch, counter, _FakeRedis())
    ncat = len(deals._AUTO_CATEGORIES)

    first = asyncio.run(deals.auto_deals(object(), min_savings=5))
    assert first.status_code == 200
    assert counter["n"] == ncat  # one search per category on the cold call

    asyncio.run(deals.auto_deals(object(), min_savings=5))
    assert counter["n"] == ncat  # served from cache: no extra Kroger calls


def test_auto_deals_runs_live_when_redis_unavailable(monkeypatch):
    counter = {"n": 0}
    _wire(monkeypatch, counter, None)
    ncat = len(deals._AUTO_CATEGORIES)

    asyncio.run(deals.auto_deals(object(), min_savings=5))
    asyncio.run(deals.auto_deals(object(), min_savings=5))
    assert counter["n"] == 2 * ncat  # no cache → both calls scan live


class _FailingProduct:
    """Raises for the terms in ``failing``; returns no products otherwise."""

    def __init__(self, failing: set[str]) -> None:
        self._failing = failing

    def search_products(self, term, location_id, limit):  # noqa: ARG002
        if term in self._failing:
            raise RuntimeError("kroger 503")
        return {"data": []}


def _wire_failing(monkeypatch, failing: set[str], redis):
    _wire(monkeypatch, {"n": 0}, redis)
    client = _CountingClient({"n": 0})
    client.product = _FailingProduct(failing)
    monkeypatch.setattr(deals, "get_client_credentials_client", lambda user_id: client)


def test_auto_deals_kroger_outage_is_an_error_not_an_empty_list(monkeypatch):
    """Bug: an outage rendered as "No deals found" and was cached for 15 min."""
    redis = _FakeRedis()
    _wire_failing(monkeypatch, set(deals._AUTO_CATEGORIES), redis)

    resp = asyncio.run(deals.auto_deals(object(), min_savings=5))

    assert resp.status_code == 502
    assert b"Kroger" in resp.body
    assert redis.store == {}


def test_auto_deals_partial_failure_is_served_but_not_cached(monkeypatch):
    redis = _FakeRedis()
    _wire_failing(monkeypatch, {deals._AUTO_CATEGORIES[0]}, redis)

    resp = asyncio.run(deals.auto_deals(object(), min_savings=5))

    assert resp.status_code == 200
    assert redis.store == {}


def test_auto_deals_refresh_bypasses_cached_scan(monkeypatch):
    counter = {"n": 0}
    _wire(monkeypatch, counter, _FakeRedis())
    ncat = len(deals._AUTO_CATEGORIES)

    asyncio.run(deals.auto_deals(object(), min_savings=5))
    asyncio.run(deals.auto_deals(object(), min_savings=5, refresh=True))
    assert counter["n"] == 2 * ncat  # Refresh All rescans live


def test_find_deals_kroger_failure_is_an_error(monkeypatch):
    _wire_failing(monkeypatch, {"sale"}, None)

    resp = asyncio.run(deals.find_deals(object(), q="", category="", min_savings=10))

    assert resp.status_code == 502
