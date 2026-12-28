"""Sign-in, sign-out, interface language."""
from __future__ import annotations

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import ValidationError

from ...core import i18n, legal, otp, repo
from ...core.config import settings
from ...modules import auth, trust
from ..ui import COOKIE, render, safe_path, user_of

router = APIRouter(include_in_schema=False)


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request, next: str = "/profile"):
    return render(request, "login.html", step="phone", phone="", error="", next=safe_path(next))


def _needs_terms(phone: str) -> bool:
    acc = repo.account_by_phone(phone)
    return acc is None or bool(legal.missing(acc.id))


@router.post("/login", response_class=HTMLResponse)
def login_submit(request: Request, phone: str = Form(""), code: str = Form(""), next: str = Form("/profile"),
                 accept: str = Form(""), channel: str = Form(""), pow: str = Form("")):
    nxt = safe_path(next)
    try:
        if not code:
            body = auth.StartIn(phone=phone, channel=channel if channel in otp.NAMES else None, pow=pow[:200] or None)
            sent = auth.start(body, request)
            return render(request, "login.html", step="code", phone=body.phone, error="", next=nxt,
                          terms=_needs_terms(body.phone), sent=sent, channel_names=otp.NAMES,
                          dev_code=settings.dev_sms_code if sent["channel"] == "dev" else "")
        result = auth.verify(auth.VerifyIn(phone=phone, code=code, accept_terms=accept == "on"), request)
    except ValidationError:
        return render(request, "login.html", step="phone", phone=phone, next=nxt,
                      error="Введите номер в формате +7 7XX XXX XX XX")
    except HTTPException as exc:
        if exc.status_code == 403:  # restricted: explain and offer an appeal (PROF-004)
            acc = repo.account_by_phone(auth.StartIn(phone=phone).phone)
            return render(request, "login.html", step="blocked", phone=phone, next=nxt, error="",
                          reason=acc.blocked_reason if acc else "",
                          appeal_token=(exc.headers or {}).get("X-Appeal-Token", ""))
        if exc.status_code == 428:  # many requests from this address: the page solves a small task (ADR-0006)
            return render(request, "login.html", step="phone", phone=phone, next=nxt, error="",
                          challenge=exc.detail["challenge"])
        if not code:  # the code could not be sent (limit or no channel reached the person)
            return render(request, "login.html", step="phone", phone=phone, next=nxt, error=exc.detail)
        dev = settings.environment == "development" and not otp.configured()
        return render(request, "login.html", step="code", phone=phone, next=nxt, error=exc.detail,
                      terms=_needs_terms(phone), channel_names=otp.NAMES,
                      sent={"channel": "dev" if dev else "", "channels": otp.configured(),
                            "telegram_bot": settings.telegram_bot_username or None},
                      dev_code=settings.dev_sms_code if dev else "")
    resp = RedirectResponse("/profile?restored=1" if result.restored else nxt, status_code=303)
    resp.set_cookie(COOKIE, result.token, httponly=True, samesite="lax", max_age=60 * 60 * 24 * 30,
                    secure=settings.environment != "development")
    return resp


@router.post("/login/resend", response_class=HTMLResponse)
def login_resend(request: Request, phone: str = Form(""), next: str = Form("/profile"), channel: str = Form("")):
    """«Не пришёл код? Отправить в …»: a new code through the chosen channel; a typed code is ignored."""
    return login_submit(request, phone=phone, code="", next=next, accept="", channel=channel, pow="")


@router.post("/login/appeal", response_class=HTMLResponse)
def login_appeal(request: Request, token: str = Form(""), text: str = Form("")):
    try:
        trust.file_appeal(trust.AppealIn(token=token, text=text))
    except ValidationError:
        return render(request, "login.html", step="blocked", phone="", next="/profile", reason="", appeal_token=token,
                      error="Опишите ситуацию подробнее: от 10 символов", appeal_text=text)
    except HTTPException as exc:
        return render(request, "login.html", step="blocked", phone="", next="/profile", reason="", appeal_token="",
                      error=exc.detail)
    return render(request, "login.html", step="appealed", phone="", next="/profile", error="")


@router.get("/lang/{code}")
def switch_lang(request: Request, code: str, next: str = "/"):
    response = RedirectResponse(safe_path(next) if next != "/" else "/", status_code=303)
    if code in i18n.LANGS:
        response.set_cookie(i18n.COOKIE, code, max_age=365 * 24 * 3600, samesite="lax", httponly=True)
    return response


@router.post("/logout")
def logout(request: Request):
    user = user_of(request)
    if user:
        repo.audit(user.id, "auth.logout", "account", user.id)
    repo.delete_session(request.cookies.get(COOKIE, ""))
    resp = RedirectResponse("/", status_code=303)
    resp.delete_cookie(COOKIE)
    return resp
