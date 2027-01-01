"""Safe deal: buy button, seller QR, SMS invoice, order page (ADR-0013)."""
from __future__ import annotations

from datetime import UTC, datetime
from urllib.parse import quote

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from ...core import repo
from ...modules import listings as lst
from ...modules import orders as ords
from ...modules import reputation as rep
from ..ui import need_user, render, user_of

router = APIRouter(include_in_schema=False)


def _order_err(where: str, exc: HTTPException) -> RedirectResponse:
    sep = "&" if "?" in where else "?"
    return RedirectResponse(f"{where}{sep}err={quote(str(exc.detail))}", status_code=303)


@router.post("/listing/{listing_id}/buy")
def listing_buy(request: Request, listing_id: str, remote: str = Form("")):
    """One tap: the order is created and the checkout opens at once."""
    user = need_user(request, f"/listing/{listing_id}")
    if isinstance(user, RedirectResponse):
        return user
    try:
        out = ords.buy(user, listing_id, "button", remote={"1": True, "0": False}.get(remote))
    except HTTPException as exc:
        return _order_err(f"/listing/{listing_id}", exc)
    return RedirectResponse(out.checkout_url or f"/order/{out.id}", status_code=303)


@router.get("/buy/{listing_id}", response_class=HTMLResponse)
def qr_landing(request: Request, listing_id: str, qr: str = ""):
    """What the buyer's camera opens from the seller's QR: the item and one «Оплатить» button."""
    listing = lst.visible_listing(listing_id, user_of(request))
    valid = len(qr) == 16 and ords.hmac.compare_digest(qr, ords.qr_token(listing))
    return render(request, "buy_qr.html", listing=listing, qr=qr, valid=valid,
                  available=listing.status.value == "active")


@router.post("/buy/{listing_id}")
def qr_pay(request: Request, listing_id: str, qr: str = Form("")):
    back = f"/buy/{listing_id}?qr={quote(qr)}"
    user = need_user(request, back)
    if isinstance(user, RedirectResponse):
        return user
    try:
        out = ords.buy(user, listing_id, "qr", qr[:32])
    except HTTPException as exc:
        return _order_err(back, exc)
    return RedirectResponse(out.checkout_url or f"/order/{out.id}", status_code=303)


@router.get("/listing/{listing_id}/qr", response_class=HTMLResponse)
def seller_qr(request: Request, listing_id: str):
    user = need_user(request, f"/listing/{listing_id}/qr")
    if isinstance(user, RedirectResponse):
        return user
    listing = lst.owned(listing_id, user)
    url = ords.qr_url(listing)
    return render(request, "seller_qr.html", listing=listing, svg=ords.qr_svg(url), url=url,
                  since=datetime.now(UTC).isoformat())


@router.get("/listing/{listing_id}/qr/poll")
def seller_qr_poll(request: Request, listing_id: str, since: str):
    user = user_of(request)
    if not user:
        raise HTTPException(401)
    lst.owned(listing_id, user)
    try:
        when = datetime.fromisoformat(since)
    except ValueError:
        raise HTTPException(422) from None
    paid = ords.latest_paid(listing_id, user, when)
    return JSONResponse({"paid": bool(paid), "order": paid.id if paid else None})


@router.post("/listing/{listing_id}/invoice")
def listing_invoice(request: Request, listing_id: str, phone: str = Form(...), remote: str = Form("")):
    user = need_user(request, f"/listing/{listing_id}")
    if isinstance(user, RedirectResponse):
        return user
    try:
        out = ords.invoice(user, listing_id, phone, remote == "1")
    except HTTPException as exc:
        return _order_err(f"/listing/{listing_id}", exc)
    return RedirectResponse(f"/order/{out.id}?done=invoice", status_code=303)


@router.get("/orders", response_class=HTMLResponse)
def orders_page(request: Request):
    user = need_user(request, "/orders")
    if isinstance(user, RedirectResponse):
        return user
    mine = ords.mine(user)
    return render(request, "orders.html", buying=[o for o in mine if o.role == "buyer"],
                  selling=[o for o in mine if o.role == "seller"])


@router.get("/order/{order_id}", response_class=HTMLResponse)
def order_page(request: Request, order_id: str, city: str = ""):
    user = need_user(request, f"/order/{order_id}")
    if isinstance(user, RedirectResponse):
        return user
    from ...modules import disputes

    order = ords.get(order_id, user)
    dispute = disputes.get(order_id, user) if order.dispute_id else None
    listing = repo.listing_by_id(order.listing_id)
    no_return = bool(listing) and ords.no_return(listing.category)
    reasons = {k: v for k, v in disputes.REASONS.items() if not no_return or k in ords.NO_RETURN_REASONS}
    points, points_error = None, ""
    d = order.delivery
    if d and ((d.can_choose and city) or d.can_send):
        from ...modules import shipping

        try:
            points = shipping.points(user, order_id, city)
        except HTTPException as exc:
            points_error = str(exc.detail)
    return render(request, "order.html", points=points, points_error=points_error, point_city=city, order=order, listing=listing, dispute=dispute, no_return=no_return,
                  reasons=reasons, seller_verified=rep.verified_seller(order.seller_id))


@router.post("/order/{order_id}/{action}")
def order_action(request: Request, order_id: str, action: str, code: str = Form(""), tracking: str = Form(""),
                 text: str = Form(""), reason: str = Form("other"), rating: int = Form(0), city: str = Form(""),
                 point: str = Form(""), name: str = Form(""), weight: str = Form("")):
    user = need_user(request, f"/order/{order_id}")
    if isinstance(user, RedirectResponse):
        return user
    here = f"/order/{order_id}"
    try:
        if action == "pay":
            out = ords._checkout(order_id, user)
            return RedirectResponse(out.checkout_url or here, status_code=303)
        if action == "ship":
            ords.ship(user, order_id, tracking)
        elif action == "point":
            from ...modules import shipping

            shipping.choose(user, order_id, city, point, name)
        elif action == "parcel":
            from ...modules import shipping

            try:
                kg = float(weight.replace(",", "."))
            except ValueError:
                kg = 0
            if not 0 < kg <= 30:
                raise HTTPException(422, "Укажите вес посылки до 30 кг")
            shipping.send(user, order_id, point, kg)
        elif action == "receive":
            ords.receive(user, order_id, code)
        elif action == "resend":
            ords.resend(user, order_id)
        elif action == "cancel":
            ords.cancel(user, order_id)
        elif action == "dispute":
            if len(text.strip()) < 3:
                raise HTTPException(422, "Опишите проблему в паре слов")
            ords.dispute(user, order_id, text, reason)
        elif action == "dispute-message":
            from ...modules import disputes

            disputes.write(user, order_id, text)
            return RedirectResponse(f"{here}#dispute", status_code=303)
        elif action == "withdraw":
            from ...modules import disputes

            disputes.withdraw(user, order_id)
        elif action == "review":
            if not 1 <= rating <= 5:
                raise HTTPException(422, "Поставьте оценку от 1 до 5")
            ords.api_review(order_id, ords.OrderReviewIn(rating=rating, text=text[:1000]), user)
        else:
            raise HTTPException(404)
    except HTTPException as exc:
        if exc.status_code == 404:
            raise
        return _order_err(here, exc)
    return RedirectResponse(f"{here}?done={action}", status_code=303)
