"""A small in-memory rate limiter: at most `max_requests` per key in a sliding time window.

Limits are per server process. With several Gunicorn workers each worker counts on its
own; for a hard limit across servers use a shared store such as Redis.
"""

import threading
import time
from collections import defaultdict, deque


class RateLimiter:
    def __init__(self, max_requests: int, window_seconds: int = 60):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        """Record one request for `key`. False if the limit is already reached."""
        now = time.monotonic()
        with self._lock:
            hits = self._hits[key]
            while hits and now - hits[0] >= self.window_seconds:
                hits.popleft()
            if len(hits) >= self.max_requests:
                return False
            hits.append(now)
            if len(self._hits) > 10_000:  # forget idle keys so memory stays small
                self._hits = defaultdict(deque, {k: v for k, v in self._hits.items()
                                                 if v and now - v[-1] < self.window_seconds})
            return True
