"""Devices, email and phone (AUTH-003/004/005)."""
from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import ValidationError

from ...core import repo
from ...core.config import settings
from ...core.models import Account
from ...modules import account as acct
from ..ui import COOKIE, need_user, render

router = APIRouter(include_in_schema=False)


def _security(request: Request, user: Account, **extra):
    dev = settings.dev_sms_code if settings.environment == "development" else ""
    return render(request, "security.html", user=user, dev_code=dev,
                  sessions=repo.sessions_of(user.id, request.cookies.get(COOKIE, "")),
                  ok=request.query_params.get("ok", ""), err=request.query_params.get("err", ""), **extra)


@router.get("/security", response_class=HTMLResponse)
def security_page(request: Request):
    user = need_user(request, "/security")
    if isinstance(user, RedirectResponse):
        return user
    email_new = repo.pending_target(f"email-new:{user.id}")
    phone_new = repo.pending_target(f"phone-sms:{user.id}")
    return _security(request, user, email_step="code" if email_new else "", email_new=email_new or "",
                     old_code_needed=bool(user.email_verified and repo.pending_target(f"email-old:{user.id}")),
                     phone_step="code" if phone_new else "", phone_new=phone_new or "")


def _back(anchor: str, ok: str = "", err: str = "") -> RedirectResponse:
    q = f"?ok={quote(ok)}" if ok else (f"?err={quote(err)}" if err else "")
    return RedirectResponse(f"/security{q}#{anchor}", status_code=303)


@router.post("/security/sessions/{session_id}/end")
def security_end_one(request: Request, session_id: str):
    user = need_user(request, "/security")
    if isinstance(user, RedirectResponse):
        return user
    repo.end_sessions(user.id, session_id=session_id)
    repo.audit(user.id, "session.end", "account", user.id)
    return _back("devices", ok="Сеанс завершён")


@router.post("/security/sessions/end-others")
def security_end_others(request: Request):
    user = need_user(request, "/security")
    if isinstance(user, RedirectResponse):
        return user
    n = repo.end_sessions(user.id, keep_token=request.cookies.get(COOKIE, ""))
    repo.audit(user.id, "session.end_others", "account", user.id, {"count": n})
    return _back("devices", ok="Другие сеансы завершены")


@router.post("/security/email")
def security_email(request: Request, step: str = Form(""), email: str = Form(""), code_new: str = Form(""),
                   code_old: str = Form("")):
    user = need_user(request, "/security")
    if isinstance(user, RedirectResponse):
        return user
    try:
        if step == "confirm":
            acct.email_confirm(acct.EmailConfirm(code_new=code_new, code_old=code_old), user)
            return _back("email", ok="Email подтверждён")
        acct.email_start(acct.EmailStart(email=email), request, user)
    except ValidationError:
        return _back("email", err="Проверьте email")
    except HTTPException as exc:
        return _back("email", err=exc.detail)
    return _back("email")


@router.post("/security/phone")
def security_phone(request: Request, step: str = Form(""), phone: str = Form(""), email_code: str = Form(""),
                   sms_code: str = Form("")):
    user = need_user(request, "/security")
    if isinstance(user, RedirectResponse):
        return user
    try:
        if step == "confirm":
            acct.phone_confirm(acct.PhoneConfirm(email_code=email_code, sms_code=sms_code), user)
            return _back("phone", ok="Номер изменён")
        acct.phone_start(acct.PhoneStart(phone=phone), request, user)
    except ValidationError:
        return _back("phone", err="Введите номер в формате +7 7XX XXX XX XX")
    except HTTPException as exc:
        return _back("phone", err=exc.detail)
    return _back("phone")
