"""Telegram bot for sign-in codes. Reads updates by long polling (getUpdates), so it works without a domain.

A person opens the bot (t.me/<bot>?start=login), presses «Поделиться номером» and Telegram sends us their own,
confirmed contact. The number is linked to the chat; from then on sign-in codes for it arrive in this chat.
A contact of someone else is refused: only `contact.user_id == from.id` counts.
"""
from __future__ import annotations

import asyncio
import logging

import httpx

from . import otp
from .config import settings

log = logging.getLogger("sauda.telegram")

SHARE = "📱 Поделиться номером"
HELLO = ("Здравствуйте! Это бот {app} для кодов входа.\n\nНажмите кнопку «Поделиться номером» ниже: "
         "Telegram передаст ваш номер, и коды входа будут приходить сюда.")
LINKED = ("Готово, номер {phone} привязан. Вернитесь на сайт или в приложение и нажмите «Получить код»: "
          "он придёт в этот чат.\n\nНикому не сообщайте коды, даже сотрудникам {app}.")
NOT_OWN = "Можно привязать только свой номер. Нажмите кнопку «Поделиться номером» ниже."
NOT_KZ = "Вход работает с номерами, которые начинаются на +7."


def _keyboard() -> dict:
    return {"keyboard": [[{"text": SHARE, "request_contact": True}]], "resize_keyboard": True, "one_time_keyboard": True}


def handle(update: dict) -> tuple[int, str, dict | None] | None:
    """What to answer to one update: (chat id, text, reply markup). Pure, so it is easy to test."""
    msg = update.get("message") or {}
    chat = (msg.get("chat") or {}).get("id")
    if not chat or (msg.get("chat") or {}).get("type") != "private":
        return None
    contact = msg.get("contact")
    if contact:
        if contact.get("user_id") != (msg.get("from") or {}).get("id"):
            return chat, NOT_OWN, _keyboard()
        from ..modules.auth import PHONE_RE, normalize_phone

        phone = normalize_phone(contact.get("phone_number", ""))
        if not PHONE_RE.match(phone):
            return chat, NOT_KZ, {"remove_keyboard": True}
        otp.link_telegram(phone, chat)
        return chat, LINKED.format(phone=phone, app=settings.app_name), {"remove_keyboard": True}
    return chat, HELLO.format(app=settings.app_name), _keyboard()


async def loop() -> None:
    """Long polling: one getUpdates request waits up to 30 s for new messages."""
    url = f"https://api.telegram.org/bot{settings.telegram_bot_token}"
    offset = 0
    async with httpx.AsyncClient(timeout=40) as client:
        while True:
            try:
                r = await client.post(f"{url}/getUpdates", json={"offset": offset, "timeout": 30,
                                                                  "allowed_updates": ["message"]})
                body = r.json()
                if not body.get("ok"):
                    log.warning("getUpdates: %s", body.get("description"))
                    await asyncio.sleep(10)
                    continue
                for upd in body["result"]:
                    offset = upd["update_id"] + 1
                    answer = await asyncio.to_thread(handle, upd)
                    if answer:
                        chat, text, markup = answer
                        params = {"chat_id": chat, "text": text}
                        if markup:
                            params["reply_markup"] = markup
                        await client.post(f"{url}/sendMessage", json=params)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("telegram loop")
                await asyncio.sleep(5)
