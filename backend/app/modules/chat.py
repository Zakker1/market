"""Chat between a listing's author and the people who write about it (design 6.3, Roadmap D).

One dialog per listing and person. Either side can block the other: then nobody in the pair can write.
Messages that ask for prepayment or payment outside the platform get a warning for the reader.
"""
from __future__ import annotations

import re
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..core import notify, realty, repo
from ..core.models import Account, ChatMessage, Conversation, ListingStatus
from ..core.ratelimit import RateLimiter
from .auth import current_account

router = APIRouter(prefix="/chats", tags=["chat"])

OPEN = (ListingStatus.active, ListingStatus.reserved)  # a new dialog starts only on these
MAX_LEN = 2000
message_limiter = RateLimiter(limit=30, window_seconds=60, name="chat")  # per account: stops flooding and spam bots
RISKY = re.compile(r"предоплат|аванс|переведи|переведите|скинь(те)? на карт|номер карт|kaspi\s*gold|каспи голд"
                   r"|оплат\w* (на|по) ссылк|доставк\w* через|алдын ала төле", re.IGNORECASE)
# Links (fake «delivery» and payment pages are the usual scam) and invitations to leave the platform's chat.
LINK = re.compile(r"https?://|www\.|\b[a-z0-9-]{2,}\.(?:kz|ru|com|net|org|me|link|site|online|xyz|top|shop|app|io|cc)\b",
                  re.IGNORECASE)
OFFSITE = re.compile(r"(?:wa|t)\.me/|(?:пиши|напиши|пишите|напишите|перейд\w*|давай(?:те)?|жаз\w*)\s+(?:мне\s+)?(?:в|на|ға|ге)?\s*"
                     r"(?:whats\s?app|ватсап\w*|вацап\w*|вотсап\w*|telegram|телеграм\w*|тг|viber|вайбер\w*|инст\w*)"
                     r"|(?:\+7|8)[\s(-]*7\d{2}[\s)-]*\d{3}[\s-]*\d{2}[\s-]*\d{2}", re.IGNORECASE)
WARNINGS = (
    (RISKY, "Похоже на просьбу о предоплате. Будьте осторожны."),
    (LINK, "В сообщении ссылка. Не вводите данные карты и коды на чужих сайтах: Sauda не присылает ссылки на оплату или доставку."),
    (OFFSITE, "Вас зовут продолжить в другом мессенджере. Здесь переписка сохраняется и на нарушителя можно пожаловаться, а там нет."),
)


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
    if not msg.mine:
        for pattern, text in WARNINGS:
            if pattern.search(msg.body):
                msg.warning, msg.warning_text = True, text
                break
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


OFFER_MIN_SHARE = Decimal("0.3")  # an offer below 30% of the price is refused: it reads as a joke and annoys sellers
OFFER = re.compile(r"^Предлагаю цену: ")  # the chat page draws such messages as an offer card


def money(value: Decimal) -> str:
    return f"{int(value):,}".replace(",", "\u00a0") + "\u00a0₸"


def offer(listing_id: str, account: Account, price: Decimal, note: str = "") -> Conversation:
    """«Предложить цену»: a chat message with the buyer's price; the seller answers in the same dialog.

    Only for sale listings with a price. The seller decides; nothing changes in the listing by itself.
    """
    listing = repo.listing_by_id(listing_id)
    if not listing or listing.status not in OPEN:
        raise HTTPException(404, "Объявление недоступно для переписки")
    if listing.direction.value != "sale" or not listing.price or listing.price <= 0:
        raise HTTPException(409, "Предложить цену можно только в объявлении о продаже с ценой")
    if price <= 0 or price >= listing.price:
        raise HTTPException(422, "Предложите цену ниже указанной в объявлении")
    if price < (listing.price * OFFER_MIN_SHARE).quantize(Decimal(1)):
        raise HTTPException(422, f"Слишком низкая цена: не меньше {money(listing.price * OFFER_MIN_SHARE)}")
    text = f"Предлагаю цену: {money(price)} (в объявлении {money(listing.price)})."
    if note.strip():
        text += "\n" + note.strip()[:500]
    return start(listing_id, account, text)


BOOKING = re.compile(r"^Хочу снять посуточно: ")  # the chat page draws such messages as a booking card


def booking(listing_id: str, account: Account, check_in, check_out, guests: int = 1, note: str = "") -> Conversation:
    """Daily rental: a chat message with the dates, nights and total. The owner answers and marks the nights taken;
    nothing is booked or paid by itself (core/realty.py)."""
    listing = repo.listing_by_id(listing_id)
    if not listing or listing.status not in OPEN:
        raise HTTPException(404, "Объявление недоступно для переписки")
    if not realty.is_daily(listing) or listing.price <= 0:
        raise HTTPException(409, "Даты можно выбрать только в объявлении о посуточной аренде")
    try:
        stay = realty.check_stay(check_in, check_out)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    beds = realty_beds(listing)
    if guests < 1 or (beds and guests > beds):
        raise HTTPException(422, f"Гостей может быть от 1 до {beds}" if beds else "Укажите число гостей")
    if set(stay) & set(realty.busy_days(listing_id, stay[0], len(stay))):
        raise HTTPException(409, "Часть этих ночей уже занята, выберите другие даты")
    text = realty.booking_text(listing, check_in, check_out, guests)
    if note.strip():
        text += "\n" + note.strip()[:500]
    return start(listing_id, account, text)


def realty_beds(listing) -> int:
    from .search import number
    v = number(str(listing.attributes.get("Спальных мест", "")))
    return int(v) if v and v > 0 else 0


def send(conversation_id: int, account: Account, text: str) -> ChatMessage:
    conv = dialog(conversation_id, account)
    body = text.strip()
    if not body:
        raise HTTPException(422, "Пустое сообщение")
    if conv.closed:
        raise HTTPException(403, "Чат закрыт" + (". Откройте его, чтобы написать." if conv.closed_by_me else
                                                 " собеседником."))
    if conv.blocked_by_me:
        raise HTTPException(403, "Вы заблокировали собеседника. Разблокируйте, чтобы написать.")
    if conv.blocked_me or repo.is_blocked_between(account.id, conv.other_id):
        raise HTTPException(403, "Собеседник ограничил переписку")
    other = repo.account_by_id(conv.other_id)
    if other is None or other.blocked:
        raise HTTPException(403, "Аккаунт собеседника заблокирован")
    message_limiter.hit(account.id)
    msg = repo.add_message(conv.id, account.id, body[:MAX_LEN])
    if not repo.is_muted(conv.id, conv.other_id):  # CHAT-002: the reader muted this dialog
        notify.chat_message(conv.other_id, conv.id, account.name, msg.body, conv.listing_title)
    return msg


def edit(conversation_id: int, message_id: int, account: Account, text: str | None) -> ChatMessage:
    """Change (text) or delete (None) my message; allowed for 15 minutes after sending."""
    dialog(conversation_id, account)
    if text is not None:
        text = text.strip()[:MAX_LEN]
        if not text:
            raise HTTPException(422, "Пустое сообщение")
    msg = repo.change_message(conversation_id, message_id, account.id, text)
    if msg is None:
        raise HTTPException(409, "Изменить или удалить сообщение можно только своё и в течение 15 минут")
    return msg


MUTE_HOURS = {1, 8, 24}


def mute(conversation_id: int, account: Account, hours: int) -> Conversation:
    """hours: 1, 8 or 24; 0 mutes for good; -1 turns notifications back on."""
    dialog(conversation_id, account)
    if hours not in MUTE_HOURS | {0, -1}:
        raise HTTPException(422, "Можно отключить на 1, 8 или 24 часа либо бессрочно")
    until = None if hours == -1 else (datetime(9999, 1, 1, tzinfo=UTC) if hours == 0
                                       else datetime.now(UTC) + timedelta(hours=hours))
    repo.set_conversation_state(conversation_id, account.id, muted_until=until)
    return repo.conversation_for(conversation_id, account.id)


def close(conversation_id: int, account: Account, on: bool) -> Conversation:
    """CHAT-003: either side closes the dialog; history stays with both, only the closer can reopen it."""
    conv = dialog(conversation_id, account)
    if not on and conv.closed and not conv.closed_by_me:
        raise HTTPException(403, "Чат закрыл собеседник")
    repo.set_conversation_state(conversation_id, account.id, closed=on)
    return repo.conversation_for(conversation_id, account.id)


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


class OfferIn(BaseModel):
    listing_id: str
    price: Decimal = Field(gt=0, le=Decimal("1e12"))
    text: str = Field(default="", max_length=500)


class BookingIn(BaseModel):
    listing_id: str
    check_in: date
    check_out: date
    guests: int = Field(default=1, ge=1, le=50)
    text: str = Field(default="", max_length=500)


@router.post("/booking", response_model=Conversation, status_code=201)
def make_booking(body: BookingIn, account: Account = Depends(current_account)):
    """«Хочу снять»: dates of a daily rental go to the owner in the chat."""
    return booking(body.listing_id, account, body.check_in, body.check_out, body.guests, body.text)


@router.post("/offer", response_model=Conversation, status_code=201)
def make_offer(body: OfferIn, account: Account = Depends(current_account)):
    return offer(body.listing_id, account, body.price, body.text)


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


class EditIn(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_LEN)


class MuteIn(BaseModel):
    hours: int = Field(description="1, 8 or 24; 0 = for good; -1 = turn notifications back on")


@router.patch("/{conversation_id}/messages/{message_id}", response_model=ChatMessage)
def edit_message(conversation_id: int, message_id: int, body: EditIn, account: Account = Depends(current_account)):
    return edit(conversation_id, message_id, account, body.text)


@router.delete("/{conversation_id}/messages/{message_id}", response_model=ChatMessage)
def delete_message(conversation_id: int, message_id: int, account: Account = Depends(current_account)):
    return edit(conversation_id, message_id, account, None)


@router.post("/{conversation_id}/mute", response_model=Conversation)
def mute_chat(conversation_id: int, body: MuteIn, account: Account = Depends(current_account)):
    return mute(conversation_id, account, body.hours)


@router.post("/{conversation_id}/close", response_model=Conversation)
def close_chat(conversation_id: int, account: Account = Depends(current_account)):
    return close(conversation_id, account, True)


@router.post("/{conversation_id}/reopen", response_model=Conversation)
def reopen_chat(conversation_id: int, account: Account = Depends(current_account)):
    return close(conversation_id, account, False)
