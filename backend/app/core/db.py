"""Database engine, session factory and ORM tables (SQLAlchemy 2)."""
from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    BigInteger,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    TypeDecorator,
    UniqueConstraint,
    create_engine,
    false,
    func,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker

from .config import settings

_connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
_pool = {} if settings.database_url.startswith("sqlite") else {"pool_size": settings.db_pool_size,
                                                                 "max_overflow": settings.db_max_overflow}
engine = create_engine(settings.database_url, connect_args=_connect_args, pool_pre_ping=True, **_pool)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class UtcDateTime(TypeDecorator):
    """Timezone-aware UTC datetime that also round-trips through SQLite (which drops tzinfo)."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        return value

    def process_result_value(self, value, dialect):
        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        return value


class AccountRow(Base):
    __tablename__ = "accounts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    phone: Mapped[str] = mapped_column(String(16), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(60), default="")
    city: Mapped[str] = mapped_column(String(60), default="Алматы")
    seller_type: Mapped[str] = mapped_column(String(16), default="private")
    role: Mapped[str] = mapped_column(String(16), default="user", server_default="user")
    blocked: Mapped[bool] = mapped_column(default=False, server_default=false())
    blocked_reason: Mapped[str] = mapped_column(String(300), default="", server_default="")
    email: Mapped[str] = mapped_column(String(120), default="", server_default="")
    notify_prefs: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # None = defaults (core/notify.py)
    access_until: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)  # paid access end
    # seller package (ТЗ 12): a higher daily publication limit until this time; no effect on search or moderation
    package_daily: Mapped[int | None] = mapped_column(Integer, nullable=True)
    package_until: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)
    hide_since: Mapped[bool] = mapped_column(default=False, server_default=false())  # privacy (PROF-001)
    hide_sales: Mapped[bool] = mapped_column(default=False, server_default=false())
    email_verified: Mapped[bool] = mapped_column(default=False, server_default=false())  # AUTH-004
    # ТЗ 16: a deactivated account hides its listings and pauses its searches until the owner signs in again;
    # deletion is scheduled 30 days ahead and can be cancelled by signing in before then
    deactivated: Mapped[bool] = mapped_column(default=False, server_default=false())
    # PROF-004: when and by whom the account was restricted; an appeal is reviewed by someone else
    blocked_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)
    blocked_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    # ID-003: a staff member checked the business documents
    business_verified: Mapped[bool] = mapped_column(default=False, server_default=false())
    identity_verified_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)  # ID-001
    delete_after: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True, index=True)
    # Staff second factor (ADR-0017): TOTP secret encrypted with the app key, on after the first right code,
    # the last used time step (a code works once) and hashes of one-time backup codes
    totp_secret: Mapped[str] = mapped_column(String(200), default="", server_default="")
    totp_on: Mapped[bool] = mapped_column(default=False, server_default=false())
    totp_step: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    totp_backup: Mapped[list | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utcnow)


class SessionRow(Base):
    __tablename__ = "sessions"
    # Only a hash of the token is stored, so a database leak does not expose live sessions.
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utcnow)
    device: Mapped[str] = mapped_column(String(120), default="", server_default="")  # AUTH-005: "Chrome, Windows"
    last_seen: Mapped[datetime] = mapped_column(UtcDateTime(), default=utcnow, server_default=func.now())
    staff_ok: Mapped[bool] = mapped_column(default=False, server_default=false())  # second factor passed


class ConsentRow(Base):
    """Which version of a legal document a person accepted and when (ТЗ 16: history of consents)."""
    __tablename__ = "consents"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    doc: Mapped[str] = mapped_column(String(20))
    version: Mapped[str] = mapped_column(String(20))
    at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utcnow)


class AccountAppealRow(Base):
    """PROF-004: an appeal against an account restriction, filed within 14 days."""
    __tablename__ = "account_appeals"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    text: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(10), default="open", index=True)
    decision: Mapped[str | None] = mapped_column(String(10), nullable=True)
    note: Mapped[str] = mapped_column(Text, default="")
    resolver_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)


class BusinessRequestRow(Base):
    """ID-003: a seller asks for the «Бизнес подтверждён» mark; a staff member checks the documents."""
    __tablename__ = "business_requests"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    company: Mapped[str] = mapped_column(String(200))
    bin: Mapped[str] = mapped_column(String(12))
    text: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(10), default="open", index=True)
    decision: Mapped[str | None] = mapped_column(String(10), nullable=True)
    note: Mapped[str] = mapped_column(Text, default="")
    resolver_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)


class TelegramLinkRow(Base):
    """A phone number confirmed in Telegram (the person shared their own contact with the bot)."""
    __tablename__ = "telegram_links"
    phone: Mapped[str] = mapped_column(String(16), primary_key=True)
    chat_id: Mapped[int] = mapped_column(BigInteger, index=True)
    linked_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utcnow)


class ConfirmCodeRow(Base):
    """One-time codes for changing the phone or email (AUTH-003/004). Key: purpose and account."""
    __tablename__ = "confirm_codes"
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    target: Mapped[str] = mapped_column(String(120))  # the new phone or address the code was sent to
    code_hash: Mapped[str] = mapped_column(String(64))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime())


class SmsCodeRow(Base):
    __tablename__ = "sms_codes"
    phone: Mapped[str] = mapped_column(String(16), primary_key=True)
    code_hash: Mapped[str] = mapped_column(String(64))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime())


class CategoryRow(Base):
    __tablename__ = "categories"
    slug: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    name_kk: Mapped[str] = mapped_column(String(80))
    icon: Mapped[str] = mapped_column(String(30))
    parent: Mapped[str | None] = mapped_column(ForeignKey("categories.slug"), nullable=True)
    attributes: Mapped[list] = mapped_column(JSON, default=list)
    options: Mapped[dict] = mapped_column(JSON, default=dict, server_default=text("'{}'"))
    position: Mapped[int] = mapped_column(Integer, default=0)
    # ADM-002: an admin edited the characteristics, so start-up no longer resets them to the ones in code
    attrs_custom: Mapped[bool] = mapped_column(default=False, server_default=false())


class ListingRow(Base):
    __tablename__ = "listings"
    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    direction: Mapped[str] = mapped_column(String(10), index=True)
    title: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[str] = mapped_column(ForeignKey("categories.slug"), index=True)
    price: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    currency: Mapped[str] = mapped_column(String(3), default="KZT")
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    condition: Mapped[str] = mapped_column(String(8), default="used")
    city: Mapped[str] = mapped_column(String(60), index=True)
    district: Mapped[str | None] = mapped_column(String(40), nullable=True)  # core/geo.py; never the address
    seller_name: Mapped[str] = mapped_column(String(80))
    owner_id: Mapped[str | None] = mapped_column(ForeignKey("accounts.id"), nullable=True, index=True)
    seller_type: Mapped[str] = mapped_column(String(16), default="private")
    delivery: Mapped[bool] = mapped_column(default=False, server_default=false())
    status: Mapped[str] = mapped_column(String(12), default="active", index=True)
    attributes: Mapped[dict] = mapped_column(JSON, default=dict)
    hue: Mapped[int] = mapped_column(Integer, default=210)
    exchange_for: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utcnow, index=True)
    updated_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)
    # Reserve lasts 72 h and may be extended once; buy/exchange requests expire after 72 h (concept 3.3, 4).
    reserved_until: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True, index=True)
    reserve_extended: Mapped[bool] = mapped_column(default=False, server_default=false())
    expires_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True, index=True)
    archived_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)
    copied_from: Mapped[str | None] = mapped_column(String(16), nullable=True)
    # ADV-007: when the seller last confirmed the listing is still relevant; reminders sent so far (0, 30, 45, 60)
    confirmed_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)
    stale_stage: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    video_key: Mapped[str | None] = mapped_column(String(200), nullable=True)  # core/media.save_video
    price_history: Mapped[list[PriceHistoryRow]] = relationship(
        back_populates="listing", order_by="PriceHistoryRow.id", cascade="all, delete-orphan", lazy="selectin")
    photos: Mapped[list[PhotoRow]] = relationship(
        order_by="PhotoRow.position", cascade="all, delete-orphan", lazy="selectin")
    items: Mapped[list[ListingItemRow]] = relationship(
        order_by="ListingItemRow.position", cascade="all, delete-orphan", lazy="selectin")


class PriceHistoryRow(Base):
    """Append-only: rows are never updated (design doc 6.5)."""

    __tablename__ = "price_history"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    listing_id: Mapped[str] = mapped_column(ForeignKey("listings.id", ondelete="CASCADE"), index=True)
    price: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    changed_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utcnow)
    listing: Mapped[ListingRow] = relationship(back_populates="price_history")


class ListingItemRow(Base):
    """ADV-008: a position of a multi-listing with its own status; the listing itself is closed separately."""

    __tablename__ = "listing_items"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    listing_id: Mapped[str] = mapped_column(ForeignKey("listings.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(120))
    price: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    status: Mapped[str] = mapped_column(String(10), default="available")
    position: Mapped[int] = mapped_column(Integer, default=0)


class PhotoRow(Base):
    """A stored listing photo. The files live in media storage under these keys."""

    __tablename__ = "listing_photos"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    listing_id: Mapped[str] = mapped_column(ForeignKey("listings.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(200))
    thumb_key: Mapped[str] = mapped_column(String(200))
    position: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utcnow)
    phash: Mapped[int | None] = mapped_column(BigInteger, nullable=True)  # core/photohash.py


class SearchLogRow(Base):
    """One text search, for search quality (concept: share of searches with no results, time to the first
    relevant match). No person is stored: only the normalized query, the count and when a result was opened."""

    __tablename__ = "search_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utcnow, index=True)
    q: Mapped[str] = mapped_column(String(80))
    source: Mapped[str] = mapped_column(String(10), default="catalog")
    results: Mapped[int] = mapped_column(Integer, default=0)
    clicked_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)


class ListingEventRow(Base):
    """Append-only change history of a listing: who changed what and when (concept 3.3, design 6.5).

    actor_id is None for system actions such as an expired reserve.
    """

    __tablename__ = "listing_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    listing_id: Mapped[str] = mapped_column(ForeignKey("listings.id", ondelete="CASCADE"), index=True)
    at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utcnow)
    actor_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    kind: Mapped[str] = mapped_column(String(24))
    data: Mapped[dict] = mapped_column(JSON, default=dict)


class ModerationCaseRow(Base):
    """Moderation decisions and their reasons are kept for the record (ТЗ MOD-001, design 6.5)."""

    __tablename__ = "moderation_cases"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    listing_id: Mapped[str] = mapped_column(ForeignKey("listings.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(10), default="open", index=True)
    reasons: Mapped[list] = mapped_column(JSON, default=list)
    text: Mapped[str] = mapped_column(Text, default="")
    reporter_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    decision: Mapped[str | None] = mapped_column(String(10), nullable=True)
    note: Mapped[str] = mapped_column(Text, default="")
    resolver_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)


class AuditRow(Base):
    """Append-only journal: staff actions, sign-ins and every step of a deal; who did what, when, from which address
    (design 6.5)."""

    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utcnow, index=True)
    actor_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(40), index=True)
    target_type: Mapped[str] = mapped_column(String(20))
    target_id: Mapped[str] = mapped_column(String(40), index=True)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    ip: Mapped[str] = mapped_column(String(64), default="", server_default="", index=True)  # who: address
    user_agent: Mapped[str] = mapped_column(String(200), default="", server_default="")


class ConversationRow(Base):
    """One dialog per listing and person who wrote about it (design 6.3)."""

    __tablename__ = "conversations"
    __table_args__ = (UniqueConstraint("listing_id", "peer_id", name="uq_conversation_listing_peer"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    listing_id: Mapped[str] = mapped_column(ForeignKey("listings.id", ondelete="CASCADE"), index=True)
    owner_id: Mapped[str] = mapped_column(String(36), index=True)  # the listing's author
    peer_id: Mapped[str] = mapped_column(String(36), index=True)   # who started the dialog
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utcnow)
    last_message_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True, index=True)
    # CHAT-002/003: each side may mute notifications until a time (year 9999 = for good); either side may close it
    owner_muted_until: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)
    peer_muted_until: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)
    closed_by: Mapped[str | None] = mapped_column(String(36), nullable=True)


class MessageRow(Base):
    __tablename__ = "messages"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    sender_id: Mapped[str] = mapped_column(String(36))
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utcnow)
    read_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)
    edited_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)  # CHAT-002, within 15 minutes
    deleted: Mapped[bool] = mapped_column(default=False, server_default=false())


class UserBlockRow(Base):
    """A person stops another from writing to them. Either side's block closes the dialog."""

    __tablename__ = "user_blocks"
    blocker_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    blocked_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utcnow)


class NotificationRow(Base):
    """In-app notification; the source for push, SMS and email copies (Roadmap D)."""

    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[str] = mapped_column(String(36), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(120))
    body: Mapped[str] = mapped_column(String(300), default="")
    link: Mapped[str] = mapped_column(String(200), default="")
    dedup_key: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utcnow, index=True)
    read_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)


class IdentityCheckRow(Base):
    """ID-001: an identity check; only the method, the result and the dates are kept (no IIN, no names)."""

    __tablename__ = "identity_checks"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    method: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(10), default="pending")
    started_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utcnow)
    decided_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)
    decided_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    note: Mapped[str] = mapped_column(String(300), default="")
    # HMAC of the IIN the provider confirmed: one IIN verifies one account; the IIN itself is never kept
    subject_hash: Mapped[str] = mapped_column(String(64), default="", server_default="", index=True)


class TranslationRow(Base):
    """Cached automatic translation of a listing (core/translate.py)."""

    __tablename__ = "translations"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    listing_id: Mapped[str] = mapped_column(ForeignKey("listings.id", ondelete="CASCADE"), index=True)
    lang: Mapped[str] = mapped_column(String(2))
    digest: Mapped[str] = mapped_column(String(32))
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utcnow)


class ShopRow(Base):
    """Shop page of a business seller and its paid subscription (modules/shops.py). Not used by the search."""

    __tablename__ = "shops"
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True)
    name: Mapped[str] = mapped_column(String(80), default="")
    about: Mapped[str] = mapped_column(Text, default="")
    hours: Mapped[str] = mapped_column(String(80), default="")
    until: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utcnow)


class ShopFollowRow(Base):
    __tablename__ = "shop_follows"
    account_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    shop_id: Mapped[str] = mapped_column(String(36), primary_key=True, index=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utcnow)


class WebPushRow(Base):
    """A browser subscribed to Web Push (core/webpush.py)."""

    __tablename__ = "web_push"
    endpoint: Mapped[str] = mapped_column(String(500), primary_key=True)
    p256dh: Mapped[str] = mapped_column(String(120))
    auth: Mapped[str] = mapped_column(String(40))
    account_id: Mapped[str] = mapped_column(String(36), index=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utcnow)


class PushDeviceRow(Base):
    """A phone or browser that receives push for an account (FCM registration token)."""

    __tablename__ = "push_devices"
    token: Mapped[str] = mapped_column(String(300), primary_key=True)
    account_id: Mapped[str] = mapped_column(String(36), index=True)
    platform: Mapped[str] = mapped_column(String(16), default="android")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utcnow)


class FavoriteRow(Base):
    """A listing saved by a person; `watch` turns on price-drop notifications (concept 6)."""

    __tablename__ = "favorites"
    account_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    listing_id: Mapped[str] = mapped_column(ForeignKey("listings.id", ondelete="CASCADE"), primary_key=True,
                                            index=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utcnow)
    price_at_add: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    watch: Mapped[bool] = mapped_column(default=False, server_default=false())
    target_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)


class RentalBusyRow(Base):
    """A night a daily rental is taken: the owner marks it, or a booking the owner agreed to in chat (core/realty.py)."""

    __tablename__ = "rental_busy"
    listing_id: Mapped[str] = mapped_column(ForeignKey("listings.id", ondelete="CASCADE"), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True, index=True)


class PaymentRow(Base):
    """A payment: to the platform for digital access, or for goods through a safe deal (plan "order", OrderRow)."""

    __tablename__ = "payments"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    account_id: Mapped[str] = mapped_column(String(36), index=True)
    plan: Mapped[str] = mapped_column(String(16))
    amount: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3), default="KZT")
    provider: Mapped[str] = mapped_column(String(20))
    provider_ref: Mapped[str] = mapped_column(String(80), default="")
    status: Mapped[str] = mapped_column(String(12), default="pending", index=True)  # pending|paid|failed|refunded
    idempotency_key: Mapped[str] = mapped_column(String(64), unique=True)
    target_id: Mapped[str | None] = mapped_column(String(16), nullable=True, index=True)  # listing for a closing fee
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utcnow)
    paid_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)
    period_start: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)
    period_end: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)


class TariffRow(Base):
    """ADM-002: a price set by an admin in the panel; it wins over the one in settings. History is in audit_log."""

    __tablename__ = "tariffs"
    plan: Mapped[str] = mapped_column(String(16), primary_key=True)
    price: Mapped[int] = mapped_column(Integer)
    updated_by: Mapped[str] = mapped_column(String(36))
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utcnow)


class PaymentEventRow(Base):
    """Append-only journal of everything that happened to a payment (PAY-001)."""

    __tablename__ = "payment_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    payment_id: Mapped[str] = mapped_column(String(36), index=True)
    at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utcnow)
    kind: Mapped[str] = mapped_column(String(20))
    data: Mapped[dict] = mapped_column(JSON, default=dict)


class DealRow(Base):
    """A purchase the buyer confirmed in the app (PROF-003): one deal = one right to a review."""

    __tablename__ = "deals"
    __table_args__ = (UniqueConstraint("listing_id", "buyer_id", name="uq_deal_listing_buyer"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    listing_id: Mapped[str] = mapped_column(ForeignKey("listings.id", ondelete="CASCADE"), index=True)
    seller_id: Mapped[str] = mapped_column(String(36), index=True)
    buyer_id: Mapped[str] = mapped_column(String(36), index=True)
    confirmed_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utcnow)
    # the buyer entered the receipt code of a safe-deal order: only such a deal gives the right to a review
    by_code: Mapped[bool] = mapped_column(default=False, server_default=false())
    order_id: Mapped[str | None] = mapped_column(String(12), nullable=True)


class OrderRow(Base):
    """A purchase paid through Sauda (safe deal): the money waits until the buyer confirms receipt with a code.

    method: button (buyer pressed «Купить»), qr (buyer scanned the seller's QR), sms (seller sent an invoice to a
    phone number). mode: meet (handed over in person) or remote (sent by delivery)."""

    __tablename__ = "orders"
    id: Mapped[str] = mapped_column(String(12), primary_key=True)
    listing_id: Mapped[str] = mapped_column(ForeignKey("listings.id", ondelete="CASCADE"), index=True)
    seller_id: Mapped[str] = mapped_column(String(36), index=True)
    buyer_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    buyer_phone: Mapped[str] = mapped_column(String(16), default="")  # an SMS invoice before the buyer opens it
    title: Mapped[str] = mapped_column(String(160), default="")
    amount: Mapped[int] = mapped_column(Integer)
    method: Mapped[str] = mapped_column(String(8))
    mode: Mapped[str] = mapped_column(String(8))
    # awaiting|paid|shipped|completed|cancelled|disputed
    status: Mapped[str] = mapped_column(String(12), default="awaiting", index=True)
    payment_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    code_hash: Mapped[str] = mapped_column(String(64), default="")
    code_tries: Mapped[int] = mapped_column(Integer, default=0)
    tracking: Mapped[str] = mapped_column(String(60), default="")
    # delivery by a company (modules/shipping.py): the office the buyer chose and the company's request
    point_code: Mapped[str] = mapped_column(String(20), default="")
    point_city: Mapped[str] = mapped_column(String(60), default="")
    point_address: Mapped[str] = mapped_column(String(200), default="")
    recipient_name: Mapped[str] = mapped_column(String(80), default="")  # erased once the company has the parcel
    delivery_cost: Mapped[int] = mapped_column(Integer, default=0)
    delivery_uid: Mapped[str] = mapped_column(String(60), default="", index=True)
    delivery_status: Mapped[str] = mapped_column(String(40), default="")
    note: Mapped[str] = mapped_column(String(300), default="")  # the buyer's problem description
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utcnow)
    paid_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)
    shipped_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)


class DisputeRow(Base):
    """«Проблема с заказом»: the money stays frozen until a moderator decides (modules/disputes.py).

    status: open (waiting for the seller) | answered (the seller replied) | resolved | withdrawn.
    decision: refund (all money back to the buyer) | release (money to the seller) | partial (part back)."""

    __tablename__ = "disputes"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), unique=True)
    buyer_id: Mapped[str] = mapped_column(String(36), index=True)
    seller_id: Mapped[str] = mapped_column(String(36), index=True)
    reason: Mapped[str] = mapped_column(String(20))
    text: Mapped[str] = mapped_column(String(1000), default="")
    prev_status: Mapped[str] = mapped_column(String(12))  # the order goes back to it if the buyer withdraws
    status: Mapped[str] = mapped_column(String(10), default="open", index=True)
    decision: Mapped[str] = mapped_column(String(10), default="")
    refund_amount: Mapped[int] = mapped_column(Integer, default=0)
    decision_note: Mapped[str] = mapped_column(String(1000), default="")
    decided_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utcnow, index=True)
    decided_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)


class DisputeMessageRow(Base):
    """A message in a dispute: the buyer, the seller and the moderator see all of them."""

    __tablename__ = "dispute_messages"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dispute_id: Mapped[int] = mapped_column(ForeignKey("disputes.id", ondelete="CASCADE"), index=True)
    author_id: Mapped[str] = mapped_column(String(36))
    role: Mapped[str] = mapped_column(String(10))  # buyer | seller | moderator
    text: Mapped[str] = mapped_column(String(1000))
    at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utcnow)


class ReviewRow(Base):
    __tablename__ = "reviews"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    deal_id: Mapped[int] = mapped_column(ForeignKey("deals.id", ondelete="CASCADE"), unique=True)
    seller_id: Mapped[str] = mapped_column(String(36), index=True)
    author_id: Mapped[str] = mapped_column(String(36), index=True)
    rating: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utcnow)
    updated_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)
    reply: Mapped[str] = mapped_column(Text, default="", server_default="")
    replied_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)
    hidden: Mapped[bool] = mapped_column(default=False, server_default=false())  # removed by a moderator


class ViewHistoryRow(Base):
    """USER-002: what a signed-in person looked at, kept 90 days; one row per listing, latest view."""
    __tablename__ = "view_history"
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True)
    listing_id: Mapped[str] = mapped_column(ForeignKey("listings.id", ondelete="CASCADE"), primary_key=True)
    viewed_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utcnow, index=True)


class DailyActiveRow(Base):
    """ADM-003: one row per person and day they used the service, for DAU/WAU/MAU."""
    __tablename__ = "daily_active"
    day: Mapped[str] = mapped_column(String(10), primary_key=True)
    account_id: Mapped[str] = mapped_column(String(36), primary_key=True)


class ListingViewRow(Base):
    """One row per listing, day and viewer: counts unique views without keeping who viewed (USER-003)."""

    __tablename__ = "listing_views"
    listing_id: Mapped[str] = mapped_column(ForeignKey("listings.id", ondelete="CASCADE"), primary_key=True)
    day: Mapped[str] = mapped_column(String(10), primary_key=True)
    viewer: Mapped[str] = mapped_column(String(16), primary_key=True)  # truncated salted hash


class FeedbackRow(Base):
    """A note from a pilot user: idea, bug, complaint (Roadmap G)."""

    __tablename__ = "feedback"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utcnow, index=True)
    kind: Mapped[str] = mapped_column(String(12))
    text: Mapped[str] = mapped_column(Text)
    page: Mapped[str] = mapped_column(String(200), default="")
    platform: Mapped[str] = mapped_column(String(10), default="web")
    account_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    client: Mapped[str] = mapped_column(String(40), index=True)  # account id or IP, for the daily limit


class SearchTaskRow(Base):
    """A saved bot request that keeps searching in the background (BOT-002, BOT-003)."""

    __tablename__ = "search_tasks"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    params: Mapped[dict] = mapped_column(JSON)
    active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utcnow)
    last_run_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)


class TaskResultRow(Base):
    """What a task has already found: a result is announced once and again only when it changes."""

    __tablename__ = "task_results"
    task_id: Mapped[int] = mapped_column(ForeignKey("search_tasks.id", ondelete="CASCADE"), primary_key=True)
    listing_id: Mapped[str] = mapped_column(ForeignKey("listings.id", ondelete="CASCADE"), primary_key=True)
    match_type: Mapped[str] = mapped_column(String(16))
    price: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    first_seen: Mapped[datetime] = mapped_column(UtcDateTime(), default=utcnow)
    last_seen: Mapped[datetime] = mapped_column(UtcDateTime(), default=utcnow, index=True)


class HiddenListingRow(Base):
    """A listing a person hid from all their searches (BOT-005); can be undone."""

    __tablename__ = "hidden_listings"
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True)
    listing_id: Mapped[str] = mapped_column(ForeignKey("listings.id", ondelete="CASCADE"), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utcnow)
