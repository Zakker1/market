"""Listing module: create, edit, copy, statuses with the 72-hour reserve, photos and change history.

Rules come from the concept (3.2-3.5, 4) and ТЗ ADV-003..ADV-005:
- statuses Active, Reserved, Sold, plus Draft and Archive;
- a reserve lasts 72 hours and may be extended once by 72 hours, then returns to Active;
- buy and exchange requests are active for 72 hours, then go to the archive;
- every change is written to the listing history (repo.update_listing).
"""
from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from ..core import describe as describe_mod
from ..core import geo, legal, media, photohash, realty, repo, vin
from ..core.config import settings
from ..core.models import (
    Account,
    Condition,
    Direction,
    ItemStatus,
    Listing,
    ListingEvent,
    ListingItem,
    ListingStatus,
    ModerationCase,
    PricePoint,
    SellerType,
)
from ..core.ratelimit import RateLimiter
from ..core.rbac import Perm, can
from . import moderation
from .auth import current_account

router = APIRouter(prefix="/listings", tags=["listings"])

S = ListingStatus
RESERVE_TIME = timedelta(hours=72)
REQUEST_TIME = timedelta(hours=72)  # buy and exchange requests
TRANSITIONS: dict[ListingStatus, set[ListingStatus]] = {
    S.draft: {S.active, S.archived},
    S.active: {S.reserved, S.sold, S.archived},
    S.reserved: {S.active, S.sold, S.archived},
    S.sold: {S.active, S.archived},
    S.archived: {S.active},  # restore from the archive
    S.pending: {S.archived},  # waits for a moderator
    S.rejected: {S.archived},  # edit to fix it, or appeal
}
STATUS_NAMES = {S.draft: "Черновик", S.active: "Активно", S.reserved: "Зарезервировано", S.sold: "Продано",
                S.archived: "В архиве", S.pending: "На проверке", S.rejected: "Отклонено"}
PRIVATE = (S.draft, S.pending, S.rejected)  # seen only by the owner and moderators
MAX_ITEMS = 50
MAX_PRICE = Decimal("1e12")  # a price beyond any real one would overflow the column and the order amount
EDITABLE = ("title", "description", "category", "quantity", "condition", "city", "district", "exchange_for",
            "attributes", "delivery")
Attrs = dict[str, str]


class ListingIn(BaseModel):
    direction: Direction = Direction.sale
    title: str = Field(min_length=3, max_length=120)
    description: str = Field(default="", max_length=4000)
    category: str
    price: Decimal = Field(ge=0, le=MAX_PRICE)
    quantity: int = Field(default=1, ge=1, le=10000)
    condition: Condition = Condition.used
    city: str
    district: str | None = Field(default=None, max_length=40, description="Район города (Алматы, Астана, Шымкент)")
    exchange_for: str | None = Field(default=None, max_length=200)
    attributes: Attrs = Field(default_factory=dict, max_length=16)
    delivery: bool = Field(default=False, description="Продавец может отправить в другой город")
    items: list[ListingItem] = Field(default_factory=list, max_length=MAX_ITEMS,
                                     description="ADV-008: позиции мультиобъявления со своими статусами")
    draft: bool = False  # ADV-002: save without publishing; it is published later from "My listings"


class ItemsIn(BaseModel):
    items: list[ListingItem] = Field(max_length=MAX_ITEMS)


class ItemStatusIn(BaseModel):
    status: ItemStatus


class ItemsStatusIn(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=MAX_ITEMS)
    status: ItemStatus


class ListingEdit(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=120)
    description: str | None = Field(default=None, max_length=4000)
    category: str | None = None
    quantity: int | None = Field(default=None, ge=1, le=10000)
    condition: Condition | None = None
    city: str | None = None
    district: str | None = Field(default=None, max_length=40)
    exchange_for: str | None = Field(default=None, max_length=200)
    attributes: Attrs | None = Field(default=None, max_length=16)
    delivery: bool | None = None


class PriceIn(BaseModel):
    price: Decimal = Field(ge=0, le=MAX_PRICE)


class StatusIn(BaseModel):
    status: ListingStatus


class BulkStatusIn(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=100)
    status: ListingStatus


class BulkResult(BaseModel):
    updated: list[str]
    errors: dict[str, str]


def category_attributes(slug: str | None) -> tuple[list[str], dict[str, list[str]]]:
    """Characteristics of a category, its section's first: (names in order, options for the ones with a list)."""
    names: list[str] = []
    options: dict[str, list[str]] = {}
    for c in repo.category_path(slug):
        names += [n for n in c.attributes if n not in names]
        options.update(c.options)
    return names, options


def clean_attributes(category: str, attrs: dict[str, str] | None) -> dict[str, str]:
    """Keep the characteristics this category has, drop empty values, and accept only listed options."""
    names, options = category_attributes(category)
    out: dict[str, str] = {}
    for name, value in (attrs or {}).items():
        value = " ".join(str(value).split())[:80]
        if name not in names or not value:
            continue
        if name in options and value not in options[name]:
            raise HTTPException(422, f"Недопустимое значение «{value}» для «{name}»")
        if name == "VIN":
            value = vin.normalize(value)
            if not vin.is_valid(value):
                raise HTTPException(422, "VIN: 17 латинских букв и цифр, без I, O и Q")
        out[name] = value
    return out


def _check_refs(category: str | None, city: str | None, district: str | None = None) -> None:
    if category is not None and not repo.category_by_slug(category):
        raise HTTPException(422, "Неизвестная категория")
    if city is not None and city not in repo.CITIES:
        raise HTTPException(422, "Неизвестный город")
    if district and district not in geo.DISTRICTS.get(city or "", {}):
        raise HTTPException(422, "Такого района нет в этом городе")


def create_listing(data: ListingIn, seller_name: str, owner_id: str | None = None,
                   account: Account | None = None) -> Listing:
    _check_refs(data.category, data.city, data.district or None)
    data = data.model_copy(update={"district": data.district or None})
    data = data.model_copy(update={"attributes": clean_attributes(data.category, data.attributes)})
    if data.direction != Direction.sale and account is not None:
        from .payments import require_access  # payments does not import listings

        require_access(account, "«Покупке» и «Обмену»")
    if not data.draft and owner_id:
        check_publication_limit(owner_id)
        if account is not None:
            from .identity import require_identity

            require_identity(account)
        if legal.needs_reconsent(owner_id):
            raise HTTPException(409, "Обновились правила площадки. Примите новую редакцию, чтобы публиковать объявления.")
    now = datetime.now(UTC)
    listing = Listing(
        id=repo.new_listing_id(), seller_name=seller_name or "Пользователь", owner_id=owner_id,
        created_at=now,
        price_history=[PricePoint(price=data.price, changed_at=now)],
        hue=sum(map(ord, data.title)) % 360,
        expires_at=now + REQUEST_TIME if data.direction != Direction.sale and not data.draft else None,
        status=S.draft if data.draft else S.active,
        **data.model_dump(exclude={"draft"}),
    )
    saved = repo.add_listing(listing, actor_id=owner_id)
    if owner_id and account is not None and account.seller_type == SellerType.business and not data.draft:
        from .shops import announce

        announce(owner_id, saved.id, saved.title)
    if data.draft:
        return saved
    repo.listing_event(saved.id, owner_id, "published")
    return moderation.moderate_new(saved)


def check_publication_limit(owner_id: str) -> None:
    """ADV-001: at most `daily_publications` publications in 24 hours (new listings and published drafts)."""
    from .shops import daily_limit  # shops does not import this module

    since = datetime.now(UTC) - timedelta(days=1)
    limit = daily_limit(owner_id)
    if repo.publications_since(owner_id, since) >= limit:
        raise HTTPException(429, f"Можно опубликовать не больше {limit} объявлений за сутки. "
                                 "Сохраните объявление как черновик и опубликуйте его завтра.")


# ---------- lifecycle (shared by the API and the web pages) ----------

def change_status(listing: Listing, status: ListingStatus, actor_id: str) -> Listing:
    current = listing.status
    if status == current:
        return listing
    if status not in TRANSITIONS[current]:
        raise HTTPException(409, f"Нельзя перевести из «{STATUS_NAMES[current]}» в «{STATUS_NAMES[status]}»")
    if status == S.reserved and listing.direction != Direction.sale:
        raise HTTPException(409, "Резерв доступен только для объявлений о продаже")
    now = datetime.now(UTC)
    changes: dict = {"status": status}
    if status == S.reserved:
        changes |= {"reserved_until": now + RESERVE_TIME, "reserve_extended": False}
    elif current == S.reserved:
        changes |= {"reserved_until": None, "reserve_extended": False}
    if status == S.archived:
        if listing.owner_id == actor_id:
            from .payments import closing_plan, price_of

            plan = closing_plan(listing)
            if plan:
                raise HTTPException(402, f"Закрытие объявления стоит {price_of(plan)} ₸. "
                                         "Если товар продан, отметьте «Продано»: это бесплатно.")
        changes["archived_at"] = now
    elif current == S.archived:
        changes["archived_at"] = None
    if status == S.active and current == S.draft and listing.owner_id == actor_id:
        check_publication_limit(actor_id)
        repo.listing_event(listing.id, actor_id, "published")
    if status == S.active and current in (S.draft, S.archived) and listing.direction != Direction.sale:
        changes["expires_at"] = now + REQUEST_TIME  # a published or restored request gets a fresh 72 hours
    updated = repo.update_listing(listing.id, actor_id, "status", changes, {"from": current.value, "to": status.value})
    if status == S.active and current in (S.draft, S.archived):
        # Publishing a draft or restoring from the archive goes through the same checks as a new listing.
        updated = moderation.moderate_new(updated)
    return updated


def extend_reserve(listing: Listing, actor_id: str) -> Listing:
    if listing.status != S.reserved or listing.reserved_until is None:
        raise HTTPException(409, "Объявление не в резерве")
    if listing.reserve_extended:
        raise HTTPException(409, "Резерв можно продлить только один раз")
    until = listing.reserved_until + RESERVE_TIME
    return repo.update_listing(listing.id, actor_id, "reserve_extended",
                               {"reserved_until": until, "reserve_extended": True}, {"until": until.isoformat()})


def edit_listing(listing: Listing, body: ListingEdit, actor_id: str) -> Listing:
    if listing.status == S.archived:
        raise HTTPException(409, "Архивное объявление сначала нужно восстановить")
    data = body.model_dump(exclude_unset=True)
    if data.get("delivery") is None:
        data.pop("delivery", None)
    _check_refs(data.get("category"), data.get("city"), None)
    if "city" in data or "district" in data:
        city = data.get("city") or listing.city
        if "district" in data:
            district = data["district"]
        else:  # another city drops the old district
            district = listing.district if city == listing.city else None
        _check_refs(None, city, district or None)
        data["district"] = district or None
    if "attributes" in data:
        data["attributes"] = clean_attributes(data.get("category") or listing.category, data["attributes"])
    old = listing.model_dump(include=set(EDITABLE), mode="json")
    new = {k: (v.value if hasattr(v, "value") else v) for k, v in data.items()}
    diff = {k: [old[k], v] for k, v in new.items() if old.get(k) != v}
    if not diff:
        return listing
    updated = repo.update_listing(listing.id, actor_id, "edit", {k: v[1] for k, v in diff.items()}, {"fields": diff})
    return moderation.moderate_edit(updated, set(diff))


def copy_listing(listing: Listing, account: Account) -> Listing:
    """A copy is a new draft (ТЗ ADV-003). Photos are not copied: the seller adds fresh ones."""
    now = datetime.now(UTC)
    copy = listing.model_copy(update={
        "id": repo.new_listing_id(), "status": S.draft, "created_at": now, "updated_at": None,
        "owner_id": account.id, "photos": [],
        "price_history": [PricePoint(price=listing.price, changed_at=now)],
        "reserved_until": None, "reserve_extended": False, "archived_at": None,
        "expires_at": None, "copied_from": listing.id,
        "items": [ListingItem(title=i.title, price=i.price) for i in listing.items],  # all available again
    })
    return repo.add_listing(copy, actor_id=account.id, event="copied")


# ---------- endpoints ----------

def optional_account(authorization: str = Header(default="")) -> Account | None:
    return repo.account_for_token(authorization.removeprefix("Bearer ").strip())


def visible_listing(listing_id: str, account: Account | None) -> Listing:
    """Drafts, pending and rejected listings are seen only by the owner and moderators.

    Sold and archived listings stay visible with their status.
    """
    found = repo.listing_by_id(listing_id)
    if not found:
        raise HTTPException(404, "Объявление не найдено")
    if found.status in PRIVATE:
        allowed = account is not None and (account.id == found.owner_id or can(account, Perm.view_private))
        if not allowed:
            raise HTTPException(404, "Объявление не найдено")
    return found


class TranslationOut(BaseModel):
    title: str
    description: str
    source: str
    target: str
    automatic: bool = True


@router.get("/{listing_id}/translation", response_model=TranslationOut)
def get_translation(listing_id: str, lang: str = Query(pattern="^(ru|kk)$"),
                    account: Account | None = Depends(optional_account)):
    """Automatic translation of the title and description; 503 when no translation service is set up."""
    from ..core import translate

    x = visible_listing(listing_id, account)
    try:
        return TranslationOut(**translate.listing(x.id, x.title, x.description, lang))
    except translate.NotAvailable as exc:
        raise HTTPException(503, "Перевод сейчас недоступен") from exc


@router.get("/{listing_id}", response_model=Listing)
def get_listing(listing_id: str, request: Request, account: Account | None = Depends(optional_account)):
    listing = visible_listing(listing_id, account)
    from .reputation import record_view  # reputation imports this module

    record_view(listing, request, account)
    return listing


def owned(listing_id: str, account: Account) -> Listing:
    listing = repo.listing_by_id(listing_id)
    if not listing:
        raise HTTPException(404, "Объявление не найдено")
    if listing.owner_id != account.id:
        raise HTTPException(403, "Можно менять только свои объявления")
    return listing


@router.post("", response_model=Listing, status_code=201)
def post_listing(body: ListingIn, account: Account = Depends(current_account)):
    return create_listing(body, account.name or account.phone[-4:], account.id, account)


@router.post("/bulk/status", response_model=BulkResult)
def bulk_status(body: BulkStatusIn, account: Account = Depends(current_account)):
    """Mass status change (concept 3.2). Each listing is checked on its own; one failure does not stop the rest."""
    updated, errors = [], {}
    for listing_id in dict.fromkeys(body.ids):
        try:
            change_status(owned(listing_id, account), body.status, account.id)
            updated.append(listing_id)
        except HTTPException as exc:
            errors[listing_id] = exc.detail
    return BulkResult(updated=updated, errors=errors)


@router.patch("/{listing_id}", response_model=Listing)
def patch_listing(listing_id: str, body: ListingEdit, account: Account = Depends(current_account)):
    return edit_listing(owned(listing_id, account), body, account.id)


@router.patch("/{listing_id}/price", response_model=Listing)
def change_price(listing_id: str, body: PriceIn, account: Account = Depends(current_account)):
    listing = owned(listing_id, account)
    if listing.status == S.archived:
        raise HTTPException(409, "Архивное объявление сначала нужно восстановить")
    updated = repo.set_price(listing_id, body.price, account.id)
    from .favorites import on_price_change  # favorites imports this module

    on_price_change(listing, updated)
    return updated


@router.patch("/{listing_id}/status", response_model=Listing)
def patch_status(listing_id: str, body: StatusIn, account: Account = Depends(current_account)):
    return change_status(owned(listing_id, account), body.status, account.id)


# ---------- ADV-008: positions of a multi-listing ----------

def set_items(listing: Listing, items: list[ListingItem], actor_id: str) -> Listing:
    if listing.status == S.archived:
        raise HTTPException(409, "Архивное объявление сначала нужно восстановить")
    return repo.set_items(listing.id, items, actor_id)


def set_items_status(listing: Listing, ids: list[int], status: ItemStatus, actor_id: str) -> Listing:
    known = {i.id for i in listing.items}
    if not set(ids) <= known:
        raise HTTPException(404, "Позиция не найдена")
    out = listing
    for item_id in dict.fromkeys(ids):
        out = repo.set_item_status(listing.id, item_id, status.value, actor_id)
    return out


@router.put("/{listing_id}/items", response_model=Listing)
def put_items(listing_id: str, body: ItemsIn, account: Account = Depends(current_account)):
    """Replace the positions (a kept position is sent with its id)."""
    return set_items(owned(listing_id, account), body.items, account.id)


@router.patch("/{listing_id}/items/{item_id}", response_model=Listing)
def patch_item(listing_id: str, item_id: int, body: ItemStatusIn, account: Account = Depends(current_account)):
    return set_items_status(owned(listing_id, account), [item_id], body.status, account.id)


@router.post("/{listing_id}/items/status", response_model=Listing)
def post_items_status(listing_id: str, body: ItemsStatusIn, account: Account = Depends(current_account)):
    """Bulk: one status for several positions."""
    return set_items_status(owned(listing_id, account), body.ids, body.status, account.id)


@router.post("/{listing_id}/reserve/extend", response_model=Listing)
def post_extend(listing_id: str, account: Account = Depends(current_account)):
    return extend_reserve(owned(listing_id, account), account.id)


def confirm_relevant(listing: Listing, actor_id: str) -> Listing:
    """ADV-007: the seller says the listing is still relevant; reminders start counting again."""
    if listing.status != S.active:
        raise HTTPException(409, "Подтвердить можно только активное объявление")
    repo.confirm_listing(listing.id)
    repo.listing_event(listing.id, actor_id, "confirmed", {})
    return repo.listing_by_id(listing.id)


@router.post("/{listing_id}/confirm", response_model=Listing)
def post_confirm(listing_id: str, account: Account = Depends(current_account)):
    return confirm_relevant(owned(listing_id, account), account.id)


@router.post("/{listing_id}/copy", response_model=Listing, status_code=201)
def post_copy(listing_id: str, account: Account = Depends(current_account)):
    return copy_listing(owned(listing_id, account), account)


@router.post("/{listing_id}/report", response_model=ModerationCase, status_code=201)
def post_report(listing_id: str, body: moderation.ReportIn, account: Account = Depends(current_account)):
    return moderation.report(visible_listing(listing_id, account), account, body)


@router.post("/{listing_id}/appeal", response_model=ModerationCase, status_code=201)
def post_appeal(listing_id: str, body: moderation.AppealIn, account: Account = Depends(current_account)):
    return moderation.appeal(owned(listing_id, account), account, body)


class ModerationInfo(BaseModel):
    status: ListingStatus
    reasons: list[str]
    appeal_open: bool


@router.get("/{listing_id}/moderation", response_model=ModerationInfo)
def get_moderation(listing_id: str, account: Account = Depends(current_account)):
    """Why a listing is pending or rejected, for its owner."""
    listing = owned(listing_id, account)
    return ModerationInfo(status=listing.status, reasons=moderation.reasons_for(listing_id),
                          appeal_open=bool(repo.cases(listing_id=listing_id, kind="appeal", status="open")))


@router.get("/{listing_id}/history", response_model=list[ListingEvent])
def get_history(listing_id: str, account: Account = Depends(current_account)):
    owned(listing_id, account)
    return repo.events_of(listing_id)


# ---------- photos ----------

def attach_photo(listing: Listing, data: bytes, actor_id: str | None = None) -> Listing:
    """Shared by the API and the web form."""
    if len(listing.photos) >= settings.max_photos:
        raise HTTPException(400, f"Не больше {settings.max_photos} фото")
    try:
        key, thumb_key = media.save(listing.id, data)
    except media.PhotoError as exc:
        raise HTTPException(400, str(exc)) from exc
    h = photohash.dhash(data)
    result = repo.add_photo(listing.id, key, thumb_key, actor_id, phash=h)
    if h is not None:
        copied = sorted({lid for lid, owner, _st, other in repo.photo_hashes()
                         if lid != listing.id and owner != listing.owner_id and photohash.distance(h, other) <= photohash.COPY})
        reason = "Фото совпадает с фото в чужом объявлении"
        if copied and not any(reason in c.reasons for c in repo.cases(listing_id=listing.id, kind="auto", status="open")):
            # Someone else's photo: a moderator looks; the listing stays visible (shops share stock photos)
            repo.open_case(listing.id, "auto", [reason], text=", ".join(copied[:5]))
    return result


async def read_limited(upload: UploadFile) -> bytes:
    """Read at most max_photo_mb + 1 byte, so a huge upload is refused without filling memory."""
    limit = settings.max_photo_mb * 1024 * 1024
    data = await upload.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(400, f"Фото больше {settings.max_photo_mb} МБ")
    return data


@router.post("/{listing_id}/photos", response_model=Listing, status_code=201)
async def upload_photo(listing_id: str, file: UploadFile = File(...), account: Account = Depends(current_account)):
    listing = owned(listing_id, account)
    return attach_photo(listing, await read_limited(file), account.id)


@router.delete("/{listing_id}/photos/{photo_id}", response_model=Listing)
def delete_photo(listing_id: str, photo_id: int, account: Account = Depends(current_account)):
    owned(listing_id, account)
    keys = repo.remove_photo(listing_id, photo_id, account.id)
    if keys is None:
        raise HTTPException(404, "Фото не найдено")
    for key in keys:
        media.storage.delete(key)
    return repo.listing_by_id(listing_id)


# ---------- video: one short clip per listing ----------

async def read_video(upload: UploadFile) -> bytes:
    limit = settings.max_video_mb * 1024 * 1024
    data = await upload.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(400, f"Видео больше {settings.max_video_mb} МБ")
    return data


VIDEO_REVIEW = "Новое видео: посмотреть модератору"


def attach_video(listing: Listing, data: bytes, actor_id: str | None = None) -> Listing:
    """Shared by the API and the web form. A new clip replaces the old one."""
    try:
        key = media.save_video(listing.id, data)
    except media.PhotoError as exc:
        raise HTTPException(400, str(exc)) from exc
    old = repo.set_video(listing.id, key, actor_id)
    if old:
        media.storage.delete(old)
    # A video cannot be checked automatically like a photo: a moderator looks, the listing stays visible
    if not any(VIDEO_REVIEW in c.reasons for c in repo.cases(listing_id=listing.id, kind="auto", status="open")):
        repo.open_case(listing.id, "auto", [VIDEO_REVIEW])
    return repo.listing_by_id(listing.id)


def detach_video(listing: Listing, actor_id: str | None = None) -> Listing:
    old = repo.set_video(listing.id, None, actor_id)
    if old:
        media.storage.delete(old)
    return repo.listing_by_id(listing.id)


@router.post("/{listing_id}/video", response_model=Listing, status_code=201)
async def upload_video(listing_id: str, file: UploadFile = File(...), account: Account = Depends(current_account)):
    """Видео до max_video_sec секунд (MP4, MOV или WebM); геометка из файла стирается."""
    listing, data = owned(listing_id, account), await read_video(file)
    return await run_in_threadpool(attach_video, listing, data, account.id)  # ffmpeg takes seconds


@router.delete("/{listing_id}/video", response_model=Listing)
def delete_video(listing_id: str, account: Account = Depends(current_account)):
    return detach_video(owned(listing_id, account), account.id)


# ---------- real estate: mortgage, daily rental calendar (core/realty.py) ----------

class Calendar(BaseModel):
    daily: bool
    price: Decimal
    busy: list[date] = Field(default_factory=list)
    max_nights: int = realty.MAX_NIGHTS
    beds: int = 0


class BusyIn(BaseModel):
    days: list[date] = Field(default_factory=list, max_length=realty.CALENDAR_DAYS)


def _calendar(x: Listing) -> Calendar:
    from .chat import realty_beds
    return Calendar(daily=realty.is_daily(x), price=x.price, busy=realty.busy_days(x.id) if realty.is_daily(x) else [],
                    beds=realty_beds(x))


@router.get("/realty/mortgage")
def mortgage(price: Decimal = Query(..., gt=0, le=Decimal("1e12")), down: Decimal = Query(Decimal(0), ge=0),
             rate: Decimal = Query(..., ge=0, le=60), years: int = Query(..., ge=1, le=35)):
    """Monthly payment (annuity), overpayment and the income a bank will likely ask for; presets for the form."""
    try:
        return {**realty.payment(price, down, rate, years), "presets": realty.MORTGAGE_PRESETS}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@router.get("/realty/presets")
def mortgage_presets():
    return realty.MORTGAGE_PRESETS


@router.get("/{listing_id}/calendar", response_model=Calendar)
def calendar(listing_id: str, account: Account | None = Depends(optional_account)):
    """Daily rental: nights taken from today on (a year ahead); anyone can see them, no names."""
    return _calendar(visible_listing(listing_id, account))  # a draft's calendar is the owner's only


@router.put("/{listing_id}/calendar", response_model=Calendar)
def set_calendar(listing_id: str, body: BusyIn, account: Account = Depends(current_account)):
    """The owner marks taken nights; the list replaces what was marked from today on."""
    x = owned(listing_id, account)
    if not realty.is_daily(x):
        raise HTTPException(409, "Календарь есть только у посуточной аренды")
    realty.set_busy(x.id, body.days)
    return _calendar(x)


# ---------- «Описание по фото» ----------

describe_limiter = RateLimiter(30, 3600, name="describe")  # per account: the vision model costs money, the local draft CPU


def describe(data: bytes, account: Account) -> describe_mod.Draft:
    describe_limiter.hit(account.id)
    try:
        return describe_mod.draft_from_photo(data)
    except media.PhotoError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/describe-photo", response_model=describe_mod.Draft)
async def describe_photo(file: UploadFile = File(...), account: Account = Depends(current_account)):
    """Черновик заголовка, категории и описания по первому фото. Ничего не публикует."""
    data = await read_limited(file)
    return await run_in_threadpool(describe, data, account)  # the vision call waits on the network
