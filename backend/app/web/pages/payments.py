"""Paid access, receipts, the test checkout."""
from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from ...core import repo
from ...core.config import settings
from ...modules import orders as ords
from ...modules import payments as pay
from ..ui import need_user, render, user_of

router = APIRouter(include_in_schema=False)


@router.get("/access", response_class=HTMLResponse)
def access_page(request: Request):
    user = need_user(request, "/access")
    if isinstance(user, RedirectResponse):
        return user
    package_daily, package_until = pay.package_of(user.id)
    return render(request, "access.html", plans=pay.plans(), active=pay.has_access(user),
                  until=pay.access_until(user.id), paywall=settings.paywall_enabled, payments=pay.history(user.id),
                  package_daily=package_daily, package_until=package_until,
                  base_daily=settings.daily_publications,
                  close_price=pay.price_of("close"), close_multi_price=pay.price_of("close_multi"))


@router.get("/access/receipt/{payment_id}", response_class=HTMLResponse)
def receipt_page(request: Request, payment_id: str):
    user = need_user(request, "/access")
    if isinstance(user, RedirectResponse):
        return user
    try:
        r = pay.receipt(payment_id, user)
    except HTTPException as exc:
        if exc.status_code == 409:
            return RedirectResponse(f"/access?err={quote(str(exc.detail))}", status_code=303)
        raise
    return render(request, "receipt.html", r=r)


@router.post("/access")
def access_buy(request: Request, plan: str = Form(...), key: str = Form(...)):
    user = need_user(request, "/access")
    if isinstance(user, RedirectResponse):
        return user
    try:
        out = pay.create(user, plan, key[:64])
    except HTTPException as exc:
        return RedirectResponse(f"/access?err={quote(str(exc.detail))}", status_code=303)
    return RedirectResponse(out.checkout_url or "/access", status_code=303)


@router.get("/pay/test/{payment_id}", response_class=HTMLResponse)
def test_checkout(request: Request, payment_id: str):
    """Development stand-in for a provider's payment page."""
    user = user_of(request)
    if not user or settings.payment_provider != "test" or settings.environment != "development":
        raise HTTPException(404)
    payment = pay.payment_of(payment_id, user.id)
    order = ords.get(payment.order_id, user) if payment.order_id else None  # the buyer sees what they pay for
    listing = repo.listing_by_id(order.listing_id) if order else None
    return render(request, "pay_test.html", payment=payment, item_title=order.title if order else "",
                  no_return=bool(listing) and ords.no_return(listing.category))


@router.post("/pay/test/{payment_id}")
def test_checkout_answer(request: Request, payment_id: str, answer: str = Form(...)):
    user = user_of(request)
    if not user or settings.payment_provider != "test" or settings.environment != "development":
        raise HTTPException(404)
    pay.payment_of(payment_id, user.id)  # 404 for someone else's payment
    out = pay.confirm(payment_id, answer == "pay", f"test-{payment_id[:8]}", source="test-page")
    if out.kind == "order" and out.order_id:
        if out.status == "paid":
            return RedirectResponse(f"/order/{out.order_id}?done=paid", status_code=303)
        return RedirectResponse(f"/order/{out.order_id}?err={quote('Оплата не прошла')}", status_code=303)
    if out.kind == "close" and out.listing_id:
        if out.status == "paid":
            return RedirectResponse(f"/listing/{out.listing_id}?done=archive", status_code=303)
        return RedirectResponse(f"/listing/{out.listing_id}?err={quote('Оплата не прошла')}", status_code=303)
    return RedirectResponse(f"/access?{'done' if out.status == 'paid' else 'err'}="
                            f"{quote('Оплата прошла' if out.status == 'paid' else 'Оплата не прошла')}",
                            status_code=303)
