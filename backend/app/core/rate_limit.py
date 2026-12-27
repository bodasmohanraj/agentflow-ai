"""Small bounded, thread-safe, per-process limiter for authentication routes."""
from collections import OrderedDict, deque
from math import ceil
from threading import Lock
from time import monotonic

from fastapi import HTTPException, Request

from backend.app.core.config import settings


class SlidingWindowLimiter:
    def __init__(self, max_keys: int = 10000):
        self.max_keys = max_keys
        self._events: OrderedDict[tuple[str, str], deque[float]] = OrderedDict()
        self._lock = Lock()

    def check(self, key: tuple[str, str], limit: int, window: int) -> int | None:
        with self._lock:
            now = monotonic()
            # The mapping is ordered by last access. Remove expired entries.
            while self._events:
                first_key, first_events = next(iter(self._events.items()))
                if first_events and first_events[-1] > now - window:
                    break
                self._events.pop(first_key)
            if key not in self._events:
                if len(self._events) >= self.max_keys:
                    # Fail closed for new identities while the bounded table is full.
                    return window
                self._events[key] = deque()
            events = self._events[key]
            while events and events[0] <= now - window:
                events.popleft()
            if len(events) >= limit:
                retry = max(1, ceil(events[0] + window - now))
                return retry
            events.append(now)
            self._events.move_to_end(key)
            return None

    def clear(self) -> None:
        with self._lock:
            self._events.clear()


auth_limiter = SlidingWindowLimiter()


def limit_auth(request: Request, scope: str) -> None:
    # Never trust arbitrary client-supplied X-Forwarded-For values here.
    host = request.client.host if request.client else "unknown"
    retry_after = auth_limiter.check(
        (scope, host), settings.AUTH_RATE_LIMIT_MAX_ATTEMPTS,
        settings.AUTH_RATE_LIMIT_WINDOW_SECONDS,
    )
    if retry_after is not None:
        raise HTTPException(
            status_code=429,
            detail="Too many authentication attempts. Try again later.",
            headers={"Retry-After": str(retry_after)},
        )
