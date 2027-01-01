"""Chats, offers and calls."""
from __future__ import annotations

import re
from decimal import Decimal
from urllib.parse import quote

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import ValidationError

from ...core import i18n, repo
from ...modules import chat as ch
from ...modules import orders as ords
from ..ui import local_time, need_user, parse_decimal, render, user_of

router = APIRouter(include_in_schema=False)


@router.post("/listing/{listing_id}/chat")
def listing_chat(request: Request, listing_id: str, text: str = Form("")):
    # a guest comes back after signing in to the same message, ready to send: no hunting for the button again
    user = need_user(request, f"/listing/{listing_id}?write={quote(text[:200]) or '1'}#write")
    if isinstance(user, RedirectResponse):
        return user
    try:
        conv = ch.start(listing_id, user, text[: ch.MAX_LEN])
    except HTTPException as exc:
        return RedirectResponse(f"/listing/{listing_id}?err={quote(str(exc.detail))}", status_code=303)
    return RedirectResponse(f"/chats/{conv.id}", status_code=303)


OFFER_SUM = re.compile(r"^Предлагаю цену: ([\d\s\u00a0]+)\u00a0?₸")


@router.post("/chats/{conversation_id}/offer/{message_id}/accept")
def accept_offer(request: Request, conversation_id: int, message_id: int):
    """«Принять»: the seller agrees to the buyer's price from an offer message; the buyer gets an order to pay."""
    user = need_user(request, f"/chats/{conversation_id}")
    if isinstance(user, RedirectResponse):
        return user
    t = ch.thread(conversation_id, user)
    conv = t.conversation
    msg = next((m for m in t.messages if m.id == message_id and not m.mine and not m.deleted), None)
    found = OFFER_SUM.match(msg.body) if msg else None
    if conv.owner_id != user.id or not found:
        return RedirectResponse(f"/chats/{conversation_id}?err={quote('Предложение не найдено')}", status_code=303)
    amount = int("".join(ch_ for ch_ in found.group(1) if ch_.isdigit()) or 0)
    try:
        order = ords.accept_offer(user, conv.listing_id, conv.peer_id, amount)
    except HTTPException as exc:
        return RedirectResponse(f"/chats/{conversation_id}?err={quote(str(exc.detail))}", status_code=303)
    ch.send(conversation_id, user, f"Согласен на {ch.money(Decimal(order.amount))}. Заказ ждёт оплаты в разделе "
                                   "«Покупки и продажи».")
    return RedirectResponse(f"/chats/{conversation_id}", status_code=303)


@router.post("/listing/{listing_id}/offer")
def listing_offer(request: Request, listing_id: str, price: str = Form(""), text: str = Form("")):
    user = need_user(request, f"/listing/{listing_id}")
    if isinstance(user, RedirectResponse):
        return user
    value = parse_decimal("".join(c for c in price if c.isdigit()))
    try:
        if value is None:
            raise HTTPException(422, "Укажите цену")
        conv = ch.offer(listing_id, user, value, text[:500])
    except HTTPException as exc:
        return RedirectResponse(f"/listing/{listing_id}?err={quote(str(exc.detail))}", status_code=303)
    return RedirectResponse(f"/chats/{conv.id}", status_code=303)


@router.get("/chats", response_class=HTMLResponse)
def chats_page(request: Request):
    user = need_user(request, "/chats")
    if isinstance(user, RedirectResponse):
        return user
    return render(request, "chats.html", conversations=repo.conversations_of(user.id), current=None)


@router.get("/chats/{conversation_id}", response_class=HTMLResponse)
def chat_page(request: Request, conversation_id: int):
    user = need_user(request, f"/chats/{conversation_id}")
    if isinstance(user, RedirectResponse):
        return user
    t = ch.thread(conversation_id, user)
    listing = repo.listing_by_id(t.conversation.listing_id)
    return render(request, "chats.html", conversations=repo.conversations_of(user.id), current=t.conversation,
                  messages=t.messages, can_invoice=listing is not None and ords.can_buy(listing), risky_note=any(m.warning for m in t.messages))


@router.post("/chats/{conversation_id}/call")
async def call_signal_send(request: Request, conversation_id: int):
    from ...modules import calls

    user = user_of(request)
    if not user:
        raise HTTPException(401)
    try:
        body = calls.SignalIn.model_validate(await request.json())
    except (ValueError, ValidationError) as exc:
        raise HTTPException(422, "Неверный сигнал") from exc
    return JSONResponse({"id": calls.send(conversation_id, user, body)})


@router.get("/chats/{conversation_id}/call")
def call_signal_poll(request: Request, conversation_id: int, after: int = 0):
    from ...modules import calls

    user = user_of(request)
    if not user:
        raise HTTPException(401)
    return JSONResponse({"signals": calls.receive(conversation_id, user, after), "ice": calls.ice_servers()})


@router.get("/chats/{conversation_id}/poll")
def chat_poll(request: Request, conversation_id: int, after: int = 0):
    user = user_of(request)
    if not user:
        raise HTTPException(401)
    t = ch.thread(conversation_id, user, after)
    i18n.set_lang(i18n.pick(request.cookies.get(i18n.COOKIE), request.headers.get("accept-language")))
    return JSONResponse({"messages": [
        {"id": m.id, "body": m.body, "mine": m.mine, "warning": m.warning,
         "warning_text": i18n.gettext(m.warning_text) if m.warning_text else None,
         "time": local_time(m.created_at, "%H:%M")} for m in t.messages]})


@router.post("/chats/{conversation_id}")
def chat_send(request: Request, conversation_id: int, text: str = Form(""), action: str = Form("send"),
              hours: int = Form(-1)):
    user = need_user(request, f"/chats/{conversation_id}")
    if isinstance(user, RedirectResponse):
        return user
    try:
        if action in ("block", "unblock"):
            ch.block(conversation_id, user, action == "block")
        elif action in ("close", "reopen"):
            ch.close(conversation_id, user, action == "close")
        elif action == "mute":
            ch.mute(conversation_id, user, hours)
        else:
            ch.send(conversation_id, user, text[: ch.MAX_LEN])
    except HTTPException as exc:
        if exc.status_code == 404:
            raise
        return RedirectResponse(f"/chats/{conversation_id}?err={quote(str(exc.detail))}", status_code=303)
    if request.headers.get("x-requested-with") == "fetch":
        return JSONResponse({"ok": True})
    return RedirectResponse(f"/chats/{conversation_id}", status_code=303)


@router.post("/chats/{conversation_id}/messages/{message_id}")
def chat_message_change(request: Request, conversation_id: int, message_id: int, text: str = Form(""),
                        action: str = Form("edit")):
    user = need_user(request, f"/chats/{conversation_id}")
    if isinstance(user, RedirectResponse):
        return user
    try:
        ch.edit(conversation_id, message_id, user, None if action == "delete" else text)
    except HTTPException as exc:
        if exc.status_code == 404:
            raise
        return RedirectResponse(f"/chats/{conversation_id}?err={quote(str(exc.detail))}", status_code=303)
    return RedirectResponse(f"/chats/{conversation_id}#m{message_id}", status_code=303)
