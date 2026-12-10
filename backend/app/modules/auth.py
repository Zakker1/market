"""Auth & Identity module: SMS login.

The SMS provider is not connected yet. In development the code is fixed
(settings.dev_sms_code) and is never sent anywhere.
"""
from __future__ import annotations

import re
import secrets
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, field_validator

from ..core import store
from ..core.config import settings
from ..core.models import Account

router = APIRouter(prefix="/auth", tags=["auth"])

PHONE_RE = re.compile(r"^\+7\d{10}$")


def normalize_phone(raw: str) -> str:
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 11 and digits[0] in "78":
        digits = digits[1:]
    return "+7" + digits


class StartIn(BaseModel):
    phone: str

    @field_validator("phone")
    @classmethod
    def check_phone(cls, v: str) -> str:
        v = normalize_phone(v)
        if not PHONE_RE.match(v):
            raise ValueError("Номер должен быть казахстанским: +7 и 10 цифр")
        return v


class VerifyIn(StartIn):
    code: str


class TokenOut(BaseModel):
    token: str
    account: Account


@router.post("/start")
def start(body: StartIn):
    store.PENDING_CODES[body.phone] = settings.dev_sms_code
    return {"sent": True, "phone": body.phone}


@router.post("/verify", response_model=TokenOut)
def verify(body: VerifyIn):
    expected = store.PENDING_CODES.get(body.phone)
    if expected is None or not secrets.compare_digest(expected, body.code.strip()):
        raise HTTPException(400, "Неверный код")
    del store.PENDING_CODES[body.phone]
    account = next((a for a in store.ACCOUNTS.values() if a.phone == body.phone), None)
    if account is None:
        account = Account(id=str(uuid.uuid4()), phone=body.phone, created_at=datetime.now(timezone.utc))
        store.ACCOUNTS[account.id] = account
    token = secrets.token_urlsafe(32)
    store.SESSIONS[token] = account.id
    return TokenOut(token=token, account=account)


def current_account(authorization: str = Header(default="")) -> Account:
    token = authorization.removeprefix("Bearer ").strip()
    account_id = store.SESSIONS.get(token)
    if not account_id:
        raise HTTPException(401, "Требуется вход")
    return store.ACCOUNTS[account_id]


@router.post("/logout")
def logout(authorization: str = Header(default=""), _: Account = Depends(current_account)):
    store.SESSIONS.pop(authorization.removeprefix("Bearer ").strip(), None)
    return {"ok": True}
