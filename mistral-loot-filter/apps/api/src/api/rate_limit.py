"""A small in-memory sliding-window rate limiter.

Sufficient for a single-replica development deployment. A production deployment
with several replicas needs a shared store (the database or Redis) before these
limits can be relied on; the seam is this class, so swapping the backend does
not change the routes.
"""

import time

_MAX_TRACKED_KEYS = 10000


class RateLimiter:
    def __init__(self, max_calls: int, window_seconds: float) -> None:
        if max_calls < 1 or window_seconds <= 0:
            raise ValueError("max_calls and window_seconds must be positive")
        self.max_calls = max_calls
        self.window_seconds = window_seconds
        self._calls: dict[str, list[float]] = {}

    def allow(self, key: str, now: float | None = None) -> bool:
        """Record a call for `key` and answer whether it is within the limit."""
        moment = time.monotonic() if now is None else now
        window_start = moment - self.window_seconds
        calls = [stamp for stamp in self._calls.get(key, []) if stamp > window_start]
        if len(calls) >= self.max_calls:
            self._calls[key] = calls
            return False
        calls.append(moment)
        self._calls[key] = calls
        if len(self._calls) > _MAX_TRACKED_KEYS:
            self._calls = {
                name: stamps
                for name, stamps in self._calls.items()
                if any(stamp > window_start for stamp in stamps)
            }
        return True
