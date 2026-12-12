"""Account security: devices and sessions (AUTH-005), changing the email (AUTH-004) and the phone (AUTH-003).

Codes for email go through the email provider, codes for a new phone by SMS; in development with console
providers the fixed dev code is used and nothing leaves the machine, as with sign-in.
"""
from __future__ import annotations

import logging
import secrets
from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, EmailStr

from ..core import channels, repo
from ..core.config import settings
from ..core.models import Account
from ..core.ratelimit import client_ip, ip_limiter, sms_limiter
from .auth import StartIn, current_account

router = APIRouter(prefix="/account", tags=["account"])
log = logging.getLogger("sauda.account")


class SessionOut(BaseModel):
    id: str
    device: str
    created_at: datetime
    last_seen: datetime
    current: bool


def _token(authorization: str) -> str:
    return authorization.removeprefix("Bearer ").strip()


@router.get("/sessions", response_model=list[SessionOut])
def sessions(account: Account = Depends(current_account), authorization: str = Header(default="")):
    """Devices signed in to the account; sessions unused for 90 days end by themselves."""
    return repo.sessions_of(account.id, _token(authorization))


@router.delete("/sessions/{session_id}", status_code=204)
def end_session(session_id: str, account: Account = Depends(current_account)):
    if not repo.end_sessions(account.id, session_id=session_id):
        raise HTTPException(404, "Сеанс не найден")
    repo.audit(account.id, "session.end", "account", account.id)


@router.post("/sessions/end-others")
def end_others(account: Account = Depends(current_account), authorization: str = Header(default="")):
    n = repo.end_sessions(account.id, keep_token=_token(authorization))
    repo.audit(account.id, "session.end_others", "account", account.id, {"count": n})
    return {"ended": n}


# ---------- codes ----------

def _code(provider) -> str:
    console = isinstance(provider, channels.Console) and settings.environment == "development"
    return settings.dev_sms_code if console else f"{secrets.randbelow(1_000_000):06d}"


def _mail(to: str, subject: str, text: str) -> None:
    try:
        channels.retry(lambda: channels.email.send(to, subject, text))
    except Exception as exc:
        raise HTTPException(503, "Не удалось отправить письмо. Попробуйте позже.") from exc


def _limit(request: Request, account: Account) -> None:
    sms_limiter.hit(f"acc:{account.id}")
    ip_limiter.hit(f"ip:{client_ip(request)}")


# ---------- email (AUTH-004) ----------

class EmailStart(BaseModel):
    email: EmailStr


class EmailConfirm(BaseModel):
    code_new: str
    code_old: str = ""


@router.post("/email/start")
def email_start(body: EmailStart, request: Request, account: Account = Depends(current_account)):
    """Codes go to the new address and, if the account already has a confirmed one, to the old address too."""
    new = str(body.email).lower()
    if account.email_verified and new == account.email.lower():
        raise HTTPException(409, "Этот адрес уже подтверждён")
    if repo.email_taken(new, account.id):
        raise HTTPException(409, "Этот адрес уже привязан к другому аккаунту")
    _limit(request, account)
    code = _code(channels.email)
    repo.put_confirm_code(f"email-new:{account.id}", new, code)
    _mail(new, f"Код подтверждения {settings.app_name}", f"Код для подтверждения адреса: {code}")
    both = account.email_verified
    if both:
        old_code = _code(channels.email)
        repo.put_confirm_code(f"email-old:{account.id}", account.email, old_code)
        _mail(account.email, f"Смена email в {settings.app_name}",
              f"Запрошена смена адреса на {new}. Код подтверждения: {old_code}. Если это не вы, ничего не делайте.")
    return {"sent": True, "old_code_needed": both}


@router.post("/email/confirm", response_model=Account)
def email_confirm(body: EmailConfirm, account: Account = Depends(current_account)):
    """The address changes only after every code is right; both addresses are told about it."""
    old_key, new_key = f"email-old:{account.id}", f"email-new:{account.id}"
    if account.email_verified and not repo.check_confirm_code(old_key, body.code_old, consume=False):
        raise HTTPException(400, "Неверный или просроченный код со старого адреса")
    new = repo.check_confirm_code(new_key, body.code_new)
    if not new:
        raise HTTPException(400, "Неверный или просроченный код с нового адреса")
    repo.drop_confirm_code(old_key)
    old = account.email if account.email_verified else ""
    updated = repo.update_account(account.id, email=new, email_verified=True)
    repo.audit(account.id, "account.email", "account", account.id)
    for to in filter(None, {old, new}):
        try:
            channels.email.send(to, f"Email в {settings.app_name} изменён", f"Адрес для писем теперь: {new}.")
        except Exception:  # noqa: BLE001 - the change is done; a lost notice is not a reason to fail it
            log.warning("email-change notice to %s failed", to)
    return updated


# ---------- phone (AUTH-003) ----------

class PhoneStart(StartIn):
    pass


class PhoneConfirm(BaseModel):
    email_code: str
    sms_code: str


@router.post("/phone/start")
def phone_start(body: PhoneStart, request: Request, account: Account = Depends(current_account)):
    """Needs a confirmed email: one code goes there, another by SMS to the new number."""
    if not account.email_verified:
        raise HTTPException(409, "Сначала подтвердите email: смена номера подтверждается письмом")
    if body.phone == account.phone:
        raise HTTPException(409, "Это ваш текущий номер")
    if repo.account_by_phone(body.phone):
        raise HTTPException(409, "Этот номер уже занят")
    _limit(request, account)
    sms_limiter.hit(f"phone:{body.phone}")
    mail_code, sms_code = _code(channels.email), _code(channels.sms)
    repo.put_confirm_code(f"phone-mail:{account.id}", body.phone, mail_code)
    repo.put_confirm_code(f"phone-sms:{account.id}", body.phone, sms_code)
    _mail(account.email, f"Смена номера в {settings.app_name}",
          f"Запрошена смена номера на {body.phone}. Код подтверждения: {mail_code}. Если это не вы, ничего не делайте.")
    try:
        channels.retry(lambda: channels.sms.send(body.phone, f"Код смены номера в {settings.app_name}: {sms_code}"))
    except Exception as exc:
        raise HTTPException(503, "Не удалось отправить SMS. Попробуйте позже.") from exc
    return {"sent": True, "phone": body.phone}


@router.post("/phone/confirm", response_model=Account)
def phone_confirm(body: PhoneConfirm, account: Account = Depends(current_account)):
    mail_key, sms_key = f"phone-mail:{account.id}", f"phone-sms:{account.id}"
    if not repo.check_confirm_code(mail_key, body.email_code, consume=False):
        raise HTTPException(400, "Неверный или просроченный код из письма")
    phone = repo.check_confirm_code(sms_key, body.sms_code)
    if not phone:
        raise HTTPException(400, "Неверный или просроченный код из SMS")
    repo.drop_confirm_code(mail_key)
    if repo.account_by_phone(phone):
        raise HTTPException(409, "Этот номер уже занят")
    updated = repo.update_account(account.id, phone=phone)
    repo.audit(account.id, "account.phone", "account", account.id)
    try:
        channels.email.send(account.email, f"Номер в {settings.app_name} изменён",
                            f"Теперь вход в аккаунт по номеру {phone}.")
    except Exception:  # noqa: BLE001 - only a courtesy notice
        log.warning("phone-change notice failed for %s", account.id)
    return updated
