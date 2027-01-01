"""Identity check (ТЗ ID-001, ID-002): the result, the date and the method are stored; nothing else.

A confirmed phone (every account signs in by SMS) plus a confirmed identity give the free
«Проверенный продавец» badge (reputation.verified_seller). The eGov path goes through core/egov.py.

The legal basis and the method are not approved yet (ТЗ 18), so the integration is conditional:
- "egov": a signature in eGov Mobile behind `core.egov.Provider` (ID-002: 1414 is not a universal OTP or a
  guaranteed API). Off until the owner agrees with SIGEX; in development a stand-in page works. Without a provider
  it answers 503.
- "test": a built-in page in development to walk through the flow (like the test payment page).
- "manual": the person asks for a manual check; a staff member decides from documents shown outside the app.
The IIN, the state full name and the address are never stored or shown; the public profile only says
«Личность подтверждена». Settings may require it for publishing (`SAUDA_IDENTITY_REQUIRED`).
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import threading
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..core import egov, notify
from ..core.config import settings
from ..core.db import AccountRow, IdentityCheckRow, SessionLocal, utcnow
from ..core.models import Account
from ..core.ratelimit import RateLimiter
from ..core.rbac import Perm, require
from .auth import current_account

router = APIRouter(prefix="/identity", tags=["identity"])
log = logging.getLogger("sauda.identity")
sign_limiter = RateLimiter(limit=10, window_seconds=60 * 60, name="egov-sign")
METHODS = {"egov": "eGov или банк", "test": "Тестовая проверка", "manual": "Ручная проверка"}


class CheckOut(BaseModel):
    id: str
    method: str
    status: str  # pending | verified | rejected
    started_at: datetime
    decided_at: datetime | None = None
    note: str = ""
    url: str = ""
    provider: str = ""  # eGov: stub | sigex, so the app knows which screen to show


class StartIn(BaseModel):
    method: str = Field(pattern="^(egov|test|manual)$")


class DecideIn(BaseModel):
    verified: bool
    note: str = Field(default="", max_length=300)


def _out(r: IdentityCheckRow) -> CheckOut:
    url = name = ""
    if r.status == "pending" and r.method == "test":
        url = f"/identity/test/{r.id}"
    elif r.status == "pending" and r.method == "egov" and (p := egov.provider()) is not None:
        url, name = p.start_url(r.id), p.name
    return CheckOut(provider=name, id=r.id, method=r.method, status=r.status, started_at=r.started_at, decided_at=r.decided_at,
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
    if method == "egov" and egov.provider() is None:
        raise HTTPException(503, "Проверка через eGov ещё не подключена: нужен договор и официальный доступ. "
                                 "Можно запросить ручную проверку.")
    if method == "test" and settings.environment != "development":
        raise HTTPException(404, "Нет такого способа")
    with SessionLocal.begin() as s:
        open_ = s.scalar(select(IdentityCheckRow).where(IdentityCheckRow.account_id == account.id,
                                                        IdentityCheckRow.status == "pending"))
        if open_ and open_.method == method:
            return _out(open_)
        if open_:  # switching method: the old request is closed, a new one starts
            open_.status, open_.decided_at, open_.note = "rejected", utcnow(), "Выбран другой способ"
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


MIN_AGE = 18


def egov_result(check_id: str, iin: str, ok: bool, source: str) -> CheckOut:
    """eGov answered: check the IIN it returned, keep only its HMAC, and decide."""
    with SessionLocal() as s:
        row = s.get(IdentityCheckRow, check_id)
        if row is None or row.method != "egov":
            raise HTTPException(404, "Проверка не найдена")
        if row.status != "pending":
            return _out(row)
        account_id = row.account_id
    if not ok:
        return decide(check_id, False, "Отказ в eGov", source)
    iin = "".join(ch for ch in iin if ch.isdigit())
    born = egov.birth_date(iin)
    if born is None:
        return decide(check_id, False, "eGov вернул неверный ИИН", source)
    if egov.age(born) < MIN_AGE:
        return decide(check_id, False, "Продавать через Sauda можно с 18 лет", source)
    digest = egov.subject_hash(iin)
    with SessionLocal.begin() as s:
        taken = s.scalar(select(IdentityCheckRow.id).where(IdentityCheckRow.subject_hash == digest,
                                                           IdentityCheckRow.status == "verified",
                                                           IdentityCheckRow.account_id != account_id).limit(1))
        if not taken:
            s.get(IdentityCheckRow, check_id).subject_hash = digest
    if taken:
        return decide(check_id, False, "Этот ИИН уже подтверждён в другом аккаунте", source)
    return decide(check_id, True, "Подтверждено через eGov", source)


class SigningOut(BaseModel):
    qr: str  # picture, base64
    link: str = ""  # opens eGov Mobile on this phone


def egov_sign(account: Account, check_id: str) -> SigningOut:
    """Show a QR and wait for the signature in the background; the page asks for the check's status."""
    p = egov.provider()
    check = next((c for c in checks(account.id) if c.id == check_id), None)
    if not isinstance(p, egov.SigexProvider) or check is None or check.method != "egov":
        raise HTTPException(404, "Нет такой проверки")
    if check.status != "pending":
        raise HTTPException(409, "Проверка уже завершена")
    sign_limiter.hit(account.id)
    try:
        signing = p.open(check_id)
    except egov.EgovError as exc:
        log.warning("egov: %s", exc)
        raise HTTPException(502, "eGov сейчас не отвечает, попробуйте позже") from exc
    threading.Thread(target=_wait_signature, args=(p, check_id, signing), daemon=True).start()
    return SigningOut(qr=signing.qr, link=signing.link)


def _wait_signature(p: egov.SigexProvider, check_id: str, signing: egov.Signing) -> None:
    try:
        iin = p.wait(signing)
        egov_result(check_id, iin or "", iin is not None, "provider:sigex")
    except egov.EgovError as exc:  # the check stays open: the person can ask for a new QR
        log.warning("egov: %s", exc)
    except Exception:
        log.exception("egov: waiting for the signature")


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


@router.post("/{check_id}/egov-sign", response_model=SigningOut)
def post_egov_sign(check_id: str, account: Account = Depends(current_account)):
    return egov_sign(account, check_id)


class EgovStubIn(BaseModel):
    iin: str = Field(default="", max_length=20)
    ok: bool = True


@router.post("/{check_id}/egov-stub", response_model=CheckOut)
def post_egov_stub(check_id: str, body: EgovStubIn, account: Account = Depends(current_account)):
    """Development only: the app's stand-in for eGov Mobile, like the test cashier for payments."""
    if not isinstance(egov.provider(), egov.StubProvider) or check_id not in {c.id for c in checks(account.id)}:
        raise HTTPException(404, "Нет такой проверки")
    return egov_result(check_id, body.iin, body.ok, "provider:egov-stub")


class WebhookIn(BaseModel):
    check_id: str
    verified: bool
    iin: str = Field(default="", max_length=20)  # eGov: the IIN from the signed certificate; never stored


@router.post("/webhook/{provider_name}")
async def webhook(provider_name: str, request: Request, x_signature: str = Header(default="")):
    """For the future eGov/bank provider: an HMAC-signed result of a check."""
    raw = await request.body()
    if not settings.identity_webhook_secret or not hmac.compare_digest(x_signature, sign(raw)):
        raise HTTPException(401, "Неверная подпись")
    body = WebhookIn.model_validate_json(raw)
    with SessionLocal() as s:
        row = s.get(IdentityCheckRow, body.check_id)
        is_egov = row is not None and row.method == "egov"
    if is_egov:
        return egov_result(body.check_id, body.iin, body.verified, f"provider:{provider_name}"[:36])
    return decide(body.check_id, body.verified, decided_by=f"provider:{provider_name}"[:36])
