"""Short-lived memo for reads that Ozon answers identically for minutes.

Why this exists: ``delivery_estimate`` was measured at 14.2 s cold and 0.1 s
warm, and searching for a product asks for the same card several times while
comparing lots. Ozon's own answers do not change between those calls, so the
second call is a request we pay for and throw away.

Why not a database: the values are needed for one session of browsing, not
across restarts. A dict with a timestamp is honest about that, and needs no
migration, no file to get stale, and no invalidating after an order.

Freshness rule: a cached value is served until ``ttl`` elapses, then re-read.
Prices and delivery dates are the exact things that go stale, so the TTL is
short (minutes, not hours) and callers that must see the current figure (the
cart, the checkout, an order) simply do not go through here.
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any, TypeVar

if TYPE_CHECKING:
    from collections.abc import Callable, Hashable

T = TypeVar("T")

DEFAULT_TTL = 600.0  # 10 минут: карточка и доставка за это время не меняются


class TtlCache:
    """A dict of values that expire ``ttl`` seconds after they were stored."""

    def __init__(self, ttl: float = DEFAULT_TTL, clock: Callable[[], float] = time.monotonic) -> None:
        self._ttl = ttl
        self._clock = clock
        self._values: dict[Hashable, tuple[float, Any]] = {}

    def get(self, key: Hashable) -> Any | None:
        entry = self._values.get(key)
        if entry is None:
            return None
        stored_at, value = entry
        if self._clock() - stored_at >= self._ttl:
            del self._values[key]
            return None
        return value

    def put(self, key: Hashable, value: Any) -> Any:
        self._values[key] = (self._clock(), value)
        return value

    def get_or_call(self, key: Hashable, loader: Callable[[], T]) -> T:
        """Serve the cached value, or call ``loader`` once and remember it.

        A loader that raises stores nothing: a failure is not an answer worth
        replaying for ten minutes.
        """
        cached = self.get(key)
        if cached is not None:
            return cached
        return self.put(key, loader())

    def clear(self) -> None:
        self._values.clear()

    def __len__(self) -> int:
        return len(self._values)


#: Один общий кэш на процесс: карточки и оценки доставки общие для всех тулов.
cards = TtlCache()
delivery = TtlCache()
