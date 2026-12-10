"""Data access layer. Modules talk to the database only through these functions.

Each function opens its own short session and returns Pydantic models, so API and
web code never hold ORM objects.
"""
from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import or_, select

from . import media, seed
from .db import (
    AccountRow,
    Base,
    CategoryRow,
    ListingRow,
    PhotoRow,
    PriceHistoryRow,
    SessionLocal,
    SessionRow,
    SmsCodeRow,
    engine,
    utcnow,
)
from .models import Account, Category, Listing, ListingStatus, Photo, PricePoint

CITIES = seed.CITIES
SMS_CODE_TTL = timedelta(minutes=5)
SMS_MAX_ATTEMPTS = 5


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


# ---------- setup ----------

def init_db(with_demo: bool = True) -> None:
    """Create tables if missing (Alembic owns real migrations) and load reference/demo data once."""
    Base.metadata.create_all(engine)
    with SessionLocal.begin() as s:
        if s.scalar(select(CategoryRow.slug).limit(1)) is None:
            for i, c in enumerate(seed.CATEGORIES):
                s.add(CategoryRow(position=i, **c.model_dump()))
            s.flush()
            if with_demo:
                for x in seed.DEMO_LISTINGS:
                    s.add(_to_row(x))


# ---------- catalog ----------

def categories() -> list[Category]:
    with SessionLocal() as s:
        rows = s.scalars(select(CategoryRow).order_by(CategoryRow.position)).all()
        return [Category(slug=r.slug, name=r.name, name_kk=r.name_kk, icon=r.icon, parent=r.parent,
                         attributes=list(r.attributes or [])) for r in rows]


def category_by_slug(slug: str | None) -> Category | None:
    return next((c for c in categories() if c.slug == slug), None) if slug else None


def child_slugs(slug: str) -> set[str]:
    return {slug} | {c.slug for c in categories() if c.parent == slug}


# ---------- listings ----------

def _to_model(r: ListingRow) -> Listing:
    return Listing(
        id=r.id, direction=r.direction, title=r.title, description=r.description, category=r.category,
        price=r.price, currency=r.currency, quantity=r.quantity, condition=r.condition, city=r.city,
        seller_name=r.seller_name, owner_id=r.owner_id, seller_type=r.seller_type, status=r.status,
        attributes=dict(r.attributes or {}), hue=r.hue, created_at=r.created_at, exchange_for=r.exchange_for,
        price_history=[PricePoint(price=p.price, changed_at=p.changed_at) for p in r.price_history],
        photos=[Photo(id=p.id, url=media.storage.url(p.key), thumb_url=media.storage.url(p.thumb_key))
                for p in r.photos],
    )


def _to_row(x: Listing) -> ListingRow:
    data = x.model_dump(exclude={"price_history", "photos"})
    data = {k: (v.value if hasattr(v, "value") else v) for k, v in data.items()}
    row = ListingRow(**data)
    row.price_history = [PriceHistoryRow(price=p.price, changed_at=p.changed_at) for p in x.price_history]
    return row


def new_listing_id() -> str:
    # Random public id: does not reveal how many listings exist (design doc 6.2).
    return "L" + secrets.token_hex(5)


def find_listings(*, direction=None, categories_in: set[str] | None = None, city=None, price_min=None,
                  price_max=None, condition=None, words: list[str] | None = None,
                  statuses=(ListingStatus.active, ListingStatus.reserved)) -> list[Listing]:
    q = select(ListingRow).where(ListingRow.status.in_([s.value for s in statuses]))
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
    for w in words or []:
        like = f"%{w}%"
        q = q.where(or_(ListingRow.title.ilike(like), ListingRow.description.ilike(like)))
    with SessionLocal() as s:
        return [_to_model(r) for r in s.scalars(q).all()]


def listing_by_id(listing_id: str) -> Listing | None:
    with SessionLocal() as s:
        r = s.get(ListingRow, listing_id)
        return _to_model(r) if r else None


def add_listing(x: Listing) -> Listing:
    with SessionLocal.begin() as s:
        s.add(_to_row(x))
    return x


def set_price(listing_id: str, price: Decimal) -> Listing:
    with SessionLocal.begin() as s:
        r = s.get(ListingRow, listing_id)
        r.price = price
        r.price_history.append(PriceHistoryRow(price=price, changed_at=utcnow()))
        s.flush()
        return _to_model(r)


def add_photo(listing_id: str, key: str, thumb_key: str) -> Listing:
    with SessionLocal.begin() as s:
        r = s.get(ListingRow, listing_id)
        r.photos.append(PhotoRow(key=key, thumb_key=thumb_key, position=len(r.photos)))
        s.flush()
        return _to_model(r)


def remove_photo(listing_id: str, photo_id: int) -> tuple[str, str] | None:
    """Delete the row and return its storage keys, or None if the photo is not on this listing."""
    with SessionLocal.begin() as s:
        p = s.get(PhotoRow, photo_id)
        if p is None or p.listing_id != listing_id:
            return None
        keys = (p.key, p.thumb_key)
        s.delete(p)
        return keys


def set_status(listing_id: str, status: ListingStatus) -> Listing:
    with SessionLocal.begin() as s:
        r = s.get(ListingRow, listing_id)
        r.status = status.value
        s.flush()
        return _to_model(r)


def listings_of(owner_id: str) -> list[Listing]:
    with SessionLocal() as s:
        rows = s.scalars(select(ListingRow).where(ListingRow.owner_id == owner_id).order_by(ListingRow.created_at.desc()))
        return [_to_model(r) for r in rows]


# ---------- accounts, sessions, SMS codes ----------

def _account(r: AccountRow) -> Account:
    return Account(id=r.id, phone=r.phone, name=r.name, city=r.city, seller_type=r.seller_type, created_at=r.created_at)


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
        s.flush()
        return _account(r)


def create_session(account_id: str) -> str:
    token = secrets.token_urlsafe(32)
    with SessionLocal.begin() as s:
        s.add(SessionRow(token_hash=_hash(token), account_id=account_id))
    return token


def account_for_token(token: str) -> Account | None:
    if not token:
        return None
    with SessionLocal() as s:
        sess = s.get(SessionRow, _hash(token))
        if not sess:
            return None
        r = s.get(AccountRow, sess.account_id)
        return _account(r) if r else None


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
