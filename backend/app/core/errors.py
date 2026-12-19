"""Error monitoring (launch prep, ADR-0013): server exceptions and client error reports go to a Sentry-compatible
service, preferably GlitchTip running on our own server in Kazakhstan (deploy/docker-compose.monitoring.yml).

Off when SAUDA_SENTRY_DSN is empty (development, tests). Personal data is not sent: no request bodies, cookies,
headers with tokens, IP addresses or user details; phone numbers and long digit runs in messages are masked.
"""
from __future__ import annotations

import logging
import re

from .config import settings

log = logging.getLogger("sauda.errors")
_PHONE = re.compile(r"\+?\d[\d\s()-]{8,}\d")
_SECRET_KEYS = re.compile(r"authorization|cookie|token|password|secret|code|phone|iin|email", re.IGNORECASE)
enabled = False


def mask(text: str) -> str:
    """Phone numbers, IIN and card-like digit runs become *** so they never leave the server."""
    return _PHONE.sub("***", text or "")


def _scrub(value, depth: int = 0):
    if depth > 6:
        return "…"
    if isinstance(value, dict):
        return {k: ("***" if _SECRET_KEYS.search(str(k)) else _scrub(v, depth + 1)) for k, v in value.items()}
    if isinstance(value, list):
        return [_scrub(v, depth + 1) for v in value[:50]]
    if isinstance(value, str):
        return mask(value)
    return value


def before_send(event: dict, _hint=None) -> dict:
    """Last line of defence before an event leaves the process."""
    event.pop("user", None)
    request = event.get("request") or {}
    for key in ("cookies", "data", "headers", "env"):
        request.pop(key, None)
    if "query_string" in request:
        request["query_string"] = ""
    for key in ("message", "logentry", "extra", "contexts", "breadcrumbs", "exception"):
        if key in event:
            event[key] = _scrub(event[key])
    return event


def init() -> bool:
    global enabled
    if not settings.sentry_dsn:
        return False
    try:
        import sentry_sdk
    except ImportError:  # the package is in requirements.txt; a stripped image keeps working without reports
        log.warning("SAUDA_SENTRY_DSN is set but sentry-sdk is not installed")
        return False
    sentry_sdk.init(dsn=settings.sentry_dsn, environment=settings.environment, release=settings.release or None,
                    send_default_pii=False, traces_sample_rate=settings.sentry_traces_rate,
                    before_send=before_send, max_breadcrumbs=30)
    enabled = True
    return True


def report_client(source: str, message: str, stack: str = "", context: dict | None = None) -> None:
    """An error from the website or the mobile app (POST /api/v1/client-errors)."""
    tags = {"source": source}
    extra = _scrub({"stack": stack[:8000], **(context or {})})
    # anyone can post here: line breaks are flattened so a report cannot forge extra log lines
    log.warning("client error %s: %s", source, " ".join(mask(message)[:300].split()))
    if not enabled:
        return
    import sentry_sdk

    with sentry_sdk.new_scope() as scope:
        for key, value in tags.items():
            scope.set_tag(key, value)
        for key, value in extra.items():
            scope.set_extra(key, value)
        scope.fingerprint = [source, mask(message)[:120]]
        sentry_sdk.capture_message(mask(message)[:1000], level="error")
