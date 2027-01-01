"""Monitoring without extra services: request id, JSON access log, Prometheus metrics (design 9, Roadmap G).

Metrics are kept per worker process. Prometheus scrapes /metrics on each worker (or behind the balancer
the numbers are a sample); route templates are used as labels so ids do not explode the series count.
"""
from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from collections import defaultdict

from fastapi import Request, Response

log = logging.getLogger("sauda.access")
BUCKETS = (0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0)

_lock = threading.Lock()
_requests: dict[tuple[str, str, int], int] = defaultdict(int)
_latency: dict[tuple[str, str], list[float]] = {}  # bucket counts + [sum, count]
_events: dict[str, int] = defaultdict(int)
STARTED = time.time()


def count(event: str, n: int = 1) -> None:
    """Business counters: payments, notifications sent or failed, search fallbacks and the like."""
    with _lock:
        _events[event] += n


def _route(request: Request) -> str:
    route = request.scope.get("route")
    path = getattr(route, "path", None)
    if path:
        return path
    return "/static" if request.url.path.startswith("/static") else "other"


async def middleware(request: Request, call_next):
    rid = request.headers.get("x-request-id", "")[:64] or uuid.uuid4().hex[:16]
    start = time.perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        response.headers["X-Request-ID"] = rid
        return response
    except RuntimeError as exc:
        # the person left before the answer was ready (closed the tab, pressed a link): nobody waits for it, not an error
        if str(exc) != "No response returned." or not await request.is_disconnected():
            raise
        status = 499
        return Response(status_code=499)
    finally:
        took = time.perf_counter() - start
        route = _route(request)
        with _lock:
            _requests[(request.method, route, status)] += 1
            row = _latency.setdefault((request.method, route), [0.0] * (len(BUCKETS) + 2))
            for i, edge in enumerate(BUCKETS):
                if took <= edge:
                    row[i] += 1
            row[-2] += took
            row[-1] += 1
        if status >= 500 or log.isEnabledFor(logging.DEBUG) or took > 1.0:
            log.log(logging.ERROR if status >= 500 else logging.WARNING if took > 1.0 else logging.DEBUG,
                    json.dumps({"rid": rid, "method": request.method, "route": route, "status": status,
                                "ms": round(took * 1000)}))


def render() -> str:
    lines = ["# HELP sauda_requests_total HTTP requests by route and status", "# TYPE sauda_requests_total counter"]
    with _lock:
        for (method, route, status), n in sorted(_requests.items()):
            lines.append(f'sauda_requests_total{{method="{method}",route="{route}",status="{status}"}} {n}')
        lines += ["# HELP sauda_request_seconds Request latency", "# TYPE sauda_request_seconds histogram"]
        for (method, route), row in sorted(_latency.items()):
            labels = f'method="{method}",route="{route}"'
            for i, edge in enumerate(BUCKETS):
                lines.append(f'sauda_request_seconds_bucket{{{labels},le="{edge}"}} {int(row[i])}')
            lines.append(f'sauda_request_seconds_bucket{{{labels},le="+Inf"}} {int(row[-1])}')
            lines.append(f"sauda_request_seconds_sum{{{labels}}} {row[-2]:.4f}")
            lines.append(f"sauda_request_seconds_count{{{labels}}} {int(row[-1])}")
        lines += ["# HELP sauda_events_total Business events", "# TYPE sauda_events_total counter"]
        for name, n in sorted(_events.items()):
            lines.append(f'sauda_events_total{{event="{name}"}} {n}')
    lines += ["# TYPE sauda_uptime_seconds gauge", f"sauda_uptime_seconds {time.time() - STARTED:.0f}"]
    return "\n".join(lines) + "\n"
