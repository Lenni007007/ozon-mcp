"""A memo must expire, and a failure must never be replayed as an answer."""

from __future__ import annotations

import pytest

from ozon_mcp.utils.ttl_cache import DEFAULT_TTL, TtlCache


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_serves_the_value_within_the_ttl() -> None:
    clock = Clock()
    cache = TtlCache(ttl=60, clock=clock)
    calls = 0

    def loader() -> str:
        nonlocal calls
        calls += 1
        return "карточка"

    assert cache.get_or_call("sku:1", loader) == "карточка"
    clock.now += 59
    assert cache.get_or_call("sku:1", loader) == "карточка"
    assert calls == 1


def test_expires_after_the_ttl() -> None:
    """Prices and delivery dates are what goes stale, so the TTL has to bite."""
    clock = Clock()
    cache = TtlCache(ttl=60, clock=clock)
    cache.put("sku:1", "старое")
    clock.now += 61
    assert cache.get("sku:1") is None


def test_a_failure_is_not_remembered() -> None:
    """A loader that raises stores nothing: an error must not be served for minutes."""
    cache = TtlCache(ttl=600, clock=Clock())

    def broken() -> str:
        raise RuntimeError("Ozon ответил 502")

    with pytest.raises(RuntimeError):
        cache.get_or_call("sku:1", broken)
    assert len(cache) == 0


def test_keys_are_independent() -> None:
    cache = TtlCache(ttl=600, clock=Clock())
    cache.put("sku:1", "a")
    cache.put("sku:2", "b")
    assert (cache.get("sku:1"), cache.get("sku:2")) == ("a", "b")


def test_default_ttl_is_minutes_not_hours() -> None:
    """A figure cached for hours is a figure that lies about the price."""
    assert DEFAULT_TTL <= 900
