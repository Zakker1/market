"""A small sliding-window rate limiter for sign-in (about 10 attempts per 15 minutes).

It keeps counters in process memory, which is right for one server process. With several
processes or servers the limit must move to a shared store (Redis), otherwise it multiplies.
"""
from __future__ import annotations

import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import HTTPException, Request


class RateLimiter:
    def __init__(self, limit: int, window_seconds: int):
        self.limit, self.window = limit, window_seconds
        self.hits: dict[str, deque[float]] = defaultdict(deque)
        self.lock = Lock()
        self._calls = 0

    def hit(self, key: str) -> None:
        now = time.monotonic()
        with self.lock:
            q = self.hits[key]
            while q and now - q[0] > self.window:
                q.popleft()
            if len(q) >= self.limit:
                retry = int(self.window - (now - q[0])) + 1
                raise HTTPException(429, f"Слишком много попыток. Повторите через {retry // 60 + 1} мин.",
                                    headers={"Retry-After": str(retry)})
            q.append(now)
            self._calls += 1
            if self._calls % 1000 == 0:  # forget keys whose window has passed, so random keys cannot fill memory
                stale = [k for k, v in self.hits.items() if not v or now - v[-1] > self.window]
                for k in stale:
                    del self.hits[k]

    def reset(self) -> None:
        with self.lock:
            self.hits.clear()


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


sms_limiter = RateLimiter(limit=10, window_seconds=15 * 60)
# One address can be a whole mobile network or an office (carrier NAT), so its limit is wider than the limit
# of one phone number; scripted requests are slowed down earlier by the proof of work (core/pow.py).
ip_limiter = RateLimiter(limit=60, window_seconds=15 * 60)
