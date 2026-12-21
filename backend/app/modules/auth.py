"""Auth & Identity module: sign-in by phone number and a one-time code.

The code goes out through Telegram, WhatsApp or SMS, whichever is set up (core/otp.py, ADR-0005).
In development with no channel set up the code is fixed (settings.dev_sms_code) and nothing is sent.
"""
from __future__ import annotations

import logging
import re
import secrets
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field, field_validator

from ..core import channels, legal, otp, pow, privacy, repo
from ..core.config import settings
from ..core.models import Account
from ..core.ratelimit import client_ip, code_fail_limiter, ip_limiter, sms_limiter

router = APIRouter(prefix="/auth", tags=["auth"])
log = logging.getLogger("sauda.auth")

PHONE_RE = re.compile(r"^\+7\d{10}$")


def normalize_phone(raw: str) -> str:
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 11 and digits[0] in "78":
        digits = digits[1:]
    return "+7" + digits


class StartIn(BaseModel):
    phone: str
    channel: Literal["telegram", "whatsapp", "sms"] | None = None  # the person's choice; default order otherwise
    pow: str | None = Field(None, max_length=200, description="Решение задачи из ответа 428: salt.bits.exp.sig.nonce")

    @field_validator("phone")
    @classmethod
    def check_phone(cls, v: str) -> str:
        v = normalize_phone(v)
        if not PHONE_RE.match(v):
            raise ValueError("Номер должен быть казахстанским: +7 и 10 цифр")
        return v


class VerifyIn(StartIn):
    code: str
    accept_terms: bool = False  # the person accepted the current terms, privacy policy and rules (ТЗ 16)


class TokenOut(BaseModel):
    token: str
    account: Account
    restored: bool = False  # this sign-in cancelled a deactivation or a scheduled deletion


@router.post("/start")
def start(body: StartIn, request: Request):
    # Limit by number and by address: stops SMS flooding of one phone and scanning from one place.
    ip_limiter.hit(f"ip:{client_ip(request)}")
    if pow.needed(client_ip(request)) and not pow.check(body.pow):  # ADR-0006: a small cost for scripted requests
        raise HTTPException(428, {"message": "Подтвердите, что вы не робот: страница решит задачу сама.",
                                  "challenge": pow.challenge()})
    sms_limiter.hit(f"phone:{body.phone}")  # after the task: the retry with the answer must not count twice
    ready = otp.configured()
    dev = settings.environment == "development" and not ready
    code = settings.dev_sms_code if dev else f"{secrets.randbelow(10**6):06d}"
    # Store review (Apple 2.1, Google Play): one test number with a fixed code, given to the reviewers in the
    # store console. Nothing is sent to it; prodcheck insists on six digits and warns while it is switched on.
    review = bool(settings.review_phone) and body.phone == settings.review_phone and bool(settings.review_code)
    if review:
        code = settings.review_code
    repo.put_sms_code(body.phone, code)
    channel = "dev" if dev else "sms"
    if not dev and not review:
        try:
            channel = otp.deliver(body.phone, code, prefer=body.channel)
        except otp.NotSent as exc:
            hint = " Откройте нашего бота в Telegram и поделитесь номером." if settings.telegram_bot_username else ""
            raise HTTPException(503, "Не удалось отправить код." + hint + " Попробуйте позже.") from exc
    return {"sent": True, "phone": body.phone, "channel": channel, "channels": ready,
            "telegram_bot": settings.telegram_bot_username or None}


def device_name(user_agent: str) -> str:
    """A readable device label from the User-Agent, e.g. "Chrome, Windows" or "Sauda, Android"."""
    ua = user_agent or ""
    browser = next((name for key, name in (("Sauda", "Приложение Sauda"), ("Dart", "Приложение Sauda"),
                                           ("Edg/", "Edge"), ("OPR/", "Opera"), ("YaBrowser", "Яндекс Браузер"),
                                           ("Firefox/", "Firefox"), ("Chrome/", "Chrome"), ("Safari/", "Safari"))
                    if key in ua), "Браузер")
    system = next((name for key, name in (("Android", "Android"), ("iPhone", "iPhone"), ("iPad", "iPad"),
                                          ("Windows", "Windows"), ("Mac OS", "macOS"), ("Linux", "Linux")) if key in ua),
                  "")
    return f"{browser}, {system}" if system else browser


def open_session(account: Account, user_agent: str) -> str:
    """Session for a confirmed sign-in; a letter goes to a confirmed email when the device is new (AUTH-005)."""
    device = device_name(user_agent)
    token = repo.create_session(account.id, device)
    if account.email_verified and repo.is_new_device(account.id, device):
        try:
            channels.email.send(account.email, f"Вход в {settings.app_name} с нового устройства",
                                f"В ваш аккаунт вошли: {device}. Если это были не вы, завершите сеанс в разделе "
                                "«Безопасность» профиля и смените номер.")
        except Exception:  # noqa: BLE001 - the letter is a courtesy; sign-in must not fail because mail is down
            log.warning("new-device email failed for %s", account.id)
    return token


@router.post("/verify", response_model=TokenOut)
def verify(body: VerifyIn, request: Request):
    ip_limiter.hit(f"verify:{client_ip(request)}")  # guessing codes across many numbers from one place
    code_fail_limiter.check(f"phone:{body.phone}")
    if not repo.check_sms_code(body.phone, body.code.strip()[:12]):
        code_fail_limiter.hit(f"phone:{body.phone}")
        known = repo.account_by_phone(body.phone)
        repo.audit(known.id if known else None, "auth.login_failed", "phone", body.phone)
        raise HTTPException(400, "Неверный или просроченный код")
    account = repo.get_or_create_account(body.phone)
    if body.phone in admin_phones() and account.role != "admin" and not account.blocked:
        account = repo.set_role(body.phone, "admin")  # the owner's own numbers (ADR-0017)
        repo.audit(account.id, "staff.bootstrap", "account", account.id)
    if account.blocked:
        repo.audit(account.id, "auth.login_blocked", "account", account.id)
        from .trust import appeal_token  # PROF-004: the SMS check proves the number, so the person may appeal

        token = appeal_token(account)
        raise HTTPException(403, "Аккаунт заблокирован. Обратитесь в поддержку.",
                            headers={"X-Appeal-Token": token} if token else None)
    if body.accept_terms:
        legal.accept(account.id, legal.missing(account.id))
    restored = privacy.reactivate(account.id)  # signing in cancels deactivation and a scheduled deletion
    if restored:
        account = repo.account_by_id(account.id)
        repo.audit(account.id, "account.reactivate", "account", account.id)
    ua = request.headers.get("user-agent", "")
    repo.audit(account.id, "auth.login", "account", account.id, {"устройство": device_name(ua)})
    return TokenOut(token=open_session(account, ua), account=account, restored=restored)


def admin_phones() -> set[str]:
    return {normalize_phone(raw) for raw in settings.admin_phones.split(",") if raw.strip()}


class StaffCodeIn(BaseModel):
    code: str = Field(min_length=6, max_length=12)


@router.post("/staff-2fa")
def staff_2fa(body: StaffCodeIn, authorization: str = Header(default="")):
    """The app's version of /admin/2fa: confirms this session for staff work with a code from the authenticator.
    The app does not set up the authenticator: the first time is on the site, where the QR is shown."""
    from ..core import staff2fa

    token = authorization.removeprefix("Bearer ").strip()
    account = repo.account_for_token(token)
    if account is None:
        raise HTTPException(401, "Требуется вход")
    if not account.role_pending:
        return {"ok": True, "role": account.role}
    if not repo.totp_state(account.id)["on"]:
        raise HTTPException(409, "Сначала подключите приложение-аутентификатор на сайте: /admin")
    if staff2fa.verify(account, body.code) is None:
        raise HTTPException(400, "Неверный код")
    repo.confirm_staff_session(token)
    repo.audit(account.id, "staff.2fa", "account", account.id, {"setup": False})
    return {"ok": True, "role": account.role_pending}


def current_account(authorization: str = Header(default="")) -> Account:
    token = authorization.removeprefix("Bearer ").strip()
    account = repo.account_for_token(token)
    if account is None:
        raise HTTPException(401, "Требуется вход")
    return account


@router.post("/logout")
def logout(authorization: str = Header(default=""), account: Account = Depends(current_account)):
    repo.audit(account.id, "auth.logout", "account", account.id)
    repo.delete_session(authorization.removeprefix("Bearer ").strip())
    return {"ok": True}
