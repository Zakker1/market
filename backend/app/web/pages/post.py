"""Posting a listing."""
from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import ValidationError
from starlette.datastructures import UploadFile  # request.form() returns the Starlette class

from ...core import i18n, repo
from ...core.config import settings
from ...modules import listings as lst
from ...modules.listings import ListingIn, attach_photo, create_listing, read_limited
from ..ui import need_user, parse_decimal, render, user_of

router = APIRouter(include_in_schema=False)


@router.get("/post", response_class=HTMLResponse)
def post_form(request: Request):
    if not user_of(request):
        return RedirectResponse("/login?next=/post", status_code=303)
    return render(request, "post.html", errors=[], form={}, attr_map=_attr_map())


def _attr_map() -> dict[str, list]:
    """Characteristics per category for the post form: [[name, options or null], ...], translated labels."""
    out = {}
    for c in repo.categories():
        names, options = lst.category_attributes(c.slug)
        out[c.slug] = [[n, i18n.gettext(n), options.get(n), [i18n.gettext(o) for o in options.get(n, [])]]
                       for n in names]
    return out


def parse_positions(text: str) -> list[dict]:
    """ADV-008 from the post form: one position per line, «название — цена» (the price is optional)."""
    import re as _re

    out = []
    for line in (text or "").splitlines()[: lst.MAX_ITEMS]:
        line = line.strip(" -•\t")
        if not line:
            continue
        m = _re.match(r"^(.*?)\s*[—–-]\s*([\d\s]{1,12})\s*(?:₸|тг|тенге)?$", line)
        title, price = (m.group(1), int(m.group(2).replace(" ", ""))) if m and m.group(1) else (line, None)
        out.append({"title": title[:120], "price": price})
    return out


@router.post("/post", response_class=HTMLResponse)
async def post_submit(request: Request):
    user = user_of(request)
    if not user:
        return RedirectResponse("/login?next=/post", status_code=303)
    raw = await request.form()
    files = [f for f in raw.getlist("photos") if isinstance(f, UploadFile) and f.filename]
    form = {k: v for k, v in raw.items() if isinstance(v, str)}
    attrs = {k[5:]: v for k, v in form.items() if k.startswith("attr.") and v.strip()}
    if len(files) > settings.max_photos:
        return render(request, "post.html", errors=[f"Не больше {settings.max_photos} фото"], form=form,
                      attr_map=_attr_map(), form_attrs=attrs)
    try:
        data = ListingIn(
            direction=form.get("direction", "sale"), title=form.get("title", ""),
            description=form.get("description", ""), category=form.get("category", ""),
            price=parse_decimal(form.get("price")) or 0, quantity=int(form.get("quantity") or 1),
            condition=form.get("condition", "used"), city=form.get("city", ""),
            district=form.get("district") or None, exchange_for=form.get("exchange_for") or None,
            items=parse_positions(form.get("positions", "")), attributes=attrs, draft=form.get("draft") == "1",
            delivery=form.get("delivery") == "1",
        )
        listing = create_listing(data, user.name or "Пользователь", user.id, user)
    except (ValidationError, ValueError) as exc:
        return render(request, "post.html", errors=[str(exc).splitlines()[0]], form=form, attr_map=_attr_map(), form_attrs=attrs)
    except HTTPException as exc:
        return render(request, "post.html", errors=[exc.detail], form=form, attr_map=_attr_map(), form_attrs=attrs)
    # The listing is already saved; a bad photo is skipped and reported instead of losing the whole form.
    skipped = 0
    for f in files:
        try:
            listing = attach_photo(listing, await read_limited(f))
        except HTTPException:
            skipped += 1
    video = raw.get("video")
    if isinstance(video, UploadFile) and video.filename:
        try:
            listing = await run_in_threadpool(lst.attach_video, listing, await lst.read_video(video), user.id)
        except HTTPException:
            skipped += 1
    suffix = f"&skipped={skipped}" if skipped else ""
    if data.draft:
        return RedirectResponse(f"/listing/{listing.id}?draft=1{suffix}", status_code=303)
    return RedirectResponse(f"/listing/{listing.id}?new=1{suffix}", status_code=303)


# ---------- editing ----------

def _positions_text(listing) -> str:
    return "\n".join(f"{i.title} — {int(i.price)}" if i.price is not None else i.title for i in listing.items)


def _edit_page(request: Request, listing, form: dict, attrs: dict, errors: list[str]):
    return render(request, "post.html", editing=listing, form=form, form_attrs=attrs, errors=errors, attr_map=_attr_map())


@router.get("/listing/{listing_id}/edit", response_class=HTMLResponse)
def edit_form(request: Request, listing_id: str):
    user = need_user(request, f"/listing/{listing_id}/edit")
    if isinstance(user, RedirectResponse):
        return user
    x = lst.owned(listing_id, user)
    if x.status.value == "archived":
        return RedirectResponse(f"/listing/{x.id}?err={quote('Архивное объявление сначала нужно восстановить')}", status_code=303)
    form = {"direction": x.direction.value, "title": x.title, "description": x.description, "category": x.category,
            "price": str(int(x.price)), "quantity": x.quantity, "condition": x.condition.value, "city": x.city,
            "district": x.district or "", "exchange_for": x.exchange_for or "", "delivery": "1" if x.delivery else "",
            "positions": _positions_text(x)}
    return _edit_page(request, x, form, x.attributes, [])


@router.post("/listing/{listing_id}/edit", response_class=HTMLResponse)
async def edit_submit(request: Request, listing_id: str):
    """The posting form with the listing's values. A changed text is moderated again (concept 3.4); the price goes
    through the price history, as from the listing page."""
    user = need_user(request, f"/listing/{listing_id}/edit")
    if isinstance(user, RedirectResponse):
        return user
    x = lst.owned(listing_id, user)
    raw = await request.form()
    form = {k: v for k, v in raw.items() if isinstance(v, str)}
    attrs = {k[5:]: v for k, v in form.items() if k.startswith("attr.") and v.strip()}
    drop = {int(v) for v in raw.getlist("drop_photo") if isinstance(v, str) and v.isdigit()}
    files = [f for f in raw.getlist("photos") if isinstance(f, UploadFile) and f.filename]
    try:
        if len([p for p in x.photos if p.id not in drop]) + len(files) > settings.max_photos:
            raise HTTPException(400, f"Не больше {settings.max_photos} фото")
        price = parse_decimal(form.get("price") or "0")
        if price is None or price < 0:
            raise HTTPException(400, "Проверьте цену")
        body = lst.ListingEdit(
            title=form.get("title", ""), description=form.get("description", ""), category=form.get("category", ""),
            quantity=int(form.get("quantity") or 1), condition=form.get("condition", "used"), city=form.get("city", ""),
            district=form.get("district") or None, attributes=attrs, delivery=form.get("delivery") == "1",
            **({"exchange_for": form.get("exchange_for") or None} if x.direction.value == "exchange" else {}))
        new_price = lst.PriceIn(price=price)
        await run_in_threadpool(lst.edit_listing, x, body, user.id)
        if new_price.price != x.price:
            await run_in_threadpool(lst.change_price, x.id, new_price, user)
        if (form.get("positions") or "").strip().splitlines() != _positions_text(x).splitlines():
            old: dict[str, list] = {}
            for i in x.items:
                old.setdefault(i.title, []).append(i)
            items = []
            for p in parse_positions(form.get("positions", "")):  # a position that kept its name keeps its status
                was = old.get(p["title"]) and old[p["title"]].pop(0)
                items.append({**p, **({"id": was.id, "status": was.status} if was else {})})
            await run_in_threadpool(lst.set_items, x, lst.ItemsIn(items=items).items, user.id)
    except (ValidationError, ValueError):
        return _edit_page(request, x, form, attrs, ["Проверьте поля: название от 3 символов, количество и цена числами"])
    except HTTPException as exc:
        return _edit_page(request, x, form, attrs, [exc.detail])
    for photo_id in drop & {p.id for p in x.photos}:
        await run_in_threadpool(lst.delete_photo, x.id, photo_id, user)
    skipped = 0
    for f in files:
        try:
            attach_photo(repo.listing_by_id(x.id), await read_limited(f), user.id)
        except HTTPException:
            skipped += 1
    return RedirectResponse(f"/listing/{x.id}?edited=1{f'&skipped={skipped}' if skipped else ''}", status_code=303)


@router.post("/post/describe")
async def post_describe(request: Request):
    """«Описание по фото» on the posting form: a draft the person checks; nothing is saved."""
    user = user_of(request)
    if not user:
        return JSONResponse({"detail": "Войдите, чтобы подать объявление"}, status_code=401)
    raw = await request.form()
    f = raw.get("photo")
    if not isinstance(f, UploadFile) or not f.filename:
        return JSONResponse({"detail": "Сначала добавьте фото"}, status_code=400)
    try:
        draft = await run_in_threadpool(lst.describe, await read_limited(f), user)
    except HTTPException as exc:
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
    return JSONResponse(draft.model_dump())
