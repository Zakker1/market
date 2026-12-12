"""Identity check (ТЗ ID-001, ID-002): the result, the date and the method are stored; nothing else.

The legal basis and the method are not approved yet (ТЗ 18), so the integration is conditional:
- "egov": a government or bank KYC provider behind `Provider`. Not connected until there is a contract and
  official access (ID-002: 1414 is not a universal OTP or a guaranteed API). Until then it answers 503.
- "test": a built-in page in development to walk through the flow (like the test payment page).
- "manual": the person asks for a manual check; a staff member decides from documents shown outside the app.
The IIN, the state full name and the address are never stored or shown; the public profile only says
«Личность подтверждена». Settings may require it for publishing (`SAUDA_IDENTITY_REQUIRED`).
"""
from __future__ import annotations

import hashlib
import hmac
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..core import notify
from ..core.config import settings
from ..core.db import AccountRow, IdentityCheckRow, SessionLocal, utcnow
from ..core.models import Account
from ..core.rbac import Perm, require
from .auth import current_account

router = APIRouter(prefix="/identity", tags=["identity"])
METHODS = {"egov": "eGov или банк", "test": "Тестовая проверка", "manual": "Ручная проверка"}


class CheckOut(BaseModel):
    id: str
    method: str
    status: str  # pending | verified | rejected
    started_at: datetime
    decided_at: datetime | None = None
    note: str = ""
    url: str = ""


class StartIn(BaseModel):
    method: str = Field(pattern="^(egov|test|manual)$")


class DecideIn(BaseModel):
    verified: bool
    note: str = Field(default="", max_length=300)


def _out(r: IdentityCheckRow) -> CheckOut:
    url = f"/identity/test/{r.id}" if r.method == "test" and r.status == "pending" else ""
    return CheckOut(id=r.id, method=r.method, status=r.status, started_at=r.started_at, decided_at=r.decided_at,
                    note=r.note or "", url=url)


def verified_at(account_id: str) -> datetime | None:
    with SessionLocal() as s:
        acc = s.get(AccountRow, account_id)
        return acc.identity_verified_at if acc else None


def checks(account_id: str) -> list[CheckOut]:
    with SessionLocal() as s:
        rows = s.scalars(select(IdentityCheckRow).where(IdentityCheckRow.account_id == account_id)
                         .order_by(IdentityCheckRow.started_at.desc()).limit(20)).all()
        return [_out(r) for r in rows]


def start(account: Account, method: str) -> CheckOut:
    if verified_at(account.id):
        raise HTTPException(409, "Личность уже подтверждена")
    if method == "egov":
        raise HTTPException(503, "Проверка через eGov ещё не подключена: нужен договор и официальный доступ. "
                                 "Можно запросить ручную проверку.")
    if method == "test" and settings.environment != "development":
        raise HTTPException(404, "Нет такого способа")
    with SessionLocal.begin() as s:
        open_ = s.scalar(select(IdentityCheckRow).where(IdentityCheckRow.account_id == account.id,
                                                        IdentityCheckRow.status == "pending"))
        if open_:
            return _out(open_)
        row = IdentityCheckRow(id=str(uuid.uuid4()), account_id=account.id, method=method)
        s.add(row)
        s.flush()
        return _out(row)


def decide(check_id: str, verified: bool, note: str = "", decided_by: str | None = None) -> CheckOut:
    """Applied once: a repeated answer from a provider changes nothing."""
    with SessionLocal.begin() as s:
        row = s.get(IdentityCheckRow, check_id)
        if row is None:
            raise HTTPException(404, "Проверка не найдена")
        if row.status != "pending":
            return _out(row)
        row.status, row.decided_at, row.note, row.decided_by = ("verified" if verified else "rejected"), utcnow(), \
            note[:300], decided_by
        if verified:
            s.get(AccountRow, row.account_id).identity_verified_at = row.decided_at
        out, account_id = _out(row), row.account_id
    notify.notify(account_id, "moderation", "Личность подтверждена" if verified else "Проверка личности не пройдена",
                  note or ("Отметка появилась в профиле." if verified else "Можно попробовать ещё раз."), "/profile#identity")
    return out


def require_identity(account: Account) -> None:
    if settings.identity_required and not verified_at(account.id):
        raise HTTPException(403, "Для публикации нужно подтвердить личность в профиле")


def sign(body: bytes) -> str:
    return hmac.new(settings.identity_webhook_secret.encode(), body, hashlib.sha256).hexdigest()


@router.get("", response_model=list[CheckOut])
def get_checks(account: Account = Depends(current_account)):
    return checks(account.id)


@router.post("", response_model=CheckOut, status_code=201)
def post_check(body: StartIn, account: Account = Depends(current_account)):
    return start(account, body.method)


@router.post("/{check_id}/decision", response_model=CheckOut)
def post_decision(check_id: str, body: DecideIn, staff: Account = Depends(require(Perm.users_block))):
    with SessionLocal() as s:
        row = s.get(IdentityCheckRow, check_id)
        if row is not None and row.account_id == staff.id:
            raise HTTPException(409, "Свою проверку решает другой сотрудник")
    return decide(check_id, body.verified, body.note, staff.id)


class WebhookIn(BaseModel):
    check_id: str
    verified: bool


@router.post("/webhook/{provider_name}")
async def webhook(provider_name: str, request: Request, x_signature: str = Header(default="")):
    """For the future eGov/bank provider: an HMAC-signed result of a check."""
    raw = await request.body()
    if not settings.identity_webhook_secret or not hmac.compare_digest(x_signature, sign(raw)):
        raise HTTPException(401, "Неверная подпись")
    body = WebhookIn.model_validate_json(raw)
    return decide(body.check_id, body.verified, decided_by=f"provider:{provider_name}"[:36])
