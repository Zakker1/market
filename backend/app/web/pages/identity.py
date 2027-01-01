"""Identity checks of a seller."""
from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from ...core.config import settings
from ..ui import need_user, render, user_of

router = APIRouter(include_in_schema=False)


@router.post("/profile/identity")
def profile_identity(request: Request, method: str = Form("manual")):
    from ...modules import identity

    user = need_user(request, "/profile")
    if isinstance(user, RedirectResponse):
        return user
    try:
        check = identity.start(user, method if method in identity.METHODS else "manual")
    except HTTPException as exc:
        return RedirectResponse(f"/profile?ierr={quote(str(exc.detail))}#identity", status_code=303)
    return RedirectResponse(check.url or "/profile?isent=1#identity", status_code=303)


@router.get("/identity/test/{check_id}", response_class=HTMLResponse)
def identity_test_page(request: Request, check_id: str):
    """Development only: stands in for the provider's page."""
    from ...modules import identity

    user = need_user(request, "/profile")
    if isinstance(user, RedirectResponse):
        return user
    if settings.environment != "development":
        raise HTTPException(404)
    mine = {c.id: c for c in identity.checks(user.id)}
    if check_id not in mine:
        raise HTTPException(404)
    return render(request, "identity_test.html", check=mine[check_id])


@router.post("/identity/test/{check_id}")
def identity_test_submit(request: Request, check_id: str, ok: str = Form("0")):
    from ...modules import identity

    user = need_user(request, "/profile")
    if isinstance(user, RedirectResponse):
        return user
    if settings.environment != "development" or check_id not in {c.id for c in identity.checks(user.id)}:
        raise HTTPException(404)
    identity.decide(check_id, ok == "1", "Тестовая проверка", "provider:test")
    return RedirectResponse("/profile#identity", status_code=303)


@router.get("/identity/egov/{check_id}", response_class=HTMLResponse)
def identity_egov_page(request: Request, check_id: str):
    """The QR for eGov Mobile; in development a stand-in form."""
    from ...core import egov
    from ...modules import identity
    from ...modules.orders import qr_svg

    user = need_user(request, "/profile")
    if isinstance(user, RedirectResponse):
        return user
    mine = {c.id: c for c in identity.checks(user.id)}
    provider = egov.provider()
    if provider is None or check_id not in mine or mine[check_id].method != "egov":
        raise HTTPException(404)
    if mine[check_id].status != "pending":
        return RedirectResponse("/profile#identity", status_code=303)
    if isinstance(provider, egov.SigexProvider):
        signing, error = None, ""
        try:
            signing = identity.egov_sign(user, check_id)
        except HTTPException as exc:
            error = str(exc.detail)
        return render(request, "identity_sign.html", check=mine[check_id], signing=signing, error=error)
    return render(request, "identity_egov.html", check=mine[check_id],
                  qr=qr_svg(f"{settings.public_url.rstrip('/')}/identity/egov/{check_id}"))


@router.get("/identity/egov/{check_id}/status")
def identity_egov_status(request: Request, check_id: str):
    from ...modules import identity

    user = user_of(request)
    if not user:
        raise HTTPException(401)
    check = next((c for c in identity.checks(user.id) if c.id == check_id), None)
    if check is None:
        raise HTTPException(404)
    return JSONResponse({"status": check.status})


@router.post("/identity/egov/{check_id}")
def identity_egov_submit(request: Request, check_id: str, iin: str = Form(""), ok: str = Form("0")):
    from ...core import egov
    from ...modules import identity

    user = need_user(request, "/profile")
    if isinstance(user, RedirectResponse):
        return user
    if not isinstance(egov.provider(), egov.StubProvider) or check_id not in {c.id for c in identity.checks(user.id)}:
        raise HTTPException(404)
    identity.egov_result(check_id, iin[:20], ok == "1", "provider:egov-stub")
    return RedirectResponse("/profile#identity", status_code=303)
