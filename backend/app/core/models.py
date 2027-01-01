"""Domain models shared by the API modules and the web pages.

They are the API schemas; the database tables live in db.py and repo.py converts between them.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import Enum

from pydantic import BaseModel, Field, computed_field


class Direction(str, Enum):
    sale = "sale"          # Продажа
    buy = "buy"            # Покупка (запрос покупателя)
    exchange = "exchange"  # Обмен


class ListingStatus(str, Enum):
    draft = "draft"
    active = "active"
    reserved = "reserved"
    sold = "sold"
    archived = "archived"
    pending = "pending"    # waiting for a moderator
    rejected = "rejected"  # refused by moderation; the owner may edit or appeal


class Condition(str, Enum):
    new = "new"
    used = "used"


class SellerType(str, Enum):
    private = "private"
    business = "business"


class MatchType(str, Enum):
    full = "full"              # Полное
    partial = "partial"        # Частичное
    aggregate = "aggregate"    # Совокупное
    undetermined = "undetermined"  # Неопределённое


class Category(BaseModel):
    slug: str
    name: str
    name_kk: str
    icon: str
    parent: str | None = None
    attributes: list[str] = Field(default_factory=list)
    options: dict[str, list[str]] = Field(default_factory=dict)  # attribute -> allowed values (selects, filters)


class PricePoint(BaseModel):
    price: Decimal
    changed_at: datetime


class ItemStatus(str, Enum):
    available = "available"  # «В наличии»
    reserved = "reserved"    # «Зарезервировано»
    sold = "sold"            # «Продано»


class ListingItem(BaseModel):
    id: int | None = None
    title: str = Field(min_length=1, max_length=120)
    price: Decimal | None = Field(default=None, ge=0)
    status: ItemStatus = ItemStatus.available


class Photo(BaseModel):
    id: int
    url: str
    thumb_url: str


class Listing(BaseModel):
    id: str
    direction: Direction
    title: str
    description: str
    category: str
    price: Decimal
    currency: str = "KZT"
    quantity: int = 1
    condition: Condition = Condition.used
    city: str
    district: str | None = None  # «Ближе ко мне»: only the district, never the exact address
    seller_name: str
    owner_id: str | None = None
    seller_type: SellerType = SellerType.private
    delivery: bool = False  # the seller can send it to another city (a filter, as on the big marketplaces)
    status: ListingStatus = ListingStatus.active
    attributes: dict[str, str] = Field(default_factory=dict)
    hue: int = 210  # colour of the placeholder picture when there are no photos
    photos: list[Photo] = Field(default_factory=list)
    video_url: str | None = None  # one short clip (MP4 or WebM), shown after the photos
    items: list[ListingItem] = Field(default_factory=list)  # ADV-008: positions of a multi-listing
    created_at: datetime
    price_history: list[PricePoint] = Field(default_factory=list)
    exchange_for: str | None = None
    updated_at: datetime | None = None
    reserved_until: datetime | None = None
    reserve_extended: bool = False
    expires_at: datetime | None = None  # buy and exchange requests: active for 72 hours
    archived_at: datetime | None = None
    copied_from: str | None = None
    confirmed_at: datetime | None = None  # ADV-007: the seller confirmed it is still relevant
    stale_stage: int = 0  # 30 and 45: reminded; 60: «Неактивный продавец», shown lower, not used by the bot

    @property
    def stale(self) -> bool:
        return self.stale_stage >= 60


class ListingEvent(BaseModel):
    at: datetime
    actor_id: str | None
    kind: str
    data: dict = Field(default_factory=dict)


class Account(BaseModel):
    id: str
    phone: str
    name: str = ""
    city: str = "Алматы"
    seller_type: SellerType = SellerType.private
    role: str = "user"  # user | support | moderator | admin (see core/rbac.py)
    role_pending: str = ""  # staff role waiting for the second factor in this session; until then role is "user"
    blocked: bool = False
    blocked_reason: str = ""
    email: str = ""
    hide_since: bool = False
    hide_sales: bool = False
    email_verified: bool = False
    deactivated: bool = False
    blocked_at: datetime | None = None
    business_verified: bool = False
    delete_after: datetime | None = None
    created_at: datetime


class SearchTaskParams(BaseModel):
    text: str
    category: str | None = None
    keywords: list[str] = Field(default_factory=list)
    quantity: int = 1
    budget_max: Decimal | None = None
    city: str | None = None
    condition: Condition | None = None
    model: str | None = None
    language: str = "ru"  # ru | kk | mixed, as the parser saw it
    unclear: list[str] = Field(default_factory=list)  # fields the person should check or fill in
    # «Сохранить поиск» from the catalog: the catalog's own filters, applied exactly as there (modules/bot.py)
    filters: dict[str, str | list[str]] = Field(default_factory=dict, max_length=20)


class Match(BaseModel):
    type: MatchType
    listings: list[Listing]
    total_quantity: int
    total_price: Decimal
    reason: str
    confidence: float
    take: list[int] = Field(default_factory=list, description="BOT-004: units taken from each listing, in the same order")

    @computed_field  # type: ignore[prop-decorator]
    @property
    def unit_price(self) -> Decimal:
        """Average price of one unit in this match (only listing prices are used)."""
        return (self.total_price / self.total_quantity).quantize(Decimal(1)) if self.total_quantity else Decimal(0)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def sellers(self) -> int:
        """How many different sellers the match is spread over (BOT-004)."""
        return len({x.owner_id or x.seller_name for x in self.listings})


class ModerationCase(BaseModel):
    """A moderation case: an automatic check that needs a person, a user report or an appeal."""

    id: int
    listing_id: str
    kind: str  # auto | report | appeal
    status: str  # open | resolved
    reasons: list[str] = Field(default_factory=list)
    text: str = ""
    reporter_id: str | None = None
    decision: str | None = None  # approve | reject | dismiss
    note: str = ""
    resolver_id: str | None = None
    created_at: datetime
    resolved_at: datetime | None = None


class AuditEntry(BaseModel):
    id: int
    at: datetime
    actor_id: str | None
    action: str
    target_type: str
    target_id: str
    data: dict = Field(default_factory=dict)
    ip: str = ""
    user_agent: str = ""


class ChatMessage(BaseModel):
    id: int
    conversation_id: int
    sender_id: str
    body: str
    created_at: datetime
    read_at: datetime | None = None
    mine: bool = False
    warning: bool = False  # the text looks like a prepayment, a payment link or a move to another messenger
    warning_text: str | None = None  # which of them, for the reader
    edited: bool = False
    deleted: bool = False
    editable: bool = False  # mine, not deleted and younger than 15 minutes


class Conversation(BaseModel):
    id: int
    listing_id: str
    listing_title: str = ""
    listing_price: Decimal | None = None
    listing_status: str = ""
    owner_id: str
    peer_id: str
    other_id: str = ""
    other_name: str = ""
    created_at: datetime
    last_message_at: datetime | None = None
    last_message: str = ""
    unread: int = 0
    blocked_by_me: bool = False
    blocked_me: bool = False
    muted_until: datetime | None = None  # my notifications for this dialog are off until then
    closed: bool = False
    closed_by_me: bool = False


class Notification(BaseModel):
    id: int
    kind: str
    title: str
    body: str = ""
    link: str = ""
    created_at: datetime
    read_at: datetime | None = None


class Favorite(BaseModel):
    listing: Listing
    created_at: datetime
    price_at_add: Decimal
    watch: bool = False
    target_price: Decimal | None = None
