"""A small sliding-window rate limiter for sign-in (about 10 attempts per 15 minutes).

It keeps counters in process memory, which is right for one server process. With several
processes or servers the limit must move to a shared store (Redis), otherwise it multiplies.
"""
from __future__ import annotations

import ipaddress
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

    def check(self, key: str) -> None:
        """Refuse when the limit is already used up, without counting this call (see `hit` for counting)."""
        now = time.monotonic()
        with self.lock:
            q = self.hits.get(key)
            while q and now - q[0] > self.window:
                q.popleft()
            if q and len(q) >= self.limit:
                retry = int(self.window - (now - q[0])) + 1
                raise HTTPException(429, f"Слишком много попыток. Повторите через {retry // 60 + 1} мин.",
                                    headers={"Retry-After": str(retry)})

    def reset(self) -> None:
        with self.lock:
            self.hits.clear()


def client_ip(request: Request) -> str:
    """The caller's address as a limiter key. One IPv6 subscriber owns a whole /64 (2^64 addresses), so IPv6 is
    cut to that prefix: otherwise every request could come from a "new" address and no limit would hold."""
    host = request.client.host if request.client else "unknown"
    if ":" in host:
        try:
            addr = ipaddress.ip_address(host.split("%")[0])
        except ValueError:
            return host
        if addr.version == 6:
            if addr.ipv4_mapped:
                return str(addr.ipv4_mapped)
            return str(ipaddress.ip_network(f"{addr}/64", strict=False).network_address) + "/64"
    return host


sms_limiter = RateLimiter(limit=10, window_seconds=15 * 60)
# One address can be a whole mobile network or an office (carrier NAT), so its limit is wider than the limit
# of one phone number; scripted requests are slowed down earlier by the proof of work (core/pow.py).
ip_limiter = RateLimiter(limit=60, window_seconds=15 * 60)
# Wrong sign-in codes per phone number. One code allows 5 tries, but a new code can be asked 10 times in
# 15 minutes; without this limit that is 50 guesses per quarter of an hour against one account, day after day.
code_fail_limiter = RateLimiter(limit=15, window_seconds=60 * 60)
