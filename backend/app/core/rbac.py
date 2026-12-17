"""Roles and permissions (RBAC). Every protected action asks for a permission, never for a role name,
so a role can be widened or narrowed here without touching the endpoints.

Least privilege: support sees and blocks users but cannot moderate or grant roles;
a moderator decides on listings and reports; only an admin assigns roles and sees the audit log.
"""
from __future__ import annotations

from enum import Enum

from fastapi import Depends, HTTPException

from .models import Account


class Perm(str, Enum):
    moderate = "moderate"              # moderation queue, decisions on listings, reports, appeals
    view_private = "view_private"      # see drafts, pending and rejected listings of other people
    users_view = "users_view"          # user list and profiles with phone numbers
    users_block = "users_block"        # block and unblock accounts
    listings_manage = "listings_manage"  # archive any listing
    categories_manage = "categories_manage"
    roles_assign = "roles_assign"
    audit_view = "audit_view"
    analytics_view = "analytics_view"  # product analytics (ADM-003): counts only, no personal data
    tariffs_manage = "tariffs_manage"  # prices of paid access (ADM-002)


ROLES: dict[str, set[Perm]] = {
    "user": set(),
    "support": {Perm.users_view, Perm.users_block, Perm.view_private},
    "moderator": {Perm.moderate, Perm.view_private, Perm.listings_manage},
    "admin": set(Perm),
}
ROLE_NAMES = {"user": "Пользователь", "support": "Поддержка", "moderator": "Модератор", "admin": "Администратор"}


def can(account: Account | None, perm: Perm) -> bool:
    return account is not None and not account.blocked and perm in ROLES.get(account.role, set())


def is_staff(account: Account | None) -> bool:
    return account is not None and bool(ROLES.get(account.role))


def require(perm: Perm):
    """FastAPI dependency: the signed-in account must hold this permission."""
    from ..modules.auth import current_account  # late import: auth imports core modules

    def check(account: Account = Depends(current_account)) -> Account:
        if not can(account, perm):
            raise HTTPException(403, "Недостаточно прав")
        return account

    return check
