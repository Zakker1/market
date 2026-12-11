"""Chat between a listing's author and the people who write about it (design 6.3, Roadmap D).

One dialog per listing and person. Either side can block the other: then nobody in the pair can write.
Messages that ask for prepayment or payment outside the platform get a warning for the reader.
"""
from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..core import notify, repo
from ..core.models import Account, ChatMessage, Conversation, ListingStatus
from ..core.ratelimit import RateLimiter
from .auth import current_account

router = APIRouter(prefix="/chats", tags=["chat"])

OPEN = (ListingStatus.active, ListingStatus.reserved)  # a new dialog starts only on these
MAX_LEN = 2000
message_limiter = RateLimiter(limit=30, window_seconds=60)  # per account: stops flooding and spam bots
RISKY = re.compile(r"предоплат|аванс|переведи|переведите|скинь(те)? на карт|номер карт|kaspi\s*gold|каспи голд"
                   r"|оплат\w* (на|по) ссылк|доставк\w* через|алдын ала төле", re.IGNORECASE)


class StartIn(BaseModel):
    listing_id: str
    text: str = Field(default="", max_length=MAX_LEN)


class MessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_LEN)


class Thread(BaseModel):
    conversation: Conversation
    messages: list[ChatMessage]


def flag(msg: ChatMessage) -> ChatMessage:
    """Readers see a warning on the other side's risky messages."""
    if not msg.mine and RISKY.search(msg.body):
        msg.warning = True
    return msg


def start(listing_id: str, account: Account, text: str = "") -> Conversation:
    listing = repo.listing_by_id(listing_id)
    if not listing or listing.status not in OPEN:
        raise HTTPException(404, "Объявление недоступно для переписки")
    if listing.owner_id == account.id:
        raise HTTPException(409, "Это ваше объявление")
    owner = repo.account_by_id(listing.owner_id) if listing.owner_id else None
    if owner is None or owner.blocked:
        raise HTTPException(404, "Объявление недоступно для переписки")
    conv = repo.open_conversation(listing_id, listing.owner_id, account.id)
    if text.strip():
        send(conv.id, account, text)
        conv = repo.conversation_for(conv.id, account.id)
    return conv


def send(conversation_id: int, account: Account, text: str) -> ChatMessage:
    conv = dialog(conversation_id, account)
    body = text.strip()
    if not body:
        raise HTTPException(422, "Пустое сообщение")
    if conv.blocked_by_me:
        raise HTTPException(403, "Вы заблокировали собеседника. Разблокируйте, чтобы написать.")
    if conv.blocked_me or repo.is_blocked_between(account.id, conv.other_id):
        raise HTTPException(403, "Собеседник ограничил переписку")
    other = repo.account_by_id(conv.other_id)
    if other is None or other.blocked:
        raise HTTPException(403, "Аккаунт собеседника заблокирован")
    message_limiter.hit(account.id)
    msg = repo.add_message(conv.id, account.id, body[:MAX_LEN])
    notify.chat_message(conv.other_id, conv.id, account.name, msg.body, conv.listing_title)
    return msg


def has_dialog(listing_id: str, account_id: str) -> bool:
    return any(c.listing_id == listing_id and c.peer_id == account_id and c.last_message_at
               for c in repo.conversations_of(account_id))


def dialog(conversation_id: int, account: Account) -> Conversation:
    conv = repo.conversation_for(conversation_id, account.id)
    if conv is None:
        raise HTTPException(404, "Диалог не найден")
    return conv


def thread(conversation_id: int, account: Account, after: int = 0) -> Thread:
    conv = dialog(conversation_id, account)
    messages = [flag(m) for m in repo.messages_of(conv.id, account.id, after)]
    notify.mark_read_by_key(account.id, f"chat:{conv.id}")
    return Thread(conversation=conv, messages=messages)


def block(conversation_id: int, account: Account, on: bool) -> Conversation:
    conv = dialog(conversation_id, account)
    repo.set_user_block(account.id, conv.other_id, on)
    return repo.conversation_for(conv.id, account.id)


@router.get("", response_model=list[Conversation])
def list_chats(account: Account = Depends(current_account)):
    return repo.conversations_of(account.id)


@router.get("/unread")
def unread(account: Account = Depends(current_account)):
    return {"unread": repo.unread_total(account.id)}


@router.post("", response_model=Conversation, status_code=201)
def start_chat(body: StartIn, account: Account = Depends(current_account)):
    return start(body.listing_id, account, body.text)


@router.get("/{conversation_id}", response_model=Thread)
def get_thread(conversation_id: int, after: int = 0, account: Account = Depends(current_account)):
    return thread(conversation_id, account, after)


@router.post("/{conversation_id}/messages", response_model=ChatMessage, status_code=201)
def post_message(conversation_id: int, body: MessageIn, account: Account = Depends(current_account)):
    return send(conversation_id, account, body.text)


@router.post("/{conversation_id}/block", response_model=Conversation)
def block_other(conversation_id: int, account: Account = Depends(current_account)):
    return block(conversation_id, account, True)


@router.post("/{conversation_id}/unblock", response_model=Conversation)
def unblock_other(conversation_id: int, account: Account = Depends(current_account)):
    return block(conversation_id, account, False)
