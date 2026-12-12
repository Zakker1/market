"""Trust checks done by staff: appeals against account restrictions (PROF-004) and business verification (ID-003).

Appeal: a restricted person proves they own the number with an SMS code at sign-in; instead of a session they get
a short-lived appeal token. The appeal is accepted within 14 days of the restriction and is reviewed by a staff
member other than the one who restricted the account.

Business verification: a business seller sends the company name and BIN (12 digits, with the check digit of
Kazakhstan's BIN/IIN). A staff member compares them with the documents and sets the «Бизнес подтверждён» mark.
"""
from __future__ import annotations

import secrets
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from ..core import notify, repo
from ..core.db import AccountAppealRow, AccountRow, BusinessRequestRow, SessionLocal, utcnow
from ..core.models import Account
from ..core.rbac import Perm, require
from .auth import current_account

router = APIRouter(prefix="/trust", tags=["trust"])

APPEAL_WINDOW = timedelta(days=14)
require_staff = require(Perm.moderate)


class AppealIn(BaseModel):
    token: str = Field(min_length=20, max_length=80)
    text: str = Field(min_length=10, max_length=2000)


class Decision(BaseModel):
    decision: Literal["approve", "reject"]
    note: str = Field(default="", max_length=1000)


class BusinessIn(BaseModel):
    company: str = Field(min_length=2, max_length=200)
    bin: str
    text: str = Field(default="", max_length=1000)

    @field_validator("bin")
    @classmethod
    def _bin(cls, v: str) -> str:
        v = "".join(ch for ch in v if ch.isdigit())
        if not valid_bin(v):
            raise ValueError("БИН: 12 цифр, проверьте номер")
        return v


def valid_bin(v: str) -> bool:
    """Check digit of a BIN/IIN: weights 1..11, and if the sum mod 11 is 10, weights 3..11,1,2."""
    if len(v) != 12 or not v.isdigit():
        return False
    d = [int(c) for c in v]
    check = sum(d[i] * (i + 1) for i in range(11)) % 11
    if check == 10:
        check = sum(d[i] * ((i + 2) % 11 + 1) for i in range(11)) % 11
    return check != 10 and check == d[11]


def _row(r) -> dict:
    return {c.name: getattr(r, c.name) for c in r.__table__.columns}


# ---------- appeals ----------

def appeal_token(account: Account) -> str | None:
    """Issued when a restricted person passes the SMS check; None once the 14 days have passed."""
    if not account.blocked_at or utcnow() - account.blocked_at > APPEAL_WINDOW:
        return None
    token = secrets.token_urlsafe(24)
    repo.put_confirm_code("appeal:" + token[:12], account.id, token)
    return token


def file_appeal(body: AppealIn) -> dict:
    account_id = repo.check_confirm_code("appeal:" + body.token[:12], body.token)
    if not account_id:
        raise HTTPException(400, "Ссылка для обжалования устарела. Войдите ещё раз, чтобы получить новую.")
    acc = repo.account_by_id(account_id)
    if acc is None or not acc.blocked:
        raise HTTPException(409, "Аккаунт не ограничен")
    if not acc.blocked_at or utcnow() - acc.blocked_at > APPEAL_WINDOW:
        raise HTTPException(409, "Обжаловать можно в течение 14 дней после ограничения")
    with SessionLocal.begin() as s:
        if s.scalar(select(AccountAppealRow.id).where(AccountAppealRow.account_id == account_id,
                                                      AccountAppealRow.status == "open")):
            raise HTTPException(409, "Апелляция уже на рассмотрении")
        row = AccountAppealRow(account_id=account_id, text=body.text.strip())
        s.add(row)
        s.flush()
        out = _row(row)
    repo.audit(account_id, "account.appeal", "account", account_id)
    return out


def appeals(status: str = "open") -> list[dict]:
    with SessionLocal() as s:
        rows = s.scalars(select(AccountAppealRow).where(AccountAppealRow.status == status)
                         .order_by(AccountAppealRow.created_at)).all()
        out = []
        for r in rows:
            acc = s.get(AccountRow, r.account_id)
            out.append(_row(r) | {"name": acc.name, "reason": acc.blocked_reason, "blocked_at": acc.blocked_at,
                                  "blocked_by": acc.blocked_by})
        return out


def decide_appeal(appeal_id: int, body: Decision, staff: Account) -> dict:
    with SessionLocal.begin() as s:
        r = s.get(AccountAppealRow, appeal_id)
        if r is None:
            raise HTTPException(404, "Апелляция не найдена")
        if r.status != "open":
            raise HTTPException(409, "Апелляция уже рассмотрена")
        acc = s.get(AccountRow, r.account_id)
        if acc.blocked_by == staff.id:
            raise HTTPException(409, "Апелляцию рассматривает другой сотрудник, не тот, кто ограничил аккаунт")
        r.status, r.decision, r.note, r.resolver_id, r.resolved_at = "resolved", body.decision, body.note, staff.id, utcnow()
        out = _row(r)
    if body.decision == "approve":
        repo.set_blocked(out["account_id"], False)
        notify.notify(out["account_id"], "moderation", "Ограничение аккаунта снято",
                      body.note or "Апелляция удовлетворена. Можно снова входить и публиковать объявления.", "/profile")
    repo.audit(staff.id, f"account.appeal_{body.decision}", "account", out["account_id"], {"note": body.note})
    return out


# ---------- business verification ----------

def request_business(account: Account, body: BusinessIn) -> dict:
    if account.seller_type != "business":
        raise HTTPException(409, "Сначала выберите в профиле тип продавца «Бизнес»")
    if account.business_verified:
        raise HTTPException(409, "Бизнес уже подтверждён")
    with SessionLocal.begin() as s:
        if s.scalar(select(BusinessRequestRow.id).where(BusinessRequestRow.account_id == account.id,
                                                        BusinessRequestRow.status == "open")):
            raise HTTPException(409, "Заявка уже на проверке")
        row = BusinessRequestRow(account_id=account.id, company=body.company.strip(), bin=body.bin, text=body.text.strip())
        s.add(row)
        s.flush()
        return _row(row)


def business_requests(status: str = "open", account_id: str | None = None) -> list[dict]:
    with SessionLocal() as s:
        q = select(BusinessRequestRow).order_by(BusinessRequestRow.created_at.desc())
        q = q.where(BusinessRequestRow.account_id == account_id) if account_id else q.where(BusinessRequestRow.status == status)
        return [_row(r) for r in s.scalars(q)]


def decide_business(request_id: int, body: Decision, staff: Account) -> dict:
    with SessionLocal.begin() as s:
        r = s.get(BusinessRequestRow, request_id)
        if r is None:
            raise HTTPException(404, "Заявка не найдена")
        if r.status != "open":
            raise HTTPException(409, "Заявка уже рассмотрена")
        if r.account_id == staff.id:
            raise HTTPException(409, "Свою заявку проверяет другой сотрудник")
        r.status, r.decision, r.note, r.resolver_id, r.resolved_at = "resolved", body.decision, body.note, staff.id, utcnow()
        if body.decision == "approve":
            s.get(AccountRow, r.account_id).business_verified = True
        out = _row(r)
    title = "Бизнес подтверждён" if body.decision == "approve" else "Бизнес не подтверждён"
    text = body.note or ("Отметка «Бизнес подтверждён» появилась в профиле и объявлениях." if body.decision == "approve"
                         else "Данные не совпали с документами. Исправьте и отправьте заявку снова.")
    notify.notify(out["account_id"], "moderation", title, text, "/profile")
    repo.audit(staff.id, f"business.{body.decision}", "account", out["account_id"], {"note": body.note})
    return out


def revoke_business(account_id: str) -> None:
    """Changing the seller type away from business removes the mark."""
    with SessionLocal.begin() as s:
        acc = s.get(AccountRow, account_id)
        if acc is not None:
            acc.business_verified = False


# ---------- endpoints ----------

@router.post("/appeals", status_code=201)
def post_appeal(body: AppealIn):
    """File an appeal with the token returned (header X-Appeal-Token) when sign-in was refused."""
    return file_appeal(body)


@router.get("/appeals")
def list_appeals(_: Account = Depends(require_staff)):
    return appeals()


@router.post("/appeals/{appeal_id}")
def post_appeal_decision(appeal_id: int, body: Decision, staff: Account = Depends(require_staff)):
    return decide_appeal(appeal_id, body, staff)


@router.post("/business", status_code=201)
def post_business(body: BusinessIn, account: Account = Depends(current_account)):
    return request_business(account, body)


@router.get("/business/mine")
def my_business(account: Account = Depends(current_account)):
    return business_requests(account_id=account.id)


@router.get("/business")
def list_business(_: Account = Depends(require_staff)):
    return business_requests()


@router.post("/business/{request_id}")
def post_business_decision(request_id: int, body: Decision, staff: Account = Depends(require_staff)):
    return decide_business(request_id, body, staff)
