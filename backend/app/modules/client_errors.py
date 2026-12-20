"""Error reports from the website and the mobile app (launch prep, ADR-0014).

Clients never hold a Sentry key: they post here, the server masks personal data and forwards the report to
GlitchTip/Sentry (core/errors.py). Anonymous on purpose (an error may happen before sign-in), so it is small
and limited by address.
"""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from ..core import errors, observability
from ..core.ratelimit import RateLimiter, client_ip

router = APIRouter(tags=["system"])
limiter = RateLimiter(limit=30, window_seconds=10 * 60, name="client-errors")


class ClientError(BaseModel):
    source: Literal["web", "android", "ios", "app-web", "app"]
    message: str = Field(..., min_length=1, max_length=1000)
    stack: str = Field("", max_length=8000)
    page: str = Field("", max_length=300, description="Путь страницы или экрана без параметров")
    version: str = Field("", max_length=40)


@router.post("/client-errors", status_code=202)
def client_error(body: ClientError, request: Request):
    limiter.hit(f"ip:{client_ip(request)}")
    observability.count(f"client_error_{body.source}")
    errors.report_client(body.source, body.message, body.stack,
                         {"page": body.page.split("?")[0], "version": body.version})
    return {"accepted": True}
