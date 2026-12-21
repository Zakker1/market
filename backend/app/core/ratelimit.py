"""Sliding-window rate limits (sign-in, chat, receipt codes and so on).

With one server process the counters live in memory. With several workers or servers set SAUDA_REDIS_URL:
the counters then live in Redis (library `limits`, moving window), so every process sees the same count and a
limit does not multiply by the number of workers. If Redis cannot be reached, the process falls back to its own
memory and writes a warning: sign-in keeps working, limits hold per process until Redis is back.
"""
from __future__ import annotations

import ipaddress
import logging
import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import HTTPException, Request

from .config import settings

log = logging.getLogger("sauda.ratelimit")
_shared = None  # (storage, strategy) from `limits` once SAUDA_REDIS_URL is set; False = memory only
_names: set[str] = set()


def _store():
    global _shared
    if _shared is None:
        _shared = False
        if settings.redis_url:
            from limits.storage import storage_from_string
            from limits.strategies import MovingWindowRateLimiter

            storage = storage_from_string(settings.redis_url, key_prefix="sauda-limits")
            _shared = (storage, MovingWindowRateLimiter(storage))
    return _shared


def use_store(url: str) -> None:
    """Switch the shared store (tests and the CLI); "" goes back to memory."""
    global _shared
    settings.redis_url = url
    _shared = None


def _too_many(retry: int) -> HTTPException:
    return HTTPException(429, f"Слишком много попыток. Повторите через {retry // 60 + 1} мин.",
                         headers={"Retry-After": str(retry)})


class RateLimiter:
    def __init__(self, limit: int, window_seconds: int, name: str):
        if name in _names:
            raise ValueError(f"rate limiter name {name!r} is used twice")
        _names.add(name)
        self.limit, self.window, self.name = limit, window_seconds, name
        self.hits: dict[str, deque[float]] = defaultdict(deque)
        self.lock = Lock()
        self._calls = 0
        self._item = None

    # ---------- shared store (Redis) ----------

    def _shared(self, key: str, count: bool) -> bool:
        """True when the shared store answered (and refused if over the limit); False = use memory."""
        shared = _store()
        if not shared:
            return False
        _, strategy = shared
        if self._item is None:
            from limits import RateLimitItemPerSecond

            self._item = RateLimitItemPerSecond(self.limit, self.window)
        try:
            ok = strategy.hit(self._item, self.name, key) if count else strategy.test(self._item, self.name, key)
            if not ok:
                reset = strategy.get_window_stats(self._item, self.name, key).reset_time
                raise _too_many(max(1, int(reset - time.time()) + 1))
        except HTTPException:
            raise
        except Exception as exc:  # noqa: BLE001 - Redis down: keep serving, limits hold per process meanwhile
            log.warning("rate limit store unavailable, using memory: %s", exc)
            return False
        return True

    # ---------- memory ----------

    def hit(self, key: str) -> None:
        if self._shared(key, count=True):
            return
        now = time.monotonic()
        with self.lock:
            q = self.hits[key]
            while q and now - q[0] > self.window:
                q.popleft()
            if len(q) >= self.limit:
                raise _too_many(int(self.window - (now - q[0])) + 1)
            q.append(now)
            self._calls += 1
            if self._calls % 1000 == 0:  # forget keys whose window has passed, so random keys cannot fill memory
                stale = [k for k, v in self.hits.items() if not v or now - v[-1] > self.window]
                for k in stale:
                    del self.hits[k]

    def check(self, key: str) -> None:
        """Refuse when the limit is already used up, without counting this call (see `hit` for counting)."""
        if self._shared(key, count=False):
            return
        now = time.monotonic()
        with self.lock:
            q = self.hits.get(key)
            while q and now - q[0] > self.window:
                q.popleft()
            if q and len(q) >= self.limit:
                raise _too_many(int(self.window - (now - q[0])) + 1)

    def reset(self) -> None:
        with self.lock:
            self.hits.clear()
        shared = _store()
        if shared:
            try:
                shared[0].reset()
            except Exception as exc:  # noqa: BLE001 - tests and the CLI only; memory is already cleared
                log.warning("rate limit store reset failed: %s", exc)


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


sms_limiter = RateLimiter(limit=10, window_seconds=15 * 60, name="sms")
# One address can be a whole mobile network or an office (carrier NAT), so its limit is wider than the limit
# of one phone number; scripted requests are slowed down earlier by the proof of work (core/pow.py).
ip_limiter = RateLimiter(limit=60, window_seconds=15 * 60, name="ip")
# Wrong sign-in codes per phone number. One code allows 5 tries, but a new code can be asked 10 times in
# 15 minutes; without this limit that is 50 guesses per quarter of an hour against one account, day after day.
code_fail_limiter = RateLimiter(limit=15, window_seconds=60 * 60, name="code-fail")
