"""Notifications API: the list, read marks, channel settings and push devices."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, EmailStr, Field

from ..core import notify
from ..core.models import Account, Notification
from .auth import current_account

router = APIRouter(prefix="/notifications", tags=["notifications"])


class ReadIn(BaseModel):
    ids: list[int] | None = None  # None = all


class SettingsOut(BaseModel):
    prefs: dict[str, dict[str, bool]]
    email: str = ""
    kinds: dict[str, str] = Field(default_factory=lambda: {k: v[0] for k, v in notify.KINDS.items()})
    channels: dict[str, str] = Field(default_factory=lambda: dict(notify.CHANNELS))


class SettingsIn(BaseModel):
    prefs: dict[str, dict[str, bool]]
    email: EmailStr | None = None


class DeviceIn(BaseModel):
    token: str = Field(min_length=20, max_length=300)
    platform: str = Field(default="android", pattern="^(android|ios|web)$")


@router.get("", response_model=list[Notification])
def list_notifications(account: Account = Depends(current_account)):
    return notify.list_for(account.id)


@router.get("/unread")
def unread(account: Account = Depends(current_account)):
    return {"unread": notify.unread_count(account.id)}


@router.post("/read")
def read(body: ReadIn, account: Account = Depends(current_account)):
    notify.mark_read(account.id, body.ids)
    return {"unread": notify.unread_count(account.id)}


@router.get("/settings", response_model=SettingsOut)
def get_settings(account: Account = Depends(current_account)):
    prefs, email = notify.get_settings(account.id)
    return SettingsOut(prefs=prefs, email=email)


@router.put("/settings", response_model=SettingsOut)
def put_settings(body: SettingsIn, account: Account = Depends(current_account)):
    notify.save_settings(account.id, body.prefs, str(body.email) if body.email is not None else None)
    prefs, email = notify.get_settings(account.id)
    return SettingsOut(prefs=prefs, email=email)


@router.post("/devices", status_code=201)
def add_device(body: DeviceIn, account: Account = Depends(current_account)):
    notify.add_device(account.id, body.token, body.platform)
    return {"ok": True}


@router.delete("/devices/{token}")
def remove_device(token: str, account: Account = Depends(current_account)):
    notify.remove_devices([token], account.id)
    return {"ok": True}
