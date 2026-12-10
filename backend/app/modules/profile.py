"""User & Profile module."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from ..core.models import Account, SellerType
from .auth import current_account

router = APIRouter(prefix="/profile", tags=["profile"])


class ProfileUpdate(BaseModel):
    name: str | None = None
    city: str | None = None
    seller_type: SellerType | None = None


@router.get("/me", response_model=Account)
def me(account: Account = Depends(current_account)):
    return account


@router.patch("/me", response_model=Account)
def update_me(body: ProfileUpdate, account: Account = Depends(current_account)):
    for key, value in body.model_dump(exclude_none=True).items():
        setattr(account, key, value)
    return account
