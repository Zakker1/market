"""Admin module: users, blocking, roles, categories and their characteristics, tariffs, forced archive, audit log.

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


MAX_ATTRS, MAX_OPTIONS, MAX_LABEL = 20, 60, 40


class AttributesIn(BaseModel):
    """Characteristics in order; a list of options makes a select and a catalogue filter, null is free text."""
    attributes: dict[str, list[str] | None] = Field(max_length=MAX_ATTRS)


class TariffIn(BaseModel):
    price: int = Field(ge=0, le=1_000_000)


def _clean_label(raw: str) -> str:
    label = " ".join(str(raw).split())
    if not 1 <= len(label) <= MAX_LABEL:
        raise HTTPException(422, f"Название характеристики и вариант: от 1 до {MAX_LABEL} символов")
    return label


def clean_attributes(raw: dict[str, list[str] | None]) -> tuple[list[str], dict[str, list[str]]]:
    if len(raw) > MAX_ATTRS:
        raise HTTPException(422, f"Не больше {MAX_ATTRS} характеристик")
    names: list[str] = []
    options: dict[str, list[str]] = {}
    for name, opts in raw.items():
        name = _clean_label(name)
        if name in names:
            continue
        names.append(name)
        if opts:
            vals = list(dict.fromkeys(_clean_label(o) for o in opts))
            if len(vals) > MAX_OPTIONS:
                raise HTTPException(422, f"Не больше {MAX_OPTIONS} вариантов у характеристики")
            options[name] = vals
    return names, options


def set_attributes(slug: str, raw: dict[str, list[str] | None] | None, actor: Account) -> Category:
    """ADM-002. Listings keep the values they have; a removed characteristic just stops being asked and filtered."""
    old = repo.category_by_slug(slug)
    if not old:
        raise HTTPException(404, "Категория не найдена")
    if raw is None:
        result = repo.set_category_attributes(slug, None, None)
        action = "category.attributes_reset"
    else:
        names, options = clean_attributes(raw)
        result = repo.set_category_attributes(slug, names, options)
        action = "category.attributes"
    repo.audit(actor.id, action, "category", slug,
               {"from": {a: old.options.get(a) for a in old.attributes},
                "to": {a: result.options.get(a) for a in result.attributes}})
    return result


def set_tariff(plan: str, price: int, actor: Account) -> dict:
    from . import payments

    if plan not in payments.PLANS or plan == "order":  # goods carry their own price
        raise HTTPException(404, "Нет такого тарифа")
    if plan == "day" and price == 0 and payments.settings.paywall_enabled:
        # with the paywall on, the 24-hour pass is the way in: at 0 it would vanish and nobody could pay
        raise HTTPException(409, "Пока включена платная часть, доступ на 24 часа не может стоить 0 ₸")
    before = payments.price_of(plan)
    repo.set_tariff(plan, price, actor.id)
    repo.audit(actor.id, "tariff.set", "tariff", plan, {"from": before, "to": price})
    return {"plan": plan, "price": price}


def tariffs() -> list[dict]:
    from . import payments

    custom = repo.tariff_prices()
    return [{"plan": p, "name": name, "price": payments.price_of(p), "default": payments.default_price(p),
             "custom": p in custom} for p, (name, _) in payments.PLANS.items() if p != "order"]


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


@router.put("/categories/{slug}/attributes", response_model=Category)
def put_attributes(slug: str, body: AttributesIn, actor: Account = Depends(require(Perm.categories_manage))):
    return set_attributes(slug, body.attributes, actor)


@router.delete("/categories/{slug}/attributes", response_model=Category)
def reset_attributes(slug: str, actor: Account = Depends(require(Perm.categories_manage))):
    return set_attributes(slug, None, actor)


@router.get("/tariffs")
def get_tariffs(_: Account = Depends(require(Perm.tariffs_manage))):
    return tariffs()


@router.put("/tariffs/{plan}")
def put_tariff(plan: str, body: TariffIn, actor: Account = Depends(require(Perm.tariffs_manage))):
    return set_tariff(plan, body.price, actor)


@router.get("/analytics")
def get_analytics(days: int = Query(30, ge=7, le=90), _: Account = Depends(require(Perm.analytics_view))):
    """ADM-003: activity, sign-ups, listings, bot, support, regions, conversion, retention, payments."""
    from ..core import analytics

    return analytics.report(days)


@router.get("/audit", response_model=list[AuditEntry])
def audit_log(action: str | None = None, target_id: str | None = None,
              _: Account = Depends(require(Perm.audit_view))):
    return repo.audit_entries(action=action, target_id=target_id)
