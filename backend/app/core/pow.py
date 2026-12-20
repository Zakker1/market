"""Proof of work against SMS pumping and scripted sign-in, with no third-party captcha (ADR-0006).

When one address asks for codes more often than usual, `POST /auth/start` answers 428 with a challenge.
The browser (or the app) finds a number `n` such that sha256(f"{salt}:{n}") starts with `bits` zero bits:
about a quarter of a second for one person, a real cost for a bot sending thousands of requests.
A challenge is signed by the server, lives 5 minutes and can be used once.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from threading import Lock

from .config import settings

BITS = 16
TTL = 300
_used: dict[str, float] = {}
_seen: dict[str, list[float]] = {}
_lock = Lock()


_SECRET = secrets.token_bytes(32)  # per process: a challenge lives 5 minutes, a restart only asks for a new one


def _key() -> bytes:
    return _SECRET


def needed(ip: str) -> bool:
    """True once this address asked for codes more than `pow_after` times in 15 minutes (0 turns it off)."""
    if settings.pow_after <= 0:
        return False
    now = time.monotonic()
    with _lock:
        if len(_seen) > 20000:  # forget addresses whose 15 minutes have passed, so random ones cannot fill memory
            for k in [k for k, v in _seen.items() if not v or now - v[-1] >= 900]:
                del _seen[k]
        q = [t for t in _seen.get(ip, []) if now - t < 900]
        q.append(now)
        _seen[ip] = q[-50:]
        return len(q) > settings.pow_after


def reset() -> None:
    with _lock:
        _seen.clear()
        _used.clear()


def _sign(salt: str, bits: int, exp: int) -> str:
    return hmac.new(_key(), f"{salt}.{bits}.{exp}".encode(), hashlib.sha256).hexdigest()[:32]


def challenge(bits: int = BITS) -> dict:
    salt, exp = secrets.token_hex(12), int(time.time()) + TTL
    return {"salt": salt, "bits": bits, "exp": exp, "sig": _sign(salt, bits, exp)}


def _zero_bits(digest: bytes) -> int:
    n = 0
    for byte in digest:
        if byte == 0:
            n += 8
            continue
        return n + 8 - byte.bit_length()
    return n


def solve(c: dict) -> int:
    """Reference solver (tests, scripts). The browser and the app have their own."""
    n = 0
    while _zero_bits(hashlib.sha256(f"{c['salt']}:{n}".encode()).digest()) < c["bits"]:
        n += 1
    return n


def check(token: str | None) -> bool:
    """`token` is "salt.bits.exp.sig.nonce"."""
    try:
        salt, bits, exp, sig, nonce = (token or "").split(".")
        bits_i, exp_i = int(bits), int(exp)
        int(nonce)
    except ValueError:
        return False
    now = time.time()
    if exp_i < now or bits_i < BITS or not hmac.compare_digest(sig, _sign(salt, bits_i, exp_i)):
        return False
    if _zero_bits(hashlib.sha256(f"{salt}:{nonce}".encode()).digest()) < bits_i:
        return False
    with _lock:
        for k in [k for k, t in _used.items() if t < now]:
            del _used[k]
        if salt in _used:
            return False
        _used[salt] = exp_i
    return True
