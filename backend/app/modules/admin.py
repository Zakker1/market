"""Admin module: users, blocking, roles, categories, forced listing archive, audit log.

Every endpoint checks a permission from core/rbac.py and every change is written to the audit log.
"""
from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from ..core import repo
from ..core.models import Account, AuditEntry, Category, Listing, ListingStatus
from ..core.rbac import ROLES, Perm, require

router = APIRouter(prefix="/admin", tags=["admin"])

SLUG_RE = re.compile(r"^[a-z][a-z0-9-]{1,38}$")


class BlockIn(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


class RoleIn(BaseModel):
    role: str


class CategoryIn(BaseModel):
    slug: str
    name: str = Field(min_length=2, max_length=80)
    name_kk: str = Field(min_length=2, max_length=80)
    icon: str = Field(default="box", max_length=30)
    parent: str | None = None


class CategoryRename(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    name_kk: str = Field(min_length=2, max_length=80)


class ArchiveIn(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


def _account(account_id: str) -> Account:
    found = repo.account_by_id(account_id)
    if not found:
        raise HTTPException(404, "Пользователь не найден")
    return found


# ---------- shared actions (API and web pages) ----------

def block_user(target: Account, actor: Account, reason: str) -> Account:
    if target.id == actor.id:
        raise HTTPException(409, "Нельзя заблокировать себя")
    if ROLES.get(target.role) and actor.role != "admin":
        raise HTTPException(403, "Сотрудника может заблокировать только администратор")
    result = repo.set_blocked(target.id, True, reason, by=actor.id)
    repo.audit(actor.id, "user.block", "account", target.id, {"reason": reason})
    return result


def unblock_user(target: Account, actor: Account) -> Account:
    result = repo.set_blocked(target.id, False)
    repo.audit(actor.id, "user.unblock", "account", target.id)
    return result


def assign_role(target: Account, actor: Account, role: str) -> Account:
    if role not in ROLES:
        raise HTTPException(422, "Неизвестная роль")
    if target.id == actor.id:
        raise HTTPException(409, "Свою роль меняет другой администратор")
    result = repo.set_role_by_id(target.id, role)
    repo.audit(actor.id, "user.role", "account", target.id, {"from": target.role, "to": role})
    return result


def force_archive(listing: Listing, actor: Account, reason: str) -> Listing:
    if listing.status == ListingStatus.archived:
        return listing
    result = repo.update_listing(listing.id, actor.id, "admin_archive",
                                 {"status": ListingStatus.archived, "reserved_until": None},
                                 {"from": listing.status.value, "reason": reason})
    repo.audit(actor.id, "listing.archive", "listing", listing.id, {"reason": reason})
    return result


# ---------- endpoints ----------

@router.get("/users", response_model=list[Account])
def users(q: str = "", _: Account = Depends(require(Perm.users_view))):
    return repo.find_accounts(q.strip()[:60])


@router.get("/users/{account_id}", response_model=Account)
def user(account_id: str, _: Account = Depends(require(Perm.users_view))):
    return _account(account_id)


@router.post("/users/{account_id}/block", response_model=Account)
def block(account_id: str, body: BlockIn, actor: Account = Depends(require(Perm.users_block))):
    return block_user(_account(account_id), actor, body.reason)


@router.post("/users/{account_id}/unblock", response_model=Account)
def unblock(account_id: str, actor: Account = Depends(require(Perm.users_block))):
    return unblock_user(_account(account_id), actor)


@router.post("/users/{account_id}/role", response_model=Account)
def role(account_id: str, body: RoleIn, actor: Account = Depends(require(Perm.roles_assign))):
    return assign_role(_account(account_id), actor, body.role)


@router.post("/listings/{listing_id}/archive", response_model=Listing)
def archive_listing(listing_id: str, body: ArchiveIn, actor: Account = Depends(require(Perm.listings_manage))):
    listing = repo.listing_by_id(listing_id)
    if not listing:
        raise HTTPException(404, "Объявление не найдено")
    return force_archive(listing, actor, body.reason)


@router.post("/categories", response_model=Category, status_code=201)
def create_category(body: CategoryIn, actor: Account = Depends(require(Perm.categories_manage))):
    if not SLUG_RE.match(body.slug):
        raise HTTPException(422, "Код категории: латиница, цифры и дефис")
    if repo.category_by_slug(body.slug):
        raise HTTPException(409, "Такая категория уже есть")
    if body.parent and not repo.category_by_slug(body.parent):
        raise HTTPException(422, "Нет такой родительской категории")
    created = repo.add_category(body.slug, body.name.strip(), body.name_kk.strip(), body.icon, body.parent)
    repo.audit(actor.id, "category.create", "category", body.slug, body.model_dump())
    return created


@router.patch("/categories/{slug}", response_model=Category)
def rename_category(slug: str, body: CategoryRename, actor: Account = Depends(require(Perm.categories_manage))):
    old = repo.category_by_slug(slug)
    if not old:
        raise HTTPException(404, "Категория не найдена")
    result = repo.rename_category(slug, body.name.strip(), body.name_kk.strip())
    repo.audit(actor.id, "category.rename", "category", slug,
               {"from": [old.name, old.name_kk], "to": [body.name, body.name_kk]})
    return result


@router.get("/analytics")
def get_analytics(days: int = Query(30, ge=7, le=90), _: Account = Depends(require(Perm.analytics_view))):
    """ADM-003: activity, sign-ups, listings, bot, support, regions, conversion, retention, payments."""
    from ..core import analytics

    return analytics.report(days)


@router.get("/audit", response_model=list[AuditEntry])
def audit_log(action: str | None = None, target_id: str | None = None,
              _: Account = Depends(require(Perm.audit_view))):
    return repo.audit_entries(action=action, target_id=target_id)
