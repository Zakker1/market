"""Auth & Identity module: SMS login.

The SMS provider is not connected yet. In development the code is fixed
(settings.dev_sms_code) and is never sent anywhere.
"""
from __future__ import annotations

import re

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, field_validator

from ..core import repo
from ..core.config import settings
from ..core.models import Account
from ..core.ratelimit import client_ip, sms_limiter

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
def start(body: StartIn, request: Request):
    # Limit by number and by address: stops SMS flooding of one phone and scanning from one place.
    sms_limiter.hit(f"phone:{body.phone}")
    sms_limiter.hit(f"ip:{client_ip(request)}")
    # TODO(SMS provider): generate a random code and send it. Until then the dev code is used.
    repo.put_sms_code(body.phone, settings.dev_sms_code)
    return {"sent": True, "phone": body.phone}


@router.post("/verify", response_model=TokenOut)
def verify(body: VerifyIn):
    if not repo.check_sms_code(body.phone, body.code.strip()):
        raise HTTPException(400, "Неверный или просроченный код")
    account = repo.get_or_create_account(body.phone)
    if account.blocked:
        raise HTTPException(403, "Аккаунт заблокирован. Обратитесь в поддержку.")
    return TokenOut(token=repo.create_session(account.id), account=account)


def current_account(authorization: str = Header(default="")) -> Account:
    token = authorization.removeprefix("Bearer ").strip()
    account = repo.account_for_token(token)
    if account is None:
        raise HTTPException(401, "Требуется вход")
    return account


@router.post("/logout")
def logout(authorization: str = Header(default=""), _: Account = Depends(current_account)):
    repo.delete_session(authorization.removeprefix("Bearer ").strip())
    return {"ok": True}
