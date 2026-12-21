"""Who is making the current request (address and browser), so the journal can note it without passing the
request through every function. Set by a middleware in main.py; empty outside a request (CLI, background jobs)."""
from __future__ import annotations

from contextvars import ContextVar

_ip: ContextVar[str] = ContextVar("sauda_ip", default="")
_ua: ContextVar[str] = ContextVar("sauda_ua", default="")


def set_request(ip: str, user_agent: str) -> None:
    _ip.set(ip[:64])
    _ua.set(user_agent[:200])


def ip() -> str:
    return _ip.get()


def user_agent() -> str:
    return _ua.get()
