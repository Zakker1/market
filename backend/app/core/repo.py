"""Data access layer. Modules talk to the database only through these functions.

Each function opens its own short session and returns Pydantic models, so API and
web code never hold ORM objects.
"""
from __future__ import annotations

import hashlib
import re
import secrets
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from sqlalchemy import and_, delete, func, inspect, or_, select

from . import media, seed
from .config import settings
from .db import (
    AccountRow,
    AuditRow,
    CategoryRow,
    ConfirmCodeRow,
    ConversationRow,
    DailyActiveRow,
    FavoriteRow,
    ListingEventRow,
    ListingItemRow,
    ListingRow,
    MessageRow,
    ModerationCaseRow,
    PhotoRow,
    PriceHistoryRow,
    SessionLocal,
    SessionRow,
    SmsCodeRow,
    TariffRow,
    UserBlockRow,
    ViewHistoryRow,
    engine,
    utcnow,
)
from .models import (
    Account,
    AuditEntry,
    Category,
    ChatMessage,
    Conversation,
    Direction,
    Favorite,
    Listing,
    ListingEvent,
    ListingItem,
    ListingStatus,
    ModerationCase,
    Photo,
    PricePoint,
    SellerType,
)

CITIES = seed.CITIES
SMS_CODE_TTL = timedelta(minutes=5)
SMS_MAX_ATTEMPTS = 5


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


# ---------- setup ----------

BACKEND_DIR = Path(__file__).resolve().parents[2]


def migrate() -> None:
    """Run Alembic migrations up to head. The address comes from settings, as in migrations/env.py."""
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    cfg.attributes["skip_logging_config"] = True  # keep the server's logging as it is
    tables = set(inspect(engine).get_table_names())
    if "listings" in tables and "alembic_version" not in tables:
        # A database made by the old create_all start-up: record it as the last schema create_all knew.
        command.stamp(cfg, "dd6527367012")
    command.upgrade(cfg, "heads")  # "heads": two branches merged with their own migrations still start


def init_db(with_demo: bool = True) -> None:
    """Bring the schema to the latest Alembic revision and load reference/demo data once."""
    migrate()
    forget_deadlines()
    with SessionLocal.begin() as s:
        empty = s.scalar(select(CategoryRow.slug).limit(1)) is None
        sync_categories(s)
        if empty and with_demo:
            sellers: dict[str, str] = {}  # demo seller name -> account id, so buyers can write to and buy from them
            for x in seed.DEMO_LISTINGS:
                if x.seller_name not in sellers:
                    acc = AccountRow(id=str(uuid.uuid4()), phone=seed.demo_phone(len(sellers) + 1),
                                     name=x.seller_name, city=x.city, seller_type=x.seller_type.value,
                                     created_at=utcnow())
                    s.add(acc)
                    sellers[x.seller_name] = acc.id
                row = _to_row(x)
                row.owner_id = sellers[x.seller_name]
                s.add(row)


# ---------- catalog ----------

def sync_categories(s) -> None:
    """Bring the category tree to the one in code: new categories are added; for known ones the place in the tree,
    order and characteristics follow the code, while names stay as admins may have changed them. Categories that
    admins added themselves are left alone and go after the built-in ones."""
    rows = {r.slug: r for r in s.scalars(select(CategoryRow))}
    known = {c.slug for c in seed.CATEGORIES}
    for i, c in enumerate(seed.CATEGORIES):  # parents come first in the list, so the foreign key always resolves
        r = rows.get(c.slug)
        if r is None:
            s.add(CategoryRow(position=i, **c.model_dump()))
            s.flush()
        else:
            if (r.parent, r.position) != (c.parent, i):
                r.parent, r.position = c.parent, i
            if not r.attrs_custom and (r.attributes, r.options) != (c.attributes, c.options):
                r.attributes, r.options = c.attributes, c.options
            if seed.OLD_NAMES.get(c.slug) == r.name:  # still the old built-in name, not an admin's: update it
                r.name, r.name_kk = c.name, c.name_kk
    extra = sorted((r for slug, r in rows.items() if slug not in known), key=lambda r: r.position)
    for j, r in enumerate(extra):
        r.position = len(seed.CATEGORIES) + j
    _forget_categories()


# Categories change rarely and are read on every card: cached per process for a short time, dropped on edits.
CATEGORY_TTL = 30.0
_category_cache: tuple[float, list[Category], dict[str, Category]] | None = None


def _forget_categories() -> None:
    global _category_cache
    _category_cache = None


def _category_index() -> tuple[list[Category], dict[str, Category]]:
    global _category_cache
    now = time.monotonic()
    if _category_cache is None or now - _category_cache[0] > CATEGORY_TTL:
        with SessionLocal() as s:
            rows = s.scalars(select(CategoryRow).order_by(CategoryRow.position)).all()
            cats = [Category(slug=r.slug, name=r.name, name_kk=r.name_kk, icon=r.icon, parent=r.parent,
                             attributes=list(r.attributes or []), options=dict(r.options or {})) for r in rows]
        _category_cache = (now, cats, {c.slug: c for c in cats})
    return _category_cache[1], _category_cache[2]


def categories() -> list[Category]:
    return list(_category_index()[0])


def category_by_slug(slug: str | None) -> Category | None:
    return _category_index()[1].get(slug) if slug else None


def child_slugs(slug: str) -> set[str]:
    return {slug} | {c.slug for c in categories() if c.parent == slug}


def category_path(slug: str | None) -> list[Category]:
    """The category and its section, top first: for breadcrumbs and for inheriting characteristics."""
    c = category_by_slug(slug)
    path = []
    while c is not None and len(path) < 5:
        path.insert(0, c)
        c = category_by_slug(c.parent)
    return path


# ---------- listings ----------

def _to_model(r: ListingRow) -> Listing:
    return Listing(
        id=r.id, direction=r.direction, title=r.title, description=r.description, category=r.category,
        price=r.price, currency=r.currency, quantity=r.quantity, condition=r.condition, city=r.city,
        district=r.district, seller_name=r.seller_name, owner_id=r.owner_id, seller_type=r.seller_type, status=r.status,
        delivery=bool(r.delivery),
        attributes=dict(r.attributes or {}), hue=r.hue, created_at=r.created_at, exchange_for=r.exchange_for,
        price_history=[PricePoint(price=p.price, changed_at=p.changed_at) for p in r.price_history],
        updated_at=r.updated_at, reserved_until=r.reserved_until, reserve_extended=r.reserve_extended,
        expires_at=r.expires_at, archived_at=r.archived_at, copied_from=r.copied_from,
        confirmed_at=r.confirmed_at, stale_stage=r.stale_stage or 0,
        photos=[Photo(id=p.id, url=media.storage.url(p.key), thumb_url=media.storage.url(p.thumb_key))
                for p in r.photos],
        items=[ListingItem(id=i.id, title=i.title, price=i.price, status=i.status) for i in r.items],
        video_url=media.storage.url(r.video_key) if r.video_key else None,
    )


def _to_row(x: Listing) -> ListingRow:
    data = x.model_dump(exclude={"price_history", "photos", "items", "video_url"})
    data = {k: (v.value if hasattr(v, "value") else v) for k, v in data.items()}
    row = ListingRow(**data)
    row.items = [ListingItemRow(title=i.title, price=i.price, status=i.status.value, position=n)
                 for n, i in enumerate(x.items)]
    row.price_history = [PriceHistoryRow(price=p.price, changed_at=p.changed_at) for p in x.price_history]
    return row


def new_listing_id() -> str:
    # Random public id: does not reveal how many listings exist (design doc 6.2).
    return "L" + secrets.token_hex(5)


@dataclass(slots=True)
class Brief:
    """A listing as the search sees it: what filters, sorting and grouping need, and nothing that costs a second query
    (photos, price history, positions). The catalog picks a page out of briefs and loads only that page in full."""
    id: str
    direction: Direction
    title: str
    description: str
    category: str
    price: Decimal
    quantity: int
    condition: str
    city: str
    district: str | None
    owner_id: str | None
    seller_type: SellerType
    status: ListingStatus
    attributes: dict
    created_at: datetime
    copied_from: str | None
    stale_stage: int

    @property
    def stale(self) -> bool:
        return self.stale_stage >= 60


_BRIEF = [getattr(ListingRow, f) for f in Brief.__dataclass_fields__]


def _brief(r) -> Brief:
    b = Brief(*r)
    b.direction, b.seller_type, b.status = Direction(b.direction), SellerType(b.seller_type), ListingStatus(b.status)
    b.attributes, b.stale_stage = b.attributes or {}, b.stale_stage or 0
    return b


def hydrate(briefs: list[Brief]) -> list[Listing]:
    """The full listings for these briefs, in the same order."""
    ids, found = [b.id for b in briefs], {}
    with SessionLocal() as s:
        for i in range(0, len(ids), 500):
            for r in s.scalars(select(ListingRow).where(ListingRow.id.in_(ids[i:i + 500]))):
                found[r.id] = _to_model(r)
    return [found[i] for i in ids if i in found]


def find_listings(**filters) -> list[Listing]:
    return hydrate(find_briefs(**filters))


def find_briefs(*, direction=None, categories_in: set[str] | None = None, city=None, price_min=None,
                  price_max=None, condition=None, words: list[str] | None = None,
                  statuses=(ListingStatus.active, ListingStatus.reserved), seller_type=None, delivery=None,
                  district=None, since=None, with_photo=False) -> list[Brief]:
    expire_due()
    blocked = select(AccountRow.id).where(or_(AccountRow.blocked.is_(True), AccountRow.deactivated.is_(True)))
    q = select(*_BRIEF).where(ListingRow.status.in_([s.value for s in statuses]),
                              or_(ListingRow.owner_id.is_(None), ListingRow.owner_id.not_in(blocked)))
    if direction:
        q = q.where(ListingRow.direction == direction.value)
    if categories_in:
        q = q.where(ListingRow.category.in_(categories_in))
    if city:
        q = q.where(ListingRow.city == city)
    if price_min is not None:
        q = q.where(ListingRow.price >= price_min)
    if price_max is not None:
        q = q.where(ListingRow.price <= price_max)
    if condition:
        q = q.where(ListingRow.condition == condition.value)
    if seller_type:
        q = q.where(ListingRow.seller_type == seller_type.value)
    if delivery is not None:
        q = q.where(ListingRow.delivery.is_(bool(delivery)))
    if district:
        q = q.where(ListingRow.district == district)
    if since is not None:
        q = q.where(ListingRow.created_at >= since)
    if with_photo:
        q = q.where(ListingRow.id.in_(select(PhotoRow.listing_id)))
    for w in words or []:
        like = f"%{w}%"
        q = q.where(or_(ListingRow.title.ilike(like), ListingRow.description.ilike(like)))
    with SessionLocal() as s:
        return [_brief(r) for r in s.execute(q)]


def _public():
    blocked = select(AccountRow.id).where(or_(AccountRow.blocked.is_(True), AccountRow.deactivated.is_(True)))
    return (ListingRow.status == ListingStatus.active.value,
            or_(ListingRow.owner_id.is_(None), ListingRow.owner_id.not_in(blocked)))


def count_public() -> int:
    with SessionLocal() as s:
        return s.scalar(select(func.count()).select_from(ListingRow).where(*_public())) or 0


def public_dates(offset: int, limit: int) -> list[tuple[str, datetime]]:
    """Listings on sale with the day they last changed, for the sitemap."""
    q = (select(ListingRow.id, func.coalesce(ListingRow.updated_at, ListingRow.created_at)).where(*_public())
         .order_by(ListingRow.created_at, ListingRow.id).offset(offset).limit(limit))
    with SessionLocal() as s:
        return [(i, d) for i, d in s.execute(q)]


def briefs_of(owner_ids: list[str]) -> dict[str, list[tuple]]:
    """Owner -> (id, category, title, created_at, copied_from) of all their listings, in any status."""
    out: dict[str, list[tuple]] = {}
    with SessionLocal() as s:
        for i in range(0, len(owner_ids), 500):
            for owner, *rest in s.execute(select(ListingRow.owner_id, ListingRow.id, ListingRow.category, ListingRow.title,
                                                 ListingRow.created_at, ListingRow.copied_from)
                                          .where(ListingRow.owner_id.in_(owner_ids[i:i + 500]))):
                out.setdefault(owner, []).append(tuple(rest))
    return out


def all_listing_ids() -> list[str]:
    with SessionLocal() as s:
        return list(s.scalars(select(ListingRow.id)))


def listing_by_id(listing_id: str) -> Listing | None:
    expire_due()
    with SessionLocal() as s:
        r = s.get(ListingRow, listing_id)
        return _to_model(r) if r else None


def add_listing(x: Listing, actor_id: str | None = None, event: str = "created") -> Listing:
    forget_deadlines()
    with SessionLocal.begin() as s:
        row = _to_row(x)
        s.add(row)
        s.flush()
        s.add(ListingEventRow(listing_id=x.id, actor_id=actor_id, kind=event,
                              data={"from": x.copied_from} if x.copied_from else {}))
        if not x.items:
            return x
        return x.model_copy(update={"items": [ListingItem(id=i.id, title=i.title, price=i.price, status=i.status)
                                              for i in row.items]})


def set_price(listing_id: str, price: Decimal, actor_id: str | None = None) -> Listing:
    with SessionLocal.begin() as s:
        r = s.get(ListingRow, listing_id)
        old = r.price
        r.price = price
        r.updated_at = utcnow()
        r.price_history.append(PriceHistoryRow(price=price, changed_at=r.updated_at))
        s.add(ListingEventRow(listing_id=listing_id, actor_id=actor_id, kind="price",
                              data={"from": str(old), "to": str(price)}))
        s.flush()
        return _to_model(r)


def update_listing(listing_id: str, actor_id: str | None, kind: str, changes: dict, data: dict | None = None) -> Listing:
    """Apply column changes and write one history event in the same transaction."""
    forget_deadlines()
    with SessionLocal.begin() as s:
        r = s.get(ListingRow, listing_id)
        for key, value in changes.items():
            setattr(r, key, value.value if hasattr(value, "value") else value)
        r.updated_at = utcnow()
        s.add(ListingEventRow(listing_id=listing_id, actor_id=actor_id, kind=kind, data=data or {}))
        s.flush()
        return _to_model(r)


def events_of(listing_id: str) -> list[ListingEvent]:
    with SessionLocal() as s:
        rows = s.scalars(select(ListingEventRow).where(ListingEventRow.listing_id == listing_id)
                         .order_by(ListingEventRow.id))
        return [ListingEvent(at=e.at, actor_id=e.actor_id, kind=e.kind, data=dict(e.data or {})) for e in rows]


_SWEEP_EVERY = timedelta(seconds=60)
_next_due: datetime | None = None  # the earliest reserve end or request expiry seen by the last sweep
_swept_at: datetime | None = None


def _aware(d: datetime) -> datetime:
    return d if d.tzinfo else d.replace(tzinfo=UTC)


def forget_deadlines() -> None:
    """A listing's deadline or status changed here: the next read sweeps again."""
    global _swept_at
    _swept_at = None


def expire_due() -> int:
    """Apply time-based rules. Called before reads, so the result never depends on a background job.

    - A reserve past its end returns to active (concept 3.3), recorded at the moment it ended.
    - Buy and exchange requests move to the archive 72 hours after publication (concept 4).
    """
    global _next_due, _swept_at
    now = utcnow()
    # One page reads listings several times; the sweep runs again only when a deadline may have passed. Another
    # process may add a deadline we have not seen, so the check is repeated at least once a minute anyway
    # (deadlines are 72 hours ahead, far longer than that).
    if _swept_at and now - _swept_at < _SWEEP_EVERY and (_next_due is None or now < _next_due):
        return 0
    changed = 0
    events: list[tuple[str | None, str, str, str]] = []  # owner, listing id, title, kind
    with SessionLocal.begin() as s:
        # skip_locked: two requests at the same moment must not expire (and announce) the same listing twice.
        for r in s.scalars(select(ListingRow).where(ListingRow.status == ListingStatus.reserved.value,
                                                    ListingRow.reserved_until <= now).with_for_update(skip_locked=True)):
            ended = r.reserved_until
            r.status, r.reserved_until, r.reserve_extended, r.updated_at = ListingStatus.active.value, None, False, now
            s.add(ListingEventRow(listing_id=r.id, at=ended, kind="reserve_expired",
                                  data={"from": "reserved", "to": "active"}))
            events.append((r.owner_id, r.id, r.title, "reserve_expired"))
            changed += 1
        for r in s.scalars(select(ListingRow).where(
                ListingRow.status == ListingStatus.active.value, ListingRow.expires_at <= now,
                ListingRow.direction.in_([Direction.buy.value, Direction.exchange.value])).with_for_update(skip_locked=True)):
            r.status, r.archived_at, r.updated_at = ListingStatus.archived.value, r.expires_at, now
            s.add(ListingEventRow(listing_id=r.id, at=r.expires_at, kind="expired",
                                  data={"from": "active", "to": "archived"}))
            events.append((r.owner_id, r.id, r.title, "expired"))
            changed += 1
        reserve_due = s.scalar(select(func.min(ListingRow.reserved_until))
                               .where(ListingRow.status == ListingStatus.reserved.value))
        request_due = s.scalar(select(func.min(ListingRow.expires_at)).where(
            ListingRow.status == ListingStatus.active.value,
            ListingRow.direction.in_([Direction.buy.value, Direction.exchange.value])))
    dues = [_aware(d) for d in (reserve_due, request_due) if d is not None]
    _next_due, _swept_at = (min(dues) if dues else None), now
    if events:
        from . import notify  # imported here: notify uses this module

        for owner, lid, title, kind in events:
            if owner:
                notify.listing_expired(owner, lid, title, kind)
    return changed


def add_photo(listing_id: str, key: str, thumb_key: str, actor_id: str | None = None, phash: int | None = None) -> Listing:
    with SessionLocal.begin() as s:
        r = s.get(ListingRow, listing_id)
        r.photos.append(PhotoRow(key=key, thumb_key=thumb_key, position=len(r.photos), phash=phash))
        s.add(ListingEventRow(listing_id=listing_id, actor_id=actor_id, kind="photo_added", data={"key": key}))
        s.flush()
        return _to_model(r)


def set_video(listing_id: str, key: str | None, actor_id: str | None = None) -> str | None:
    """Put a new video key (None removes it); returns the old key, so the caller can delete the file."""
    with SessionLocal.begin() as s:
        r = s.get(ListingRow, listing_id)
        old, r.video_key = r.video_key, key
        s.add(ListingEventRow(listing_id=listing_id, actor_id=actor_id,
                              kind="video_added" if key else "video_removed", data={}))
        return old


def set_items(listing_id: str, items: list, actor_id: str | None) -> Listing:
    """Replace the positions; ids that are kept keep their status unless a new one is given."""
    with SessionLocal.begin() as s:
        r = s.get(ListingRow, listing_id)
        old = {i.id: i for i in r.items}
        keep = []
        for n, it in enumerate(items):
            row = old.pop(it.id, None) if it.id else None
            if row is None:
                row = ListingItemRow(listing_id=listing_id)
            row.title, row.price, row.status, row.position = it.title, it.price, it.status.value, n
            keep.append(row)
        r.items = keep
        r.updated_at = utcnow()
        s.add(ListingEventRow(listing_id=listing_id, actor_id=actor_id, kind="items", data={"count": len(keep)}))
        s.flush()
        return _to_model(r)


def set_item_status(listing_id: str, item_id: int, status: str, actor_id: str | None) -> Listing | None:
    with SessionLocal.begin() as s:
        r = s.get(ListingRow, listing_id)
        row = next((i for i in r.items if i.id == item_id), None)
        if row is None:
            return None
        before, row.status = row.status, status
        r.updated_at = utcnow()
        s.add(ListingEventRow(listing_id=listing_id, actor_id=actor_id, kind="item_status",
                              data={"item": row.title, "from": before, "to": status}))
        s.flush()
        return _to_model(r)


def photo_hashes() -> list[tuple[str, str | None, str, int]]:
    """(listing id, owner id, listing status, hash) of every hashed photo."""
    with SessionLocal() as s:
        rows = s.execute(select(PhotoRow.listing_id, ListingRow.owner_id, ListingRow.status, PhotoRow.phash)
                         .join(ListingRow, ListingRow.id == PhotoRow.listing_id).where(PhotoRow.phash.is_not(None)))
        return [(a, b, c.value if hasattr(c, "value") else c, d) for a, b, c, d in rows]


def remove_photo(listing_id: str, photo_id: int, actor_id: str | None = None) -> tuple[str, str] | None:
    """Delete the row and return its storage keys, or None if the photo is not on this listing."""
    with SessionLocal.begin() as s:
        p = s.get(PhotoRow, photo_id)
        if p is None or p.listing_id != listing_id:
            return None
        keys = (p.key, p.thumb_key)
        s.delete(p)
        s.add(ListingEventRow(listing_id=listing_id, actor_id=actor_id, kind="photo_removed", data={"key": p.key}))
        return keys


def listings_of(owner_id: str) -> list[Listing]:
    expire_due()
    with SessionLocal() as s:
        rows = s.scalars(select(ListingRow).where(ListingRow.owner_id == owner_id).order_by(ListingRow.created_at.desc()))
        return [_to_model(r) for r in rows]


# ---------- accounts, sessions, SMS codes ----------

def _account(r: AccountRow) -> Account:
    return Account(id=r.id, phone=r.phone, name=r.name, city=r.city, seller_type=r.seller_type, role=r.role,
                   blocked=r.blocked, blocked_reason=r.blocked_reason, email=r.email or "",
                   hide_since=bool(r.hide_since), hide_sales=bool(r.hide_sales),
                   email_verified=bool(r.email_verified and r.email), deactivated=bool(r.deactivated),
                   blocked_at=r.blocked_at, business_verified=bool(r.business_verified),
                   delete_after=r.delete_after, created_at=r.created_at)


def get_or_create_account(phone: str) -> Account:
    with SessionLocal.begin() as s:
        r = s.scalar(select(AccountRow).where(AccountRow.phone == phone))
        if r is None:
            r = AccountRow(id=str(uuid.uuid4()), phone=phone, created_at=utcnow())
            s.add(r)
            s.flush()
        return _account(r)


def update_account(account_id: str, **fields) -> Account:
    with SessionLocal.begin() as s:
        r = s.get(AccountRow, account_id)
        for k, v in fields.items():
            setattr(r, k, v.value if hasattr(v, "value") else v)
        if r.seller_type != "business":
            r.business_verified = False  # ID-003: the mark belongs to a business seller only
        s.flush()
        return _account(r)


SESSION_IDLE = timedelta(days=90)  # AUTH-005: a session unused this long ends by itself
SEEN_STEP = timedelta(hours=1)  # last_seen is written at most hourly, not on every request


def _mark_login(s, account_id: str) -> None:
    day = _kz_day(utcnow()).isoformat()
    if s.get(DailyActiveRow, (day, account_id)) is None:
        s.add(DailyActiveRow(day=day, account_id=account_id))


def create_session(account_id: str, device: str = "") -> str:
    """New session. Returns the token; the caller learns from `is_new_device` whether to warn by email."""
    token = secrets.token_urlsafe(32)
    with SessionLocal.begin() as s:
        s.add(SessionRow(token_hash=_hash(token), account_id=account_id, device=device[:120], last_seen=utcnow()))
        _mark_login(s, account_id)
    return token


def is_new_device(account_id: str, device: str) -> bool:
    """True if no other live session of the account comes from this kind of device."""
    with SessionLocal() as s:
        same = s.scalar(select(func.count()).select_from(SessionRow).where(
            SessionRow.account_id == account_id, SessionRow.device == device[:120]))
        return (same or 0) <= 1


def account_for_token(token: str) -> Account | None:
    if not token:
        return None
    with SessionLocal.begin() as s:
        sess = s.get(SessionRow, _hash(token))
        if not sess:
            return None
        now = utcnow()
        if sess.last_seen and now - sess.last_seen > SESSION_IDLE:
            s.delete(sess)
            return None
        if not sess.last_seen or now - sess.last_seen > SEEN_STEP or _kz_day(sess.last_seen) != _kz_day(now):
            sess.last_seen = now
            day = _kz_day(now).isoformat()  # ADM-003: one activity row per person and day
            if s.get(DailyActiveRow, (day, sess.account_id)) is None:
                s.add(DailyActiveRow(day=day, account_id=sess.account_id))
        r = s.get(AccountRow, sess.account_id)
        if not r or r.blocked:
            return None  # a blocked account is signed out everywhere
        acc = _account(r)
        if acc.role != "user" and not sess.staff_ok and staff_2fa_required():
            # ADR-0017: staff powers start only after the second factor; the person is an ordinary user until then
            acc = acc.model_copy(update={"role": "user", "role_pending": acc.role})
        return acc


def staff_2fa_required() -> bool:
    mode = (settings.staff_2fa or "auto").lower()
    return mode == "on" or (mode == "auto" and settings.environment != "development")


def confirm_staff_session(token: str) -> None:
    with SessionLocal.begin() as s:
        sess = s.get(SessionRow, _hash(token))
        if sess:
            sess.staff_ok = True


def totp_state(account_id: str) -> dict:
    with SessionLocal() as s:
        r = s.get(AccountRow, account_id)
        return {"secret": r.totp_secret, "on": bool(r.totp_on), "step": r.totp_step or 0,
                "backup": list(r.totp_backup or [])}


def save_totp(account_id: str, **fields) -> None:
    with SessionLocal.begin() as s:
        r = s.get(AccountRow, account_id)
        for k, v in fields.items():
            setattr(r, f"totp_{k}", v)


def reset_totp(phone: str) -> Account | None:
    """Lost phone: the next staff sign-in sets up a new authenticator; every staff session must pass again."""
    with SessionLocal.begin() as s:
        r = s.scalar(select(AccountRow).where(AccountRow.phone == phone))
        if r is None:
            return None
        r.totp_secret, r.totp_on, r.totp_step, r.totp_backup = "", False, 0, None
        for sess in s.scalars(select(SessionRow).where(SessionRow.account_id == r.id)):
            sess.staff_ok = False
        return _account(r)


def sessions_of(account_id: str, current_token: str = "") -> list[dict]:
    """The account's devices, newest activity first. `id` is a short public handle, not the token."""
    cur = _hash(current_token) if current_token else ""
    with SessionLocal() as s:
        rows = s.scalars(select(SessionRow).where(SessionRow.account_id == account_id)
                         .order_by(SessionRow.last_seen.desc())).all()
        return [{"id": r.token_hash[:16], "device": r.device or "Неизвестное устройство", "created_at": r.created_at,
                 "last_seen": r.last_seen, "current": r.token_hash == cur} for r in rows]


def end_sessions(account_id: str, session_id: str | None = None, keep_token: str = "") -> int:
    """End one session by its public id, or all except the current one. Returns how many ended."""
    keep = _hash(keep_token) if keep_token else ""
    with SessionLocal.begin() as s:
        rows = s.scalars(select(SessionRow).where(SessionRow.account_id == account_id)).all()
        gone = [r for r in rows if (r.token_hash[:16] == session_id if session_id else r.token_hash != keep)]
        for r in gone:
            s.delete(r)
        return len(gone)


def put_confirm_code(key: str, target: str, code: str) -> None:
    with SessionLocal.begin() as s:
        s.merge(ConfirmCodeRow(key=key, target=target, code_hash=_hash(code), attempts=0,
                               expires_at=utcnow() + SMS_CODE_TTL))


def pending_target(key: str) -> str | None:
    with SessionLocal() as s:
        r = s.get(ConfirmCodeRow, key)
        return r.target if r and r.expires_at >= utcnow() and r.attempts < SMS_MAX_ATTEMPTS else None


def check_confirm_code(key: str, code: str, consume: bool = True) -> str | None:
    """The target the code was sent to, if the code is right and fresh; wrong tries are limited."""
    with SessionLocal.begin() as s:
        r = s.get(ConfirmCodeRow, key)
        if r is None or r.expires_at < utcnow() or r.attempts >= SMS_MAX_ATTEMPTS:
            return None
        if secrets.compare_digest(r.code_hash, _hash(code.strip())):
            target = r.target
            if consume:
                s.delete(r)
            return target
        r.attempts += 1
        return None


def drop_confirm_code(key: str) -> None:
    with SessionLocal.begin() as s:
        r = s.get(ConfirmCodeRow, key)
        if r:
            s.delete(r)


def email_taken(email: str, except_id: str) -> bool:
    with SessionLocal() as s:
        return s.scalar(select(func.count()).select_from(AccountRow).where(
            func.lower(AccountRow.email) == email.lower(), AccountRow.email_verified.is_(True),
            AccountRow.id != except_id)) > 0


def delete_session(token: str) -> None:
    with SessionLocal.begin() as s:
        sess = s.get(SessionRow, _hash(token))
        if sess:
            s.delete(sess)


def put_sms_code(phone: str, code: str) -> None:
    with SessionLocal.begin() as s:
        s.merge(SmsCodeRow(phone=phone, code_hash=_hash(code), attempts=0, expires_at=utcnow() + SMS_CODE_TTL))


def check_sms_code(phone: str, code: str) -> bool:
    """True once for a correct, unexpired code. Wrong attempts are limited to stop brute force."""
    with SessionLocal.begin() as s:
        r = s.get(SmsCodeRow, phone)
        if r is None or r.expires_at < utcnow() or r.attempts >= SMS_MAX_ATTEMPTS:
            return False
        if secrets.compare_digest(r.code_hash, _hash(code)):
            s.delete(r)
            return True
        r.attempts += 1
        return False


# ---------- moderation ----------

def _case(r: ModerationCaseRow) -> ModerationCase:
    return ModerationCase(id=r.id, listing_id=r.listing_id, kind=r.kind, status=r.status, reasons=list(r.reasons or []),
                          text=r.text, reporter_id=r.reporter_id, decision=r.decision, note=r.note,
                          resolver_id=r.resolver_id, created_at=r.created_at, resolved_at=r.resolved_at)


def open_case(listing_id: str, kind: str, reasons: list[str], text: str = "", reporter_id: str | None = None,
              status: str = "open", decision: str | None = None) -> ModerationCase:
    with SessionLocal.begin() as s:
        r = ModerationCaseRow(listing_id=listing_id, kind=kind, reasons=reasons, text=text, reporter_id=reporter_id,
                              status=status, decision=decision, resolved_at=utcnow() if status == "resolved" else None)
        s.add(r)
        s.flush()
        return _case(r)


def cases(*, status: str | None = None, listing_id: str | None = None, kind: str | None = None,
          reporter_id: str | None = None) -> list[ModerationCase]:
    q = select(ModerationCaseRow).order_by(ModerationCaseRow.id)
    if status:
        q = q.where(ModerationCaseRow.status == status)
    if listing_id:
        q = q.where(ModerationCaseRow.listing_id == listing_id)
    if kind:
        q = q.where(ModerationCaseRow.kind == kind)
    if reporter_id:
        q = q.where(ModerationCaseRow.reporter_id == reporter_id)
    with SessionLocal() as s:
        return [_case(r) for r in s.scalars(q)]


def case_by_id(case_id: int) -> ModerationCase | None:
    with SessionLocal() as s:
        r = s.get(ModerationCaseRow, case_id)
        return _case(r) if r else None


def resolve_cases(listing_id: str, decision: str, note: str, resolver_id: str | None,
                  only_id: int | None = None) -> int:
    """Close the open cases of a listing (or one case) with the same decision."""
    q = select(ModerationCaseRow).where(ModerationCaseRow.listing_id == listing_id, ModerationCaseRow.status == "open")
    if only_id is not None:
        q = q.where(ModerationCaseRow.id == only_id)
    with SessionLocal.begin() as s:
        rows = list(s.scalars(q))
        for r in rows:
            r.status, r.decision, r.note, r.resolver_id, r.resolved_at = "resolved", decision, note, resolver_id, utcnow()
        return len(rows)


def owner_titles(owner_id: str, exclude_id: str) -> list[tuple[str, str]]:
    """(id, title) of the owner's live listings, for the duplicate check."""
    live = [ListingStatus.active.value, ListingStatus.reserved.value, ListingStatus.pending.value]
    with SessionLocal() as s:
        rows = s.execute(select(ListingRow.id, ListingRow.title).where(
            ListingRow.owner_id == owner_id, ListingRow.id != exclude_id, ListingRow.status.in_(live)))
        return [(i, t) for i, t in rows]


def category_prices(category: str, direction: str) -> list[Decimal]:
    with SessionLocal() as s:
        return list(s.scalars(select(ListingRow.price).where(
            ListingRow.category == category, ListingRow.direction == direction,
            ListingRow.status.in_([ListingStatus.active.value, ListingStatus.reserved.value]), ListingRow.price > 0)))


def has_admin() -> bool:
    with SessionLocal() as s:
        return s.scalar(select(AccountRow.id).where(AccountRow.role == "admin").limit(1)) is not None


def set_role(phone: str, role: str) -> Account | None:
    with SessionLocal.begin() as s:
        r = s.scalar(select(AccountRow).where(AccountRow.phone == phone))
        if r is None:
            return None
        r.role = role
        s.flush()
        return _account(r)


# ---------- staff: accounts, blocking, audit log ----------

def account_by_id(account_id: str) -> Account | None:
    with SessionLocal() as s:
        r = s.get(AccountRow, account_id)
        return _account(r) if r else None


def account_by_phone(phone: str) -> Account | None:
    with SessionLocal() as s:
        r = s.scalar(select(AccountRow).where(AccountRow.phone == phone))
        return _account(r) if r else None


def find_accounts(text: str = "", limit: int = 50) -> list[Account]:
    q = select(AccountRow).order_by(AccountRow.created_at.desc()).limit(limit)
    if text:
        like = f"%{text}%"
        q = q.where(or_(AccountRow.phone.ilike(like), AccountRow.name.ilike(like), AccountRow.id == text))
    with SessionLocal() as s:
        return [_account(r) for r in s.scalars(q)]


def set_blocked(account_id: str, blocked: bool, reason: str = "", by: str | None = None) -> Account:
    with SessionLocal.begin() as s:
        r = s.get(AccountRow, account_id)
        r.blocked, r.blocked_reason = blocked, reason if blocked else ""
        r.blocked_at, r.blocked_by = (utcnow(), by) if blocked else (None, None)
        if blocked:
            s.execute(SessionRow.__table__.delete().where(SessionRow.account_id == account_id))
        s.flush()
        return _account(r)


def set_role_by_id(account_id: str, role: str) -> Account:
    with SessionLocal.begin() as s:
        r = s.get(AccountRow, account_id)
        r.role = role
        s.flush()
        return _account(r)


def audit(actor_id: str | None, action: str, target_type: str, target_id: str, data: dict | None = None) -> None:
    from . import reqctx

    with SessionLocal.begin() as s:
        s.add(AuditRow(actor_id=actor_id, action=action, target_type=target_type, target_id=str(target_id)[:40],
                       data=data or {}, ip=reqctx.ip(), user_agent=reqctx.user_agent()))


def publications_since(owner_id: str, since) -> int:
    """How many times the owner published a listing (new or from a draft) since the given time (ADV-001)."""
    with SessionLocal() as s:
        return s.scalar(select(func.count()).select_from(ListingEventRow).where(
            ListingEventRow.actor_id == owner_id, ListingEventRow.kind == "published",
            ListingEventRow.at >= since)) or 0


def listing_event(listing_id: str, actor_id: str | None, kind: str, data: dict | None = None) -> None:
    with SessionLocal.begin() as s:
        s.add(ListingEventRow(listing_id=listing_id, actor_id=actor_id, kind=kind, data=data or {}))


def audit_entries(*, action: str | None = None, target_id: str | None = None, limit: int = 200,
                  prefix: str | None = None, search: str = "", offset: int = 0) -> list[AuditEntry]:
    """Newest first. prefix: a group of actions ("auth." sign-ins, "order." deals); search: a phone number, an
    address or an object id, the start of it is enough."""
    q = select(AuditRow).order_by(AuditRow.id.desc()).limit(limit).offset(offset)
    if action:
        q = q.where(AuditRow.action == action)
    if prefix:
        q = q.where(AuditRow.action.startswith(prefix))
    if target_id:
        q = q.where(AuditRow.target_id == target_id)
    search = search.strip()
    if re.fullmatch(r"(?:№\s*)?[0-9A-Fa-f]{4}(?:-[0-9A-Fa-f]{4}){2}", search):
        search = search.lstrip("№ ").replace("-", "").lower()  # an order number as the pages show it
    if search:
        digits = "".join(ch for ch in search if ch.isdigit())
        actors = select(AccountRow.id).where(AccountRow.phone.contains(digits)) if len(digits) >= 4 else None
        cond = or_(AuditRow.ip.startswith(search), AuditRow.target_id.startswith(search))
        q = q.where(or_(cond, AuditRow.actor_id.in_(actors)) if actors is not None else cond)
    with SessionLocal() as s:
        return [AuditEntry(id=r.id, at=r.at, actor_id=r.actor_id, action=r.action, target_type=r.target_type,
                           target_id=r.target_id, data=dict(r.data or {}), ip=r.ip or "",
                           user_agent=r.user_agent or "") for r in s.scalars(q)]


def add_category(slug: str, name: str, name_kk: str, icon: str, parent: str | None) -> Category:
    with SessionLocal.begin() as s:
        position = (s.scalar(select(CategoryRow.position).order_by(CategoryRow.position.desc()).limit(1)) or 0) + 1
        s.add(CategoryRow(slug=slug, name=name, name_kk=name_kk, icon=icon, parent=parent, position=position,
                          attributes=[], options={}))
    _forget_categories()
    return category_by_slug(slug)


def set_category_attributes(slug: str, attributes: list[str] | None, options: dict[str, list[str]] | None) -> Category:
    """ADM-002: characteristics and their options (selects and filters). None for both puts back the built-in set."""
    with SessionLocal.begin() as s:
        r = s.get(CategoryRow, slug)
        if attributes is None:
            built_in = next((c for c in seed.CATEGORIES if c.slug == slug), None)
            r.attributes = list(built_in.attributes) if built_in else []
            r.options = dict(built_in.options) if built_in else {}
            r.attrs_custom = False
        else:
            r.attributes, r.options, r.attrs_custom = attributes, options or {}, True
    _forget_categories()
    return category_by_slug(slug)


def category_attrs_custom(slug: str) -> bool:
    with SessionLocal() as s:
        r = s.get(CategoryRow, slug)
        return bool(r and r.attrs_custom)


# ---------- tariffs (ADM-002) ----------

def tariff_prices() -> dict[str, int]:
    with SessionLocal() as s:
        return {r.plan: r.price for r in s.scalars(select(TariffRow))}


def set_tariff(plan: str, price: int, by: str) -> None:
    with SessionLocal.begin() as s:
        r = s.get(TariffRow, plan)
        if r is None:
            s.add(TariffRow(plan=plan, price=price, updated_by=by, updated_at=utcnow()))
        else:
            r.price, r.updated_by, r.updated_at = price, by, utcnow()


def rename_category(slug: str, name: str, name_kk: str) -> Category:
    with SessionLocal.begin() as s:
        r = s.get(CategoryRow, slug)
        r.name, r.name_kk = name, name_kk
    _forget_categories()
    return category_by_slug(slug)


# ---------- chat ----------

def _names(s, ids: set[str]) -> dict[str, str]:
    if not ids:
        return {}
    rows = s.scalars(select(AccountRow).where(AccountRow.id.in_(ids))).all()
    return {r.id: r.name or "Пользователь" for r in rows}


def _blocks(s, me: str, other: str) -> tuple[bool, bool]:
    rows = s.scalars(select(UserBlockRow).where(or_(
        and_(UserBlockRow.blocker_id == me, UserBlockRow.blocked_id == other),
        and_(UserBlockRow.blocker_id == other, UserBlockRow.blocked_id == me)))).all()
    return any(r.blocker_id == me for r in rows), any(r.blocker_id == other for r in rows)


def _conversation(s, r: ConversationRow, me: str) -> Conversation:
    other = r.peer_id if me == r.owner_id else r.owner_id
    listing = s.get(ListingRow, r.listing_id)
    last = s.scalars(select(MessageRow).where(MessageRow.conversation_id == r.id)
                     .order_by(MessageRow.id.desc()).limit(1)).first()
    unread = s.scalar(select(func.count()).select_from(MessageRow).where(
        MessageRow.conversation_id == r.id, MessageRow.sender_id != me, MessageRow.read_at.is_(None)))
    by_me, me_blocked = _blocks(s, me, other)
    return Conversation(
        id=r.id, listing_id=r.listing_id, owner_id=r.owner_id, peer_id=r.peer_id, other_id=other,
        other_name=_names(s, {other}).get(other, "Пользователь"), created_at=r.created_at,
        last_message_at=r.last_message_at, last_message=last.body[:120] if last else "", unread=unread or 0,
        listing_title=listing.title if listing else "Объявление удалено",
        listing_price=listing.price if listing else None,
        listing_status=listing.status if listing else "", blocked_by_me=by_me, blocked_me=me_blocked,
        muted_until=r.owner_muted_until if me == r.owner_id else r.peer_muted_until,
        closed=bool(r.closed_by), closed_by_me=r.closed_by == me)


def open_conversation(listing_id: str, owner_id: str, peer_id: str) -> Conversation:
    with SessionLocal.begin() as s:
        row = s.scalars(select(ConversationRow).where(ConversationRow.listing_id == listing_id,
                                                      ConversationRow.peer_id == peer_id)).first()
        if row is None:
            row = ConversationRow(listing_id=listing_id, owner_id=owner_id, peer_id=peer_id)
            s.add(row)
            s.flush()
        return _conversation(s, row, peer_id)


def conversation_for(conversation_id: int, me: str) -> Conversation | None:
    """The dialog, only if `me` takes part in it."""
    with SessionLocal() as s:
        row = s.get(ConversationRow, conversation_id)
        if row is None or me not in (row.owner_id, row.peer_id):
            return None
        return _conversation(s, row, me)


def conversations_of(me: str) -> list[Conversation]:
    """Dialogs with at least one message, plus empty ones the person started; newest first."""
    with SessionLocal() as s:
        rows = s.scalars(select(ConversationRow).where(
            or_(ConversationRow.peer_id == me,
                and_(ConversationRow.owner_id == me, ConversationRow.last_message_at.is_not(None))))
            .order_by(func.coalesce(ConversationRow.last_message_at, ConversationRow.created_at).desc())
            .limit(200)).all()
        return [_conversation(s, r, me) for r in rows]


def unread_total(me: str) -> int:
    with SessionLocal() as s:
        return s.scalar(select(func.count()).select_from(MessageRow).join(
            ConversationRow, ConversationRow.id == MessageRow.conversation_id).where(
            or_(ConversationRow.owner_id == me, ConversationRow.peer_id == me),
            MessageRow.sender_id != me, MessageRow.read_at.is_(None))) or 0


EDIT_WINDOW = timedelta(minutes=15)  # CHAT-002


def _message(r: MessageRow, me: str) -> ChatMessage:
    mine = r.sender_id == me
    return ChatMessage(id=r.id, conversation_id=r.conversation_id, sender_id=r.sender_id,
                       body="" if r.deleted else r.body, created_at=r.created_at,
                       read_at=None,  # CHAT-002: read status is not shown to anyone
                       mine=mine, edited=bool(r.edited_at), deleted=bool(r.deleted),
                       editable=mine and not r.deleted and utcnow() - r.created_at <= EDIT_WINDOW)


def change_message(conversation_id: int, message_id: int, me: str, body: str | None) -> ChatMessage | None:
    """Edit (body) or delete (body None) my own message within 15 minutes. None if it is not allowed."""
    with SessionLocal.begin() as s:
        r = s.get(MessageRow, message_id)
        if r is None or r.conversation_id != conversation_id or r.sender_id != me or r.deleted \
                or utcnow() - r.created_at > EDIT_WINDOW:
            return None
        if body is None:
            r.deleted = True
        else:
            r.body, r.edited_at = body, utcnow()
        s.flush()
        return _message(r, me)


def set_conversation_state(conversation_id: int, me: str, *, muted_until=..., closed: bool | None = None) -> None:
    with SessionLocal.begin() as s:
        r = s.get(ConversationRow, conversation_id)
        if muted_until is not ...:
            if me == r.owner_id:
                r.owner_muted_until = muted_until
            else:
                r.peer_muted_until = muted_until
        if closed is True and not r.closed_by:
            r.closed_by = me
        elif closed is False and r.closed_by == me:  # only the side that closed it can open it again
            r.closed_by = None


def is_muted(conversation_id: int, account_id: str) -> bool:
    with SessionLocal() as s:
        r = s.get(ConversationRow, conversation_id)
        until = (r.owner_muted_until if account_id == r.owner_id else r.peer_muted_until) if r else None
        return bool(until and until > utcnow())


def add_message(conversation_id: int, sender_id: str, body: str) -> ChatMessage:
    with SessionLocal.begin() as s:
        row = MessageRow(conversation_id=conversation_id, sender_id=sender_id, body=body)
        s.add(row)
        conv = s.get(ConversationRow, conversation_id)
        conv.last_message_at = utcnow()
        s.flush()
        return _message(row, sender_id)


def messages_of(conversation_id: int, me: str, after: int = 0, limit: int = 200) -> list[ChatMessage]:
    """Messages after the given id, oldest first; the other side's messages become read."""
    with SessionLocal.begin() as s:
        s.execute(MessageRow.__table__.update().where(
            MessageRow.conversation_id == conversation_id, MessageRow.sender_id != me,
            MessageRow.read_at.is_(None)).values(read_at=utcnow()))
        rows = s.scalars(select(MessageRow).where(MessageRow.conversation_id == conversation_id,
                                                  MessageRow.id > after)
                         .order_by(MessageRow.id.desc()).limit(limit)).all()
        return [_message(r, me) for r in reversed(rows)]


def is_blocked_between(a: str, b: str) -> bool:
    with SessionLocal() as s:
        by_a, by_b = _blocks(s, a, b)
        return by_a or by_b


def set_user_block(blocker_id: str, blocked_id: str, on: bool) -> None:
    with SessionLocal.begin() as s:
        if on:
            if s.get(UserBlockRow, (blocker_id, blocked_id)) is None:
                s.add(UserBlockRow(blocker_id=blocker_id, blocked_id=blocked_id))
        else:
            s.execute(delete(UserBlockRow).where(UserBlockRow.blocker_id == blocker_id,
                                                 UserBlockRow.blocked_id == blocked_id))


# ---------- favorites and price watch ----------

def set_favorite(account_id: str, listing_id: str, *, watch: bool | None = None,
                 target_price: Decimal | None = None, clear_target: bool = False) -> Favorite:
    with SessionLocal.begin() as s:
        listing = s.get(ListingRow, listing_id)
        row = s.get(FavoriteRow, (account_id, listing_id))
        if row is None:
            row = FavoriteRow(account_id=account_id, listing_id=listing_id, price_at_add=listing.price,
                              watch=bool(watch))
            s.add(row)
        if watch is not None:
            row.watch = watch
        if target_price is not None or clear_target:
            row.target_price = target_price
        s.flush()
        return Favorite(listing=_to_model(listing), created_at=row.created_at, price_at_add=row.price_at_add,
                        watch=row.watch, target_price=row.target_price)


def remove_favorite(account_id: str, listing_id: str) -> None:
    with SessionLocal.begin() as s:
        s.execute(delete(FavoriteRow).where(FavoriteRow.account_id == account_id,
                                            FavoriteRow.listing_id == listing_id))


def favorites_of(account_id: str) -> list[Favorite]:
    expire_due()
    with SessionLocal() as s:
        rows = s.execute(select(FavoriteRow, ListingRow).join(ListingRow, ListingRow.id == FavoriteRow.listing_id)
                         .where(FavoriteRow.account_id == account_id,
                                ListingRow.status.not_in(["draft", "pending", "rejected"]))
                         .order_by(FavoriteRow.created_at.desc())).all()
        return [Favorite(listing=_to_model(lr), created_at=f.created_at, price_at_add=f.price_at_add, watch=f.watch,
                         target_price=f.target_price) for f, lr in rows]


def favorite_ids(account_id: str) -> set[str]:
    with SessionLocal() as s:
        return set(s.scalars(select(FavoriteRow.listing_id).where(FavoriteRow.account_id == account_id)))


def favorite_state(account_id: str, listing_id: str) -> tuple[bool, bool]:
    with SessionLocal() as s:
        row = s.get(FavoriteRow, (account_id, listing_id))
        return row is not None, bool(row and row.watch)


def price_watchers(listing_id: str, new_price: Decimal) -> list[str]:
    """People to tell about a lower price: watching, and the target (if any) is reached."""
    with SessionLocal() as s:
        rows = s.scalars(select(FavoriteRow).where(FavoriteRow.listing_id == listing_id, FavoriteRow.watch)).all()
        return [r.account_id for r in rows if r.target_price is None or new_price <= r.target_price]


def favorites_count(listing_id: str) -> int:
    with SessionLocal() as s:
        return s.scalar(select(func.count()).select_from(FavoriteRow)
                        .where(FavoriteRow.listing_id == listing_id)) or 0


# ---------- relevance of listings (ADV-007) ----------

STALE_STEPS = (30, 45, 60)  # calendar days without confirmation: reminder, reminder, «Неактивный продавец»


def _kz_day(dt: datetime):
    from zoneinfo import ZoneInfo

    return dt.astimezone(ZoneInfo("Asia/Almaty")).date()


def stale_due(now: datetime | None = None) -> list[tuple[str, str, str, int]]:
    """Move active listings to their next stage; returns (owner, listing id, title, days) to remind."""
    now = now or utcnow()
    out = []
    with SessionLocal.begin() as s:
        rows = s.scalars(select(ListingRow).where(ListingRow.status == ListingStatus.active.value,
                                                  ListingRow.owner_id.is_not(None), ListingRow.stale_stage < 60))
        for r in rows:
            days = (_kz_day(now) - _kz_day(r.confirmed_at or r.created_at)).days
            reached = max((d for d in STALE_STEPS if days >= d), default=0)
            if reached > (r.stale_stage or 0):
                r.stale_stage = reached
                out.append((r.owner_id, r.id, r.title, reached))
    return out


def confirm_listing(listing_id: str) -> None:
    with SessionLocal.begin() as s:
        r = s.get(ListingRow, listing_id)
        r.confirmed_at, r.stale_stage = utcnow(), 0


# ---------- view history (USER-002) and daily activity (ADM-003) ----------

HISTORY_KEEP = timedelta(days=90)


def remember_view(account_id: str, listing_id: str) -> None:
    with SessionLocal.begin() as s:
        row = s.get(ViewHistoryRow, (account_id, listing_id))
        if row:
            row.viewed_at = utcnow()
        else:
            s.add(ViewHistoryRow(account_id=account_id, listing_id=listing_id))


def view_history(account_id: str) -> list[tuple[datetime, Listing]]:
    cutoff = utcnow() - HISTORY_KEEP
    with SessionLocal() as s:
        rows = s.execute(select(ViewHistoryRow.viewed_at, ListingRow).join(
            ListingRow, ListingRow.id == ViewHistoryRow.listing_id).where(
            ViewHistoryRow.account_id == account_id, ViewHistoryRow.viewed_at >= cutoff)
            .order_by(ViewHistoryRow.viewed_at.desc()).limit(200)).all()
        return [(at, _to_model(r)) for at, r in rows]


def forget_views(account_id: str, listing_id: str | None = None) -> None:
    with SessionLocal.begin() as s:
        q = delete(ViewHistoryRow).where(ViewHistoryRow.account_id == account_id)
        if listing_id:
            q = q.where(ViewHistoryRow.listing_id == listing_id)
        s.execute(q)


def purge_history() -> None:
    with SessionLocal.begin() as s:
        s.execute(delete(ViewHistoryRow).where(ViewHistoryRow.viewed_at < utcnow() - HISTORY_KEEP))
        # sign-in records (address, browser) are kept a year: enough to look into a hacked account or fraud
        s.execute(delete(AuditRow).where(AuditRow.action.startswith("auth."), AuditRow.at < utcnow() - SIGN_IN_KEEP))


SIGN_IN_KEEP = timedelta(days=365)



def reply_delays(owner_id: str, days: int = 90, limit: int = 50) -> tuple[list[float], int]:
    """How fast a seller answers: seconds from the first message of each recent dialog about their listings
    to their first answer after it, and how many such dialogs there were (answered or not)."""
    since = utcnow() - timedelta(days=days)
    with SessionLocal() as s:
        convs = s.scalars(select(ConversationRow.id).where(
            ConversationRow.owner_id == owner_id, ConversationRow.last_message_at.is_not(None),
            ConversationRow.created_at >= since).order_by(ConversationRow.id.desc()).limit(limit)).all()
        if not convs:
            return [], 0
        rows = s.execute(select(MessageRow.conversation_id, MessageRow.sender_id, MessageRow.created_at)
                         .where(MessageRow.conversation_id.in_(convs)).order_by(MessageRow.id)).all()
    first_ask: dict[int, datetime] = {}
    delays: dict[int, float] = {}
    for conv_id, sender, at in rows:
        if sender != owner_id:
            first_ask.setdefault(conv_id, at)
        elif conv_id in first_ask and conv_id not in delays:
            delays[conv_id] = max(0.0, (at - first_ask[conv_id]).total_seconds())
    return list(delays.values()), len(first_ask)


def last_seen(account_id: str) -> datetime | None:
    """When the person last used any of their sessions (AUTH-005 keeps it per device)."""
    from .db import SessionRow

    with SessionLocal() as s:
        return s.scalar(select(func.max(SessionRow.last_seen)).where(SessionRow.account_id == account_id))
