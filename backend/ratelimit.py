"""Per-client rate limiting for the API: a sliding window kept in memory.

Counts are per process, so with several workers each keeps its own. Keys are client
IPs; nothing else about a request is kept.
"""
import time
from collections import deque
from collections.abc import Callable

MAX_CLIENTS = 10_000  # past this many tracked clients, idle ones are forgotten


class RateLimiter:
    def __init__(self, limit: int, window: float = 60.0, clock: Callable[[], float] = time.monotonic):
        self.limit, self.window, self._clock = limit, window, clock
        self._hits: dict[str, deque[float]] = {}

    def check(self, key: str) -> float:
        """0 if `key` may go ahead (and counts the request), else the seconds until it may."""
        if self.limit <= 0:
            return 0.0
        now = self._clock()
        hits = self._hits.setdefault(key, deque())
        while hits and hits[0] <= now - self.window:
            hits.popleft()
        if len(hits) >= self.limit:
            return hits[0] + self.window - now
        hits.append(now)
        if len(self._hits) > MAX_CLIENTS:
            self._forget_idle(now)
        return 0.0

    def _forget_idle(self, now: float) -> None:
        for key in [k for k, hits in self._hits.items() if not hits or hits[-1] <= now - self.window]:
            del self._hits[key]
