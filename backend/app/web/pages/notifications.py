"""Notifications and browser push."""
from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from ...core import notify, otp
from ...core.config import settings
from ..ui import need_user, render, user_of

router = APIRouter(include_in_schema=False)


@router.get("/notifications", response_class=HTMLResponse)
def notifications_page(request: Request):
    user = need_user(request, "/notifications")
    if isinstance(user, RedirectResponse):
        return user
    items = notify.list_for(user.id)
    unread_ids = {n.id for n in items if n.read_at is None}
    notify.mark_read(user.id)  # opening the page reads them; the list still highlights what was new
    prefs, email = notify.get_settings(user.id)
    from ...core import webpush

    return render(request, "notifications.html", items=items, fresh=unread_ids, prefs=prefs, email=email,
                  kinds={k: v[0] for k, v in notify.KINDS.items()}, channels=notify.CHANNELS, bell=0,
                  tg_linked=bool(otp.telegram_chat(user.phone)), tg_bot=settings.telegram_bot_username,
                  vapid_key=webpush.public_key() or "")


@router.post("/push/subscribe", status_code=204)
async def push_subscribe(request: Request):
    """The browser's Web Push subscription (JSON from PushManager.subscribe)."""
    from ...core import webpush

    user = user_of(request)
    if not user:
        raise HTTPException(401)
    try:
        sub = await request.json()
        endpoint, keys = str(sub["endpoint"]), sub["keys"]
        p256dh, auth_key = str(keys["p256dh"]), str(keys["auth"])
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(422, "Неверная подписка") from exc
    if not webpush.allowed_endpoint(endpoint) or len(p256dh) > 120 or len(auth_key) > 40:
        raise HTTPException(422, "Неверная подписка")
    webpush.subscribe(user.id, endpoint, p256dh, auth_key)
    return Response(status_code=204)


@router.post("/push/unsubscribe", status_code=204)
async def push_unsubscribe(request: Request):
    from ...core import webpush

    user = user_of(request)
    if not user:
        raise HTTPException(401)
    try:
        endpoint = str((await request.json())["endpoint"])
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(422) from exc
    webpush.unsubscribe(endpoint, user.id)
    return Response(status_code=204)


@router.post("/notifications/settings")
async def notifications_settings(request: Request):
    user = user_of(request)
    if not user:
        return RedirectResponse("/login?next=/notifications", status_code=303)
    form = await request.form()
    prefs = {k: {c: form.get(f"{k}.{c}") == "on" for c in notify.CHANNELS} for k in notify.KINDS}
    email = str(form.get("email", "")).strip()[:120]
    if email and ("@" not in email or " " in email):
        return RedirectResponse(f"/notifications?err={quote('Проверьте email')}#settings", status_code=303)
    notify.save_settings(user.id, prefs, email)
    return RedirectResponse("/notifications?done=1#settings", status_code=303)
