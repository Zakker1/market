"""User & Profile module."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel

from ..core import legal, privacy, repo
from ..core.models import Account, Listing, SellerType
from . import auth
from .auth import current_account

router = APIRouter(prefix="/profile", tags=["profile"])


class ProfileUpdate(BaseModel):
    name: str | None = None
    city: str | None = None
    seller_type: SellerType | None = None
    hide_since: bool | None = None
    hide_sales: bool | None = None


@router.get("/me", response_model=Account)
def me(account: Account = Depends(current_account)):
    return account


@router.patch("/me", response_model=Account)
def update_me(body: ProfileUpdate, account: Account = Depends(current_account)):
    data = body.model_dump(exclude_none=True)
    if "city" in data and data["city"] not in repo.CITIES:
        raise HTTPException(422, "Неизвестный город")
    if "name" in data:
        data["name"] = data["name"].strip()[:60]
    return repo.update_account(account.id, **data) if data else account


@router.get("/me/export")
def export_me(account: Account = Depends(current_account)):
    """Everything stored about me (personal data access)."""
    return privacy.export(account.id)


@router.post("/me/delete-code")
def erase_code(request: Request, account: Account = Depends(current_account)):
    """Step 1 of deletion: an SMS code to the account's phone (the extra identity check of ТЗ 16)."""
    return auth.start(auth.StartIn(phone=account.phone), request)


@router.delete("/me", status_code=202)
def erase_me(code: str = Query(..., description="code from POST /profile/me/delete-code"),
             account: Account = Depends(current_account)):
    """Step 2: schedule deletion in 30 days. Listings hide and all sessions end now; signing in before the
    date cancels it. After 30 days personal data is removed and listings are archived."""
    if not repo.check_sms_code(account.phone, code.strip()):
        raise HTTPException(400, "Неверный или просроченный код")
    privacy.deactivate(account.id, erase_later=True)
    repo.audit(account.id, "account.erase_scheduled", "account", account.id)
    return {"delete_after": repo.account_by_id(account.id).delete_after}


@router.post("/me/deactivate", status_code=204)
def deactivate_me(account: Account = Depends(current_account)):
    """Hide my listings and pause my searches; signing in again turns the account back on."""
    privacy.deactivate(account.id)
    repo.audit(account.id, "account.deactivate", "account", account.id)


@router.get("/me/history")
def my_history(account: Account = Depends(current_account)):
    """USER-002: listings I opened in the last 90 days, newest first."""
    return [{"viewed_at": at, "listing": x} for at, x in repo.view_history(account.id)]


@router.delete("/me/history", status_code=204)
def clear_history(account: Account = Depends(current_account)):
    repo.forget_views(account.id)


@router.delete("/me/history/{listing_id}", status_code=204)
def forget_one(listing_id: str, account: Account = Depends(current_account)):
    repo.forget_views(account.id, listing_id)


@router.get("/me/consents")
def my_consents(account: Account = Depends(current_account)):
    """History of accepted documents and what still needs accepting."""
    return {"history": legal.history(account.id), "missing": legal.missing(account.id),
            "documents": {k: {"title": t, "version": v} for k, (t, v) in legal.DOCS.items()}}


@router.post("/me/consents")
def accept_consents(account: Account = Depends(current_account)):
    legal.accept(account.id, legal.missing(account.id))
    return {"missing": []}


@router.get("/me/listings", response_model=list[Listing])
def my_listings(account: Account = Depends(current_account)):
    """All of the user's listings in every status, newest first (for "My listings" in the app)."""
    return repo.listings_of(account.id)
