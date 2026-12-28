"""Public profile, following, replies to reviews."""
from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import ValidationError

from ...modules import reputation as rep
from ..ui import need_user, render, user_of

router = APIRouter(include_in_schema=False)


@router.get("/user/{account_id}", response_class=HTMLResponse)
def user_page(request: Request, account_id: str, q: str = ""):
    from ...modules import shops

    p = rep.profile(account_id)
    user = user_of(request)
    shop = shops.shop(account_id) if p.seller_type == "business" else None
    active = p.active
    if q.strip():  # search within the shop
        from ...core import search_index

        active = search_index.match(active, q)
    return render(request, "user.html", p=p, negative=rep.NEGATIVE, shop=shop, active=active, q=q,
                  following=bool(user and shop and shops.is_following(user.id, account_id)))


@router.get("/shop/{account_id}")
def shop_alias(account_id: str):
    return RedirectResponse(f"/user/{account_id}", status_code=301)


@router.post("/user/{account_id}/follow")
def user_follow(request: Request, account_id: str, on: str = Form("1")):
    from ...modules import shops

    user = need_user(request, f"/user/{account_id}")
    if isinstance(user, RedirectResponse):
        return user
    try:
        shops.follow(user, account_id, on == "1")
    except HTTPException as exc:
        return RedirectResponse(f"/user/{account_id}?err={quote(str(exc.detail))}", status_code=303)
    return RedirectResponse(f"/user/{account_id}", status_code=303)


@router.post("/reviews/{review_id}/reply")
def review_reply(request: Request, review_id: int, text: str = Form("")):
    user = need_user(request, "/profile")
    if isinstance(user, RedirectResponse):
        return user
    try:
        rep.reply(review_id, user, rep.ReplyIn(text=text[:1000]))
    except (HTTPException, ValidationError):
        return RedirectResponse(f"/user/{user.id}?err={quote('Ответ не сохранён')}", status_code=303)
    return RedirectResponse(f"/user/{user.id}#reviews", status_code=303)
