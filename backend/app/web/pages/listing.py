"""Listing page and what its owner or a visitor does with it."""
from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import ValidationError
from starlette.datastructures import UploadFile  # request.form() returns the Starlette class

from ...core import i18n, repo
from ...core.config import settings
from ...core.models import ItemStatus, ListingStatus
from ...modules import bot
from ...modules import chat as ch
from ...modules import listings as lst
from ...modules import moderation as mod
from ...modules import orders as ords
from ...modules import payments as pay
from ...modules import reputation as rep
from ...modules.search import search_briefs
from ..ui import need_user, parse_decimal, render, templates, user_of

router = APIRouter(include_in_schema=False)


@router.get("/listing/{listing_id}", response_class=HTMLResponse)
def listing_page(request: Request, listing_id: str):
    user = user_of(request)
    listing = lst.visible_listing(listing_id, user)  # 404 for someone else's draft
    is_owner = bool(user and listing.owner_id == user.id)
    # «Похожие»: the same subcategory first, then the rest of its section; five in a row on a computer
    path_ = repo.category_path(listing.category)
    similar = [x for x in search_briefs(category=listing.category) if x.id != listing.id][:10]
    if len(similar) < 10 and path_ and path_[0].slug != listing.category:
        seen_ids = {x.id for x in similar} | {listing.id}
        similar += [x for x in search_briefs(category=path_[0].slug) if x.id not in seen_ids][:10 - len(similar)]
    similar = repo.hydrate(similar[:10])
    moderation_info = None
    if is_owner and listing.status.value in ("pending", "rejected"):
        moderation_info = {
            "reasons": mod.reasons_for(listing.id),
            "appeal_open": bool(repo.cases(listing_id=listing.id, kind="appeal", status="open")),
        }
    can_report = bool(user and not is_owner and listing.status.value in ("active", "reserved"))
    watching = bool(user and repo.favorite_state(user.id, listing.id)[1])
    rep.record_view(listing, request, user)
    price_note = None if is_owner or listing.status.value not in ("active", "reserved") else bot.price_note(listing)
    market = bot.price_market(listing)
    from ...core import translate

    ui = i18n.pick(request.cookies.get(i18n.COOKIE), request.headers.get("accept-language"))
    translate_to = (ui if translate.language_of(f"{listing.title} {listing.description}") != ui else None) \
        if translate.configured() else None
    seller = rep.profile(listing.owner_id) if listing.owner_id else None
    deal_id, reviewed = rep.deal_for(listing.id, user.id) if user and not is_owner else (None, False)
    can_confirm = False  # a chat confirmation no longer gives a review: only the receipt code does
    from ...core import vin as vin_mod

    return render(request, "listing.html", listing=listing, similar=similar, is_owner=is_owner, price_note=price_note, market=market,
                  translate_to=translate_to, vin_report=settings.vin_report_url,
                  vin=vin_mod.decode(listing.attributes.get("VIN"), listing.attributes),
                  history=repo.events_of(listing.id)[-12:][::-1] if is_owner else [],
                  moderation=moderation_info, can_report=can_report, report_reasons=mod.REPORT_REASONS,
                  category=repo.category_by_slug(listing.category), watching=watching,
                  fav_count=repo.favorites_count(listing.id) if is_owner else 0,
                  stats=rep.stats(listing.id) if is_owner else None, seller=seller, deal_id=deal_id,
                  reviewed=reviewed, can_confirm=can_confirm, cmp_candidates=_compare_candidates(listing),
                  order=ords.current_for(listing.id, user) if user else None,
                  can_buy=ords.can_buy(listing), no_return=ords.no_return(listing.category),
                  close_plan=(close_plan := pay.closing_plan(listing) if is_owner else None),
                  close_price=pay.price_of(close_plan) if close_plan else 0, realty=_realty_view(listing))


def _realty_view(listing) -> dict | None:
    """Mortgage calculator for real estate on sale, the calendar for daily rentals (core/realty.py)."""
    from ...core import realty

    if realty.mortgage_ok(listing):
        return {"kind": "mortgage", "presets": realty.MORTGAGE_PRESETS}
    if realty.is_daily(listing):
        return {"kind": "daily", "busy": [d.isoformat() for d in realty.busy_days(listing.id)],
                "beds": ch.realty_beds(listing), "max_nights": realty.MAX_NIGHTS}
    return None


@router.post("/listing/{listing_id}/booking")
def listing_booking(request: Request, listing_id: str, check_in: str = Form(""), check_out: str = Form(""),
                    guests: str = Form("1"), text: str = Form("")):
    from ...core import realty

    user = need_user(request, f"/listing/{listing_id}")
    if isinstance(user, RedirectResponse):
        return user
    try:
        conv = ch.booking(listing_id, user, realty.parse_day(check_in), realty.parse_day(check_out),
                          int(guests) if guests.strip().isdigit() else 0, text[:500])
    except HTTPException as exc:
        return RedirectResponse(f"/listing/{listing_id}?err={quote(str(exc.detail))}#stay", status_code=303)
    return RedirectResponse(f"/chats/{conv.id}", status_code=303)


@router.post("/listing/{listing_id}/calendar")
def listing_calendar(request: Request, listing_id: str, days: str = Form("")):
    """The owner's calendar: the taken nights as a comma-separated list of dates."""
    from ...core import realty

    user = need_user(request, f"/listing/{listing_id}")
    if isinstance(user, RedirectResponse):
        return user
    x = lst.owned(listing_id, user)
    if not realty.is_daily(x):
        return RedirectResponse(f"/listing/{listing_id}", status_code=303)
    picked = [d for d in (realty.parse_day(v) for v in days.split(",")[: realty.CALENDAR_DAYS]) if d]
    realty.set_busy(x.id, picked)
    return RedirectResponse(f"/listing/{listing_id}?done=calendar#stay", status_code=303)


def _compare_candidates(listing) -> list:
    """What the compare picker offers: the same subcategory first, then the rest of its section."""
    path = repo.category_path(listing.category)
    section = path[0].slug if path else listing.category
    pool = [x for x in search_briefs(category=section) if x.id != listing.id]
    pool.sort(key=lambda x: x.category != listing.category)  # stable: newest first inside each group
    return repo.hydrate(pool[:60])


@router.post("/listing/{listing_id}/report")
def listing_report(request: Request, listing_id: str, reason: str = Form(...), text: str = Form("")):
    user = user_of(request)
    if not user:
        return RedirectResponse(f"/login?next=/listing/{listing_id}", status_code=303)
    try:
        mod.report(lst.visible_listing(listing_id, user), user, mod.ReportIn(reason=reason, text=text[:1000]))
    except HTTPException as exc:
        if exc.status_code == 404:
            raise
        return RedirectResponse(f"/listing/{listing_id}?err={quote(str(exc.detail))}", status_code=303)
    return RedirectResponse(f"/listing/{listing_id}?reported=1", status_code=303)


@router.post("/listing/{listing_id}/appeal")
def listing_appeal(request: Request, listing_id: str, text: str = Form("")):
    user = user_of(request)
    if not user:
        return RedirectResponse(f"/login?next=/listing/{listing_id}", status_code=303)
    try:
        body = mod.AppealIn(text=text.strip()[:2000])
    except ValidationError:
        return RedirectResponse(f"/listing/{listing_id}?err={quote('Опишите ситуацию: минимум 10 символов')}",
                                status_code=303)
    try:
        mod.appeal(lst.owned(listing_id, user), user, body)
    except HTTPException as exc:
        if exc.status_code in (403, 404):
            raise
        return RedirectResponse(f"/listing/{listing_id}?err={quote(str(exc.detail))}", status_code=303)
    return RedirectResponse(f"/listing/{listing_id}?appealed=1", status_code=303)


# Buttons on the owner's listing page: action name -> target status (None: special action).
OWNER_ACTIONS = {
    "publish": ListingStatus.active, "activate": ListingStatus.active, "restore": ListingStatus.active,
    "reserve": ListingStatus.reserved, "sold": ListingStatus.sold, "archive": ListingStatus.archived,
    "extend": None, "copy": None, "confirm": None,
}


@router.post("/listing/{listing_id}/action")
def listing_action(request: Request, listing_id: str, action: str = Form(...)):
    user = user_of(request)
    if not user:
        return RedirectResponse(f"/login?next=/listing/{listing_id}", status_code=303)
    if action not in OWNER_ACTIONS:
        raise HTTPException(400)
    try:
        listing = lst.owned(listing_id, user)
        if action == "copy":
            copy = lst.copy_listing(listing, user)
            return RedirectResponse(f"/listing/{copy.id}?copied=1", status_code=303)
        if action == "extend":
            lst.extend_reserve(listing, user.id)
        elif action == "confirm":
            lst.confirm_relevant(listing, user.id)
        else:
            lst.change_status(listing, OWNER_ACTIONS[action], user.id)
    except HTTPException as exc:
        if exc.status_code in (403, 404):
            raise
        return RedirectResponse(f"/listing/{listing_id}?err={quote(str(exc.detail))}", status_code=303)
    return RedirectResponse(f"/listing/{listing_id}?done={action}", status_code=303)


@router.post("/listing/{listing_id}/close")
def listing_close_pay(request: Request, listing_id: str, key: str = Form(...)):
    """Pay the closing fee (ТЗ 12); the listing goes to the archive once the provider confirms the payment."""
    user = user_of(request)
    if not user:
        return RedirectResponse(f"/login?next=/listing/{listing_id}", status_code=303)
    try:
        listing = lst.owned(listing_id, user)
        plan = pay.closing_plan(listing)
        if plan is None:
            lst.change_status(listing, ListingStatus.archived, user.id)
            return RedirectResponse(f"/listing/{listing_id}?done=archive", status_code=303)
        out = pay.create(user, plan, key[:64], listing_id)
    except HTTPException as exc:
        if exc.status_code in (403, 404):
            raise
        return RedirectResponse(f"/listing/{listing_id}?err={quote(str(exc.detail))}", status_code=303)
    return RedirectResponse(out.checkout_url or f"/listing/{listing_id}", status_code=303)


ITEM_STATUS_NAMES = {"available": "В наличии", "reserved": "Зарезервировано", "sold": "Продано"}
templates.env.globals["item_status_names"] = ITEM_STATUS_NAMES


@router.post("/listing/{listing_id}/items")
async def listing_items_status(request: Request, listing_id: str):
    user = need_user(request, f"/listing/{listing_id}")
    if isinstance(user, RedirectResponse):
        return user
    form = await request.form()
    try:
        ids = [int(x) for x in form.getlist("ids")]
        status = ItemStatus(str(form.get("status", "")))
        if ids:
            lst.set_items_status(lst.owned(listing_id, user), ids, status, user.id)
    except ValueError:
        pass
    except HTTPException as exc:
        return RedirectResponse(f"/listing/{listing_id}?err={quote(str(exc.detail))}#positions", status_code=303)
    return RedirectResponse(f"/listing/{listing_id}#positions", status_code=303)


@router.post("/listing/{listing_id}/price")
def listing_price(request: Request, listing_id: str, price: str = Form("")):
    user = need_user(request, f"/listing/{listing_id}")
    if isinstance(user, RedirectResponse):
        return user
    value = parse_decimal(price)
    if value is None or value < 0:
        return RedirectResponse(f"/listing/{listing_id}?err={quote('Укажите цену')}", status_code=303)
    try:
        lst.change_price(listing_id, lst.PriceIn(price=value), user)
    except (HTTPException, ValidationError) as exc:
        detail = exc.detail if isinstance(exc, HTTPException) else "Проверьте цену"
        return RedirectResponse(f"/listing/{listing_id}?err={quote(str(detail))}", status_code=303)
    return RedirectResponse(f"/listing/{listing_id}?done=price", status_code=303)


@router.post("/listing/{listing_id}/video")
async def listing_video(request: Request, listing_id: str):
    """Add, replace or remove the listing's clip (owner only)."""
    user = need_user(request, f"/listing/{listing_id}")
    if isinstance(user, RedirectResponse):
        return user
    raw = await request.form()
    try:
        listing = lst.owned(listing_id, user)
        f = raw.get("video")
        if raw.get("remove") == "1":
            lst.detach_video(listing, user.id)
        elif isinstance(f, UploadFile) and f.filename:
            await run_in_threadpool(lst.attach_video, listing, await lst.read_video(f), user.id)
        else:
            raise HTTPException(400, "Выберите видео")
    except HTTPException as exc:
        return RedirectResponse(f"/listing/{listing_id}?err={quote(str(exc.detail))}#video", status_code=303)
    return RedirectResponse(f"/listing/{listing_id}?done=video#video", status_code=303)


@router.post("/listing/{listing_id}/deal")
def listing_deal(request: Request, listing_id: str):
    user = need_user(request, f"/listing/{listing_id}")
    if isinstance(user, RedirectResponse):
        return user
    try:
        rep.confirm_purchase(listing_id, user)
    except HTTPException as exc:
        return RedirectResponse(f"/listing/{listing_id}?err={quote(str(exc.detail))}", status_code=303)
    return RedirectResponse(f"/listing/{listing_id}?done=deal#review", status_code=303)


@router.post("/listing/{listing_id}/review")
def listing_review(request: Request, listing_id: str, rating: int = Form(...), text: str = Form("")):
    user = need_user(request, f"/listing/{listing_id}")
    if isinstance(user, RedirectResponse):
        return user
    try:
        rep.write_review(listing_id, user, rep.ReviewIn(rating=rating, text=text[:1000]))
    except (HTTPException, ValidationError) as exc:
        detail = exc.detail if isinstance(exc, HTTPException) else "Оценка от 1 до 5"
        return RedirectResponse(f"/listing/{listing_id}?err={quote(str(detail))}", status_code=303)
    return RedirectResponse(f"/listing/{listing_id}?done=review", status_code=303)
