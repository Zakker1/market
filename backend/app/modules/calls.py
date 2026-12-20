"""Calls inside a chat, without showing anyone's phone number (concept: contact only through the platform).

Voice goes browser to browser (WebRTC); the server only passes the connection messages (offer, answer,
network candidates, hang-up) between the two people of the dialog. Nothing is recorded.
- A blocked or closed dialog cannot call, as the ТЗ requires for messages and calls.
- To hide the IP addresses from each other, set a TURN relay (SAUDA_WEBRTC_TURN_URL and credentials):
  then all traffic goes through it (`relay_only`). Without it the browsers connect directly through STUN.
Signals live in process memory for two minutes: fine for one server process; several need Redis.
"""
from __future__ import annotations

import time
from collections import defaultdict
from threading import Lock

from fastapi import HTTPException
from pydantic import BaseModel, Field

from ..core import notify
from ..core.config import settings
from ..core.models import Account
from ..core.ratelimit import RateLimiter
from . import chat

TTL = 120
_lock = Lock()
_signals: dict[int, list[dict]] = defaultdict(list)
_seq = 0
signal_limiter = RateLimiter(limit=240, window_seconds=60, name="call-signal")  # ICE candidates come in bursts


class SignalIn(BaseModel):
    kind: str = Field(pattern="^(offer|answer|candidate|hangup|busy)$")
    data: dict | str | None = None


def ice_servers() -> dict:
    servers = [{"urls": u.strip()} for u in settings.webrtc_stun.split(",") if u.strip()]
    if settings.webrtc_turn_url:
        servers.append({"urls": settings.webrtc_turn_url, "username": settings.webrtc_turn_user,
                        "credential": settings.webrtc_turn_password})
    return {"iceServers": servers, "relay_only": bool(settings.webrtc_turn_url)}


def _check(conversation_id: int, account: Account):
    conv = chat.dialog(conversation_id, account)  # 404 for someone else's dialog
    if conv.blocked_by_me or conv.blocked_me or conv.closed:
        raise HTTPException(409, "Звонки в этом диалоге недоступны")
    return conv


def send(conversation_id: int, account: Account, body: SignalIn) -> int:
    global _seq
    conv = _check(conversation_id, account)
    signal_limiter.hit(f"call:{account.id}")
    text = body.data if isinstance(body.data, str) else None
    if (text and len(text) > 20000) or (isinstance(body.data, dict) and len(str(body.data)) > 20000):
        raise HTTPException(413, "Слишком большое сообщение")
    now = time.monotonic()
    with _lock:
        _seq += 1
        q = [x for x in _signals[conversation_id] if now - x["t"] < TTL]
        q.append({"id": _seq, "t": now, "from": account.id, "kind": body.kind, "data": body.data})
        _signals[conversation_id] = q[-200:]
        sid = _seq
    if body.kind == "offer":
        notify.notify(conv.other_id, "chat", "Входящий звонок", f"{account.name or 'Собеседник'} звонит вам в чате",
                      f"/chats/{conversation_id}", dedup_key=f"call:{conversation_id}")
    return sid


def receive(conversation_id: int, account: Account, after: int = 0) -> list[dict]:
    _check(conversation_id, account)
    now = time.monotonic()
    with _lock:
        return [{"id": x["id"], "kind": x["kind"], "data": x["data"]} for x in _signals.get(conversation_id, [])
                if x["id"] > after and x["from"] != account.id and now - x["t"] < TTL]


def reset() -> None:
    with _lock:
        _signals.clear()
