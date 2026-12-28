"""Favorites and viewing history."""
from __future__ import annotations

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from ...core import repo
from ...modules import favorites as fav_mod
from ..ui import need_user, render, user_of

router = APIRouter(include_in_schema=False)


# The hearts call these with fetch; without JavaScript the forms post and come back.

@router.post("/favorites/merge")
def favorite_merge(request: Request, ids: str = Form("")):
    """Hearts a guest left on this device join the account once they sign in (USER-001)."""
    user = user_of(request)
    if not user:
        return JSONResponse({"login": "/login?next=/favorites"}, status_code=401)
    added = fav_mod.merge(user, ids.split(",")[: fav_mod.MERGE_MAX])
    return JSONResponse({"added": added, "ids": sorted(repo.favorite_ids(user.id))})


@router.get("/favorites/cards", response_class=HTMLResponse)
def favorite_cards(request: Request, ids: str = ""):
    """Cards for a guest's hearts: the guest page asks for them, since the list lives only in the browser."""
    items = []
    for lid in dict.fromkeys(ids.split(",")[: fav_mod.MERGE_MAX]):
        found = repo.listing_by_id(lid.strip()) if lid.strip() else None
        if found and found.status in fav_mod.SAVABLE:
            items.append(found)
    return render(request, "partials/fav_cards.html", items=items)


@router.post("/favorites/{listing_id}")
def favorite_toggle(request: Request, listing_id: str, what: str = Form("fav")):
    user = user_of(request)
    if not user:
        return JSONResponse({"login": f"/login?next=/listing/{listing_id}"}, status_code=401)
    fav, watch = repo.favorite_state(user.id, listing_id)
    try:
        if what == "watch":
            fav_mod.save(listing_id, user, fav_mod.FavoriteIn(watch=not watch))
            fav, watch = True, not watch
        elif fav:
            repo.remove_favorite(user.id, listing_id)
            fav, watch = False, False
        else:
            fav_mod.save(listing_id, user, fav_mod.FavoriteIn())
            fav = True
    except HTTPException as exc:
        return JSONResponse({"error": exc.detail}, status_code=exc.status_code)
    if request.headers.get("x-requested-with") == "fetch":
        return JSONResponse({"fav": fav, "watch": watch})
    return RedirectResponse(f"/listing/{listing_id}", status_code=303)


@router.get("/favorites", response_class=HTMLResponse)
def favorites_page(request: Request):
    user = user_of(request)
    if not user:  # a guest's hearts are kept in the browser; app.js fills the page from /favorites/cards
        return render(request, "favorites.html", favorites=[], guest=True)
    return render(request, "favorites.html", favorites=repo.favorites_of(user.id))


@router.get("/history", response_class=HTMLResponse)
def history_page(request: Request):
    user = need_user(request, "/history")
    if isinstance(user, RedirectResponse):
        return user
    return render(request, "history.html", items=repo.view_history(user.id))


@router.post("/history/clear")
def history_clear(request: Request):
    user = need_user(request, "/history")
    if isinstance(user, RedirectResponse):
        return user
    repo.forget_views(user.id)
    return RedirectResponse("/history", status_code=303)


@router.post("/history/{listing_id}/remove")
def history_remove(request: Request, listing_id: str):
    user = need_user(request, "/history")
    if isinstance(user, RedirectResponse):
        return user
    repo.forget_views(user.id, listing_id)
    return RedirectResponse("/history", status_code=303)
