"""Delivery of sign-in codes without our own domain (ADR-0005).

Channels, tried in the order of `settings.otp_channels`; one that is not set up or fails is skipped:
- telegram: our bot sends the code to a chat linked to the number. A person links the number once by opening
  the bot and sharing their own contact (Telegram confirms the number). The bot reads updates by long polling,
  so no public address or webhook is needed. Telegram Gateway, if its token is set, reaches any Telegram user
  by phone number without the bot (paid per message).
- whatsapp: WhatsApp Cloud API, an approved authentication template with the code. Sending needs no webhook.
- sms: the SMS provider from settings (Mobizon).
In development with nothing set up the code is written to the log and shown on the sign-in page.
"""
from __future__ import annotations

import logging

import httpx
from sqlalchemy import select

from . import channels
from .config import settings
from .db import SessionLocal, TelegramLinkRow, utcnow

log = logging.getLogger("sauda.otp")
NAMES = {"telegram": "Telegram", "whatsapp": "WhatsApp", "sms": "SMS"}


class NotSent(Exception):
    pass


# ---------- Telegram ----------

def telegram_chat(phone: str) -> int | None:
    with SessionLocal() as s:
        return s.scalar(select(TelegramLinkRow.chat_id).where(TelegramLinkRow.phone == phone))


def link_telegram(phone: str, chat_id: int) -> None:
    with SessionLocal.begin() as s:
        row = s.get(TelegramLinkRow, phone)
        if row:
            row.chat_id, row.linked_at = chat_id, utcnow()
        else:
            s.add(TelegramLinkRow(phone=phone, chat_id=chat_id))


def bot_api(method: str, **params) -> dict:
    r = httpx.post(f"https://api.telegram.org/bot{settings.telegram_bot_token}/{method}", json=params, timeout=40)
    body = r.json()
    if not body.get("ok"):
        raise NotSent(f"Telegram {method}: {body.get('description')}")
    return body["result"]


def _telegram(phone: str, text: str, code: str) -> None:
    chat = telegram_chat(phone) if settings.telegram_bot_token else None
    if chat:
        bot_api("sendMessage", chat_id=chat, text=text, protect_content=True)
        return
    if settings.telegram_gateway_token:
        r = httpx.post("https://gatewayapi.telegram.org/sendVerificationMessage",
                       headers={"Authorization": f"Bearer {settings.telegram_gateway_token}"},
                       json={"phone_number": phone, "code": code, "ttl": 600}, timeout=15)
        body = r.json()
        if not body.get("ok"):
            raise NotSent(f"Telegram Gateway: {body.get('error')}")
        return
    raise NotSent("номер не привязан к Telegram")


# ---------- WhatsApp ----------

def _whatsapp(phone: str, text: str, code: str) -> None:
    if not (settings.whatsapp_token and settings.whatsapp_phone_number_id):
        raise NotSent("WhatsApp не настроен")
    url = (f"https://graph.facebook.com/{settings.whatsapp_api_version}/"
           f"{settings.whatsapp_phone_number_id}/messages")
    payload = {
        "messaging_product": "whatsapp", "to": phone.lstrip("+"), "type": "template",
        "template": {"name": settings.whatsapp_template, "language": {"code": settings.whatsapp_lang}, "components": [
            {"type": "body", "parameters": [{"type": "text", "text": code}]},
            {"type": "button", "sub_type": "url", "index": "0", "parameters": [{"type": "text", "text": code}]},
        ]},
    }
    r = httpx.post(url, headers={"Authorization": f"Bearer {settings.whatsapp_token}"}, json=payload, timeout=15)
    if r.status_code >= 400:
        raise NotSent(f"WhatsApp {r.status_code}: {r.text[:200]}")


# ---------- SMS ----------

def _sms(phone: str, text: str, code: str) -> None:
    if settings.sms_provider == "console":
        raise NotSent("SMS не настроены")
    channels.retry(lambda: channels.sms.send(phone, text))


SENDERS = {"telegram": _telegram, "whatsapp": _whatsapp, "sms": _sms}


def configured() -> list[str]:
    """Channels that can deliver at all, in order of preference."""
    ready = {
        "telegram": bool(settings.telegram_bot_token or settings.telegram_gateway_token),
        "whatsapp": bool(settings.whatsapp_token and settings.whatsapp_phone_number_id),
        "sms": settings.sms_provider != "console",
    }
    return [c for c in (x.strip() for x in settings.otp_channels.split(",")) if ready.get(c)]


def deliver(phone: str, code: str, prefer: str | None = None) -> str:
    """Send the code; returns the channel that took it. `prefer` puts one channel first (the person's choice)."""
    order = configured()
    if prefer in order:
        order = [prefer] + [c for c in order if c != prefer]
    text = f"Код входа в {settings.app_name}: {code}. Никому его не сообщайте."
    errors = []
    for ch in order:
        try:
            SENDERS[ch](phone, text, code)
            return ch
        except Exception as exc:  # noqa: BLE001 - try the next channel, keep the reason for the log
            errors.append(f"{ch}: {exc}")
    if errors:
        log.warning("code for %s not delivered: %s", phone[:5] + "***", "; ".join(errors))
    raise NotSent("; ".join(errors) or "нет настроенных каналов")
