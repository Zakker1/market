"""Pilot feedback (Roadmap G): anyone can send a note from the site or the app; staff read the list."""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..core import observability, repo
from ..core.db import FeedbackRow, SessionLocal, utcnow
from ..core.models import Account
from ..core.ratelimit import client_ip
from ..core.rbac import Perm, require

router = APIRouter(prefix="/feedback", tags=["feedback"])
KINDS = ("idea", "bug", "complaint", "other")
DAILY_LIMIT = 10


class FeedbackIn(BaseModel):
    kind: str = Field("other", pattern="^(idea|bug|complaint|other)$")
    text: str = Field(min_length=3, max_length=2000)
    page: str = Field("", max_length=200)
    platform: str = Field("web", pattern="^(web|android|ios)$")


class FeedbackOut(BaseModel):
    id: int
    at: datetime
    kind: str
    text: str
    page: str
    platform: str
    account_id: str | None


def send(body: FeedbackIn, account_id: str | None, client: str) -> int:
    since = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    with SessionLocal.begin() as s:
        q = select(FeedbackRow.id).where(FeedbackRow.at >= since, FeedbackRow.client == client)
        if len(s.scalars(q).all()) >= DAILY_LIMIT:
            raise HTTPException(429, "Слишком много сообщений за сегодня")
        row = FeedbackRow(kind=body.kind, text=body.text.strip(), page=body.page, platform=body.platform,
                          account_id=account_id, client=client)
        s.add(row)
        s.flush()
        observability.count(f"feedback_{body.kind}")
        return row.id


@router.post("", status_code=201)
def create(body: FeedbackIn, request: Request, authorization: str = Header(default="")):
    account = repo.account_for_token(authorization.removeprefix("Bearer ").strip())
    # The address comes from the connection (the proxy's, set by uvicorn), never from a header the caller writes:
    # with X-Forwarded-For read here, a new made-up value on every request stepped around the daily limit.
    client = account.id if account else client_ip(request)[:40]
    return {"id": send(body, account.id if account else None, client)}


@router.get("", response_model=list[FeedbackOut])
def list_feedback(kind: str | None = None, _: Account = Depends(require(Perm.users_view))):
    with SessionLocal() as s:
        q = select(FeedbackRow).order_by(FeedbackRow.id.desc()).limit(200)
        if kind:
            q = q.where(FeedbackRow.kind == kind)
        return [FeedbackOut.model_validate(r, from_attributes=True) for r in s.scalars(q)]
