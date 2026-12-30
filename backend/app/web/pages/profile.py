"""Own profile, own shop, data export and account removal."""
from __future__ import annotations

import logging
from urllib.parse import quote

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from pydantic import ValidationError

from ...core import channels, privacy, repo
from ...core.config import settings
from ...core.models import ListingStatus
from ...modules import auth, trust
from ...modules import listings as lst
from ...modules import payments as pay
from ..ui import COOKIE, need_user, render, user_of

router = APIRouter(include_in_schema=False)


log = logging.getLogger("sauda.web")


@router.get("/profile/export")
def profile_export(request: Request):
    user = user_of(request)
    if not user:
        return RedirectResponse("/login?next=/profile", status_code=303)
    body = privacy.export_zip(user.id)
    repo.audit(user.id, "account.export", "account", user.id)
    if user.email_verified:
        try:
            channels.email.send(user.email, f"Выгрузка данных {settings.app_name}",
                                "Вы скачали архив со своими данными. Если это были не вы, завершите чужие сеансы "
                                "в разделе «Безопасность».")
        except Exception:  # noqa: BLE001 - the download itself must not fail
            log.warning("export notice failed for %s", user.id)
    return Response(body, media_type="application/zip",
                    headers={"Content-Disposition": 'attachment; filename="sauda-my-data.zip"'})


@router.post("/profile/deactivate")
def profile_deactivate(request: Request):
    """Hide my listings and pause my searches until I sign in again (ТЗ 16)."""
    user = user_of(request)
    if not user:
        return RedirectResponse("/login?next=/profile", status_code=303)
    privacy.deactivate(user.id)
    repo.audit(user.id, "account.deactivate", "account", user.id)
    resp = RedirectResponse("/?paused=1", status_code=303)
    resp.delete_cookie(COOKIE)
    return resp


@router.post("/profile/delete")
def profile_delete(request: Request, confirm: str = Form(""), code: str = Form("")):
    """Deletion needs the confirm word and a fresh SMS code (extra identity check), then waits 30 days."""
    user = user_of(request)
    if not user:
        return RedirectResponse("/login?next=/profile", status_code=303)
    if not code:
        if confirm.strip().upper() not in ("УДАЛИТЬ", "ЖОЮ"):
            return RedirectResponse("/profile?erase=confirm#privacy", status_code=303)
        try:
            auth.start(auth.StartIn(phone=user.phone), request)
        except HTTPException as exc:
            return RedirectResponse(f"/profile?erase=confirm&err={quote(str(exc.detail))}#privacy", status_code=303)
        return RedirectResponse("/profile?erase=code#privacy", status_code=303)
    if not repo.check_sms_code(user.phone, code.strip()):
        return RedirectResponse(f"/profile?erase=code&err={quote('Неверный или просроченный код')}#privacy",
                                status_code=303)
    privacy.deactivate(user.id, erase_later=True)
    repo.audit(user.id, "account.erase_scheduled", "account", user.id)
    resp = RedirectResponse("/?bye=1", status_code=303)
    resp.delete_cookie(COOKIE)
    return resp


@router.get("/profile", response_class=HTMLResponse)
def profile_page(request: Request):
    user = user_of(request)
    if not user:
        return RedirectResponse("/login?next=/profile", status_code=303)
    mine = repo.listings_of(user.id)
    counts = {s.value: 0 for s in lst.STATUS_NAMES}
    for x in mine:
        counts[x.status.value] += 1
    tab = request.query_params.get("tab", "active")
    if tab not in counts:
        tab = "active"
    shown = [x for x in mine if x.status.value == tab]
    from ...modules import identity, shops

    return render(request, "profile.html", mine=shown, counts=counts, tab=tab,
                  business_reqs=trust.business_requests(account_id=user.id), shop=shops.shop(user.id),
                  shop_limit=settings.shop_daily_publications, base_limit=settings.daily_publications,
                  shop_price=pay.price_of("shop_month"), identity_at=identity.verified_at(user.id),
                  identity_checks=identity.checks(user.id), identity_dev=settings.environment == "development")


@router.post("/profile/bulk")
async def profile_bulk(request: Request):
    """Mass status change for the ticked listings (concept 3.2)."""
    user = user_of(request)
    if not user:
        return RedirectResponse("/login?next=/profile", status_code=303)
    form = await request.form()
    ids = [str(v) for v in form.getlist("ids")][:100]
    tab = str(form.get("tab", "active"))
    try:
        status = ListingStatus(str(form.get("status", "")))
    except ValueError:
        return RedirectResponse(f"/profile?tab={quote(tab)}", status_code=303)
    done = failed = 0
    for listing_id in dict.fromkeys(ids):
        try:
            lst.change_status(lst.owned(listing_id, user), status, user.id)
            done += 1
        except HTTPException:
            failed += 1
    return RedirectResponse(f"/profile?tab={quote(tab)}&bulk={done}&failed={failed}", status_code=303)


@router.post("/profile", response_class=HTMLResponse)
def profile_save(request: Request, name: str = Form(""), city: str = Form(""), hide_since: str = Form(""),
                 hide_sales: str = Form(""), seller_type: str = Form("")):
    user = user_of(request)
    if not user:
        return RedirectResponse("/login?next=/profile", status_code=303)
    extra = {"city": city} if city in repo.CITIES else {}
    if seller_type in ("private", "business"):
        extra["seller_type"] = seller_type
    repo.update_account(user.id, name=name.strip()[:60], hide_since=hide_since == "on", hide_sales=hide_sales == "on",
                        **extra)
    return RedirectResponse("/profile?saved=1", status_code=303)


@router.post("/profile/business")
def profile_business(request: Request, company: str = Form(""), bin: str = Form(""), text: str = Form("")):
    """ID-003: ask a staff member to confirm the business."""
    user = user_of(request)
    if not user:
        return RedirectResponse("/login?next=/profile", status_code=303)
    try:
        trust.request_business(user, trust.BusinessIn(company=company, bin=bin, text=text))
    except ValidationError:
        return RedirectResponse(f"/profile?berr={quote('Проверьте название и БИН: 12 цифр')}#business", status_code=303)
    except HTTPException as exc:
        return RedirectResponse(f"/profile?berr={quote(str(exc.detail))}#business", status_code=303)
    return RedirectResponse("/profile?bsent=1#business", status_code=303)


@router.post("/profile/shop")
def profile_shop(request: Request, name: str = Form(""), about: str = Form(""), hours: str = Form("")):
    from ...modules import shops

    user = need_user(request, "/profile")
    if isinstance(user, RedirectResponse):
        return user
    try:
        shops.save(user, shops.ShopIn(name=name[:80], about=about[:1500], hours=hours[:80]))
    except (HTTPException, ValidationError) as exc:
        detail = exc.detail if isinstance(exc, HTTPException) else "Проверьте поля"
        return RedirectResponse(f"/profile?serr={quote(str(detail))}#shop", status_code=303)
    return RedirectResponse("/profile?sdone=1#shop", status_code=303)


@router.get("/profile/shop/stats.csv")
def profile_shop_csv(request: Request):
    from ...modules import shops

    user = need_user(request, "/profile")
    if isinstance(user, RedirectResponse):
        return user
    try:
        body = shops.stats_csv(user)
    except HTTPException as exc:
        return RedirectResponse(f"/profile?serr={quote(str(exc.detail))}#shop", status_code=303)
    return Response("\ufeff" + body, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="sauda-stats.csv"'})
