"""Posting a listing."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import ValidationError
from starlette.datastructures import UploadFile  # request.form() returns the Starlette class

from ...core import i18n, repo
from ...core.config import settings
from ...modules import listings as lst
from ...modules.listings import ListingIn, attach_photo, create_listing, read_limited
from ..ui import parse_decimal, render, user_of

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
