"""User & Profile module."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ..core import privacy, repo
from ..core.models import Account, Listing, SellerType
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


@router.delete("/me", status_code=204)
def erase_me(account: Account = Depends(current_account)):
    """Delete my account: personal data is removed, listings are archived, all sessions end."""
    privacy.erase(account.id)
    repo.audit(account.id, "account.erase", "account", account.id)


@router.get("/me/listings", response_model=list[Listing])
def my_listings(account: Account = Depends(current_account)):
    """All of the user's listings in every status, newest first (for "My listings" in the app)."""
    return repo.listings_of(account.id)
