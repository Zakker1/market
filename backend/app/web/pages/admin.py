"""Admin panel and the staff second factor."""
from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from markupsafe import Markup
from pydantic import ValidationError

from ...core import repo
from ...core.config import settings
from ...core.models import Account
from ...core.rbac import Perm, can
from ...modules import admin as adm
from ...modules import orders as ords
from ..ui import COOKIE, render, user_of

router = APIRouter(include_in_schema=False)


# Staff pages answer 404 to everyone without the permission, so their existence is not advertised.

AUDIT_NAMES = {
    "user.block": "Блокировка", "user.unblock": "Разблокировка", "user.role": "Смена роли",
    "listing.archive": "Объявление в архив", "category.create": "Новая категория",
    "category.rename": "Переименование категории", "moderation.approve": "Модерация: одобрено",
    "moderation.reject": "Модерация: отклонено", "moderation.dismiss": "Жалоба отклонена",
    "category.attributes": "Характеристики категории", "category.attributes_reset": "Характеристики: как было",
    "tariff.set": "Изменение тарифа", "staff.2fa": "Вход сотрудника с кодом из приложения",
    "staff.bootstrap": "Администратор по SAUDA_ADMIN_PHONES", "staff.2fa_reset": "Сброс второго фактора",
    "auth.login": "Вход", "auth.login_failed": "Неверный код входа", "auth.login_blocked": "Вход заблокированного",
    "auth.logout": "Выход", "account.reactivate": "Аккаунт снова активен",
    "order.create": "Заказ создан", "order.offer_accept": "Продавец принял цену из чата", "order.invoice": "Счёт по SMS", "order.paid": "Заказ оплачен",
    "order.ship": "Продавец передал товар", "order.code_wrong": "Неверный код получения",
    "order.receive": "Товар получен", "order.cancel": "Заказ отменён", "order.auto_close": "Сделка закрыта сама",
    "order.late_payment": "Оплата после отмены, возврат", "order.taken": "Товар купил другой, возврат",
    "order.dispute": "Проблема с заказом", "order.dispute_withdraw": "Проблема отозвана",
    "order.dispute_decide": "Решение по проблеме",
    "payment.paid": "Платёж прошёл", "payment.failed": "Платёж отклонён", "payment.refund": "Возврат денег",
}
# journal groups on the admin page: the action names start with these
AUDIT_GROUPS = {"": "Все записи", "auth.": "Входы и выходы", "order.": "Сделки", "payment.": "Платежи",
                "staff.": "Сотрудники", "user.": "Пользователи", "moderation.": "Модерация"}
ORDER_STATUS_NAMES = {"awaiting": "Ждёт оплаты", "paid": "Оплачен", "shipped": "Передан", "completed": "Завершён",
                      "cancelled": "Отменён", "disputed": "Проблема"}
DICT_ACTIONS = ("category.create", "category.rename", "category.attributes", "category.attributes_reset", "tariff.set")


def attrs_to_text(c) -> str:
    """One characteristic per line: «Бренд: Apple, Samsung»; a name alone is free text."""
    return "\n".join(f"{a}: {', '.join(c.options[a])}" if c.options.get(a) else a for a in c.attributes)


def attrs_from_text(raw: str) -> dict[str, list[str] | None]:
    out: dict[str, list[str] | None] = {}
    for line in raw.splitlines()[:50]:
        name, sep, rest = line.partition(":")
        if not name.strip():
            continue
        opts = [o.strip() for o in rest.split(",") if o.strip()] if sep else []
        out[name.strip()] = opts or None
    return out


def _staff(request: Request, perm: Perm) -> Account:
    user = user_of(request)
    if not can(user, perm):
        raise HTTPException(404)
    return user


@router.get("/admin/", include_in_schema=False)
def admin_slash():
    return RedirectResponse("/admin", status_code=308)


@router.get("/admin", response_class=HTMLResponse)
def admin_page(request: Request, tab: str = "users", q: str = "", group: str = "", status: str = "",
               page: int = 1):
    user = user_of(request)
    if not user:
        return RedirectResponse("/login?next=/admin", status_code=303)
    if user.role_pending:  # staff: the code from the authenticator app first (ADR-0017)
        return RedirectResponse("/admin/2fa?next=/admin", status_code=303)
    tabs = [t for t, p in (("users", Perm.users_view), ("categories", Perm.categories_manage),
                           ("dicts", Perm.categories_manage), ("orders", Perm.audit_view),
                           ("audit", Perm.audit_view), ("analytics", Perm.analytics_view)) if can(user, p)]
    if not tabs and can(user, Perm.moderate):
        return RedirectResponse("/moderation", status_code=303)
    if not tabs:
        if settings.environment == "development" and not repo.has_admin():
            # a fresh local install: say how to make the first admin instead of a bare 404
            return render(request, "staff_2fa.html", step="no_admin", phone=user.phone, next="/admin")
        raise HTTPException(404)
    tab = tab if tab in tabs else tabs[0]
    ctx: dict = {"tab": tab, "tabs": tabs, "q": q}
    if tab == "users":
        ctx["accounts"] = repo.find_accounts(q.strip()[:60])
    elif tab == "dicts":  # ADM-002: characteristics, filters and tariffs, each change with its author
        cat = request.query_params.get("cat") or ""
        ctx["cat"] = repo.category_by_slug(cat)
        ctx["cat_text"] = attrs_to_text(ctx["cat"]) if ctx["cat"] else ""
        ctx["cat_custom"] = repo.category_attrs_custom(cat) if ctx["cat"] else False
        ctx["tariffs"] = adm.tariffs() if can(user, Perm.tariffs_manage) else None
        history = [e for e in repo.audit_entries() if e.action in DICT_ACTIONS][:50]
        ctx["history"] = history
        ctx["actors"] = {a: repo.account_by_id(a) for a in {e.actor_id for e in history if e.actor_id}}
        ctx["audit_names"] = AUDIT_NAMES
    elif tab == "orders":
        ctx["status"] = status if status in ORDER_STATUS_NAMES else ""
        ctx["orders"] = ords.staff_list(ctx["status"], q[:60])
        ctx["status_names"] = ORDER_STATUS_NAMES
    elif tab == "audit":
        group = group if group in AUDIT_GROUPS else ""
        page = max(1, min(page, 500))
        per = 100
        entries = repo.audit_entries(prefix=group or None, search=q[:60], limit=per + 1, offset=(page - 1) * per)
        ctx.update(group=group, groups=AUDIT_GROUPS, page=page, more=len(entries) > per)
        entries = entries[:per]
        actors = {e.actor_id for e in entries if e.actor_id}
        ctx["entries"] = entries
        ctx["actors"] = {a: repo.account_by_id(a) for a in actors}
        ctx["audit_names"] = AUDIT_NAMES
    elif tab == "analytics":
        from ...core import analytics

        ctx["a"] = analytics.report()
        ctx["cat_names"] = {c.slug: c.name for c in repo.categories()}
    return render(request, "admin.html", **ctx)


def _staff_next(path: str) -> str:
    return path if path in ("/admin", "/moderation") else "/admin"


@router.get("/admin/2fa", response_class=HTMLResponse)
def staff_2fa_page(request: Request, next: str = "/admin"):
    from ...core import staff2fa

    user = user_of(request)
    if not user:
        return RedirectResponse(f"/login?next={quote(_staff_next(next))}", status_code=303)
    if not user.role_pending:
        return RedirectResponse(_staff_next(next), status_code=303)
    e = staff2fa.enrolment(user)
    return render(request, "staff_2fa.html", step="code" if e["on"] else "enrol", next=_staff_next(next),
                  secret=e.get("secret", ""), qr=_otp_qr(e["uri"]) if e.get("uri") else "", error="")


def _otp_qr(uri: str) -> Markup:
    import segno

    return Markup(segno.make(uri, error="m").svg_inline(scale=5, border=2, dark="#111", light="#fff"))


@router.post("/admin/2fa", response_class=HTMLResponse)
def staff_2fa_submit(request: Request, code: str = Form(""), next: str = Form("/admin")):
    from ...core import staff2fa

    user = user_of(request)
    nxt = _staff_next(next)
    if not user or not user.role_pending:
        return RedirectResponse(nxt if user else f"/login?next={quote(nxt)}", status_code=303)
    try:
        backup = staff2fa.verify(user, code)
    except HTTPException as exc:
        backup, error = None, exc.detail
    else:
        error = "Неверный код. Возьмите свежий код из приложения." if backup is None else ""
    if backup is None:
        e = staff2fa.enrolment(user)
        return render(request, "staff_2fa.html", step="code" if e["on"] else "enrol", next=nxt,
                      secret=e.get("secret", ""), qr=_otp_qr(e["uri"]) if e.get("uri") else "", error=error)
    repo.confirm_staff_session(request.cookies.get(COOKIE, ""))
    repo.audit(user.id, "staff.2fa", "account", user.id, {"setup": bool(backup)})
    if backup:  # first sign-in with the app: the backup codes are shown once
        return render(request, "staff_2fa.html", step="backup", backup=backup, next=nxt)
    return RedirectResponse(nxt, status_code=303)


def _back(tab: str, msg: str | None = None, err: str | None = None) -> RedirectResponse:
    tail = f"&done={quote(msg)}" if msg else f"&err={quote(err)}" if err else ""
    return RedirectResponse(f"/admin?tab={tab}{tail}", status_code=303)


@router.post("/admin/users/{account_id}")
def admin_user_action(request: Request, account_id: str, action: str = Form(...), reason: str = Form(""),
                      role: str = Form("")):
    perm = Perm.roles_assign if action == "role" else Perm.users_block
    actor = _staff(request, perm)
    target = repo.account_by_id(account_id)
    if not target or action not in ("block", "unblock", "role"):
        raise HTTPException(404)
    try:
        if action == "block":
            if len(reason.strip()) < 3:
                return _back("users", err="Укажите причину блокировки")
            adm.block_user(target, actor, reason.strip()[:300])
        elif action == "unblock":
            adm.unblock_user(target, actor)
        else:
            adm.assign_role(target, actor, role)
    except HTTPException as exc:
        return _back("users", err=str(exc.detail))
    return _back("users", msg="Сохранено")


@router.post("/admin/categories")
def admin_category(request: Request, slug: str = Form(""), name: str = Form(""), name_kk: str = Form(""),
                   parent: str = Form(""), mode: str = Form("create")):
    actor = _staff(request, Perm.categories_manage)
    try:
        if mode == "rename":
            adm.rename_category(slug, adm.CategoryRename(name=name, name_kk=name_kk), actor)
        else:
            adm.create_category(adm.CategoryIn(slug=slug.strip(), name=name, name_kk=name_kk,
                                               parent=parent or None), actor)
    except ValidationError:
        return _back("categories", err="Проверьте поля: названия от 2 символов")
    except HTTPException as exc:
        return _back("categories", err=str(exc.detail))
    return _back("categories", msg="Сохранено")


@router.post("/admin/categories/{slug}/attributes")
def admin_category_attributes(request: Request, slug: str, text: str = Form(""), mode: str = Form("save")):
    actor = _staff(request, Perm.categories_manage)
    back = f"/admin?tab=dicts&cat={quote(slug)}"
    try:
        adm.set_attributes(slug, None if mode == "reset" else attrs_from_text(text[:20000]), actor)
    except HTTPException as exc:
        return RedirectResponse(f"{back}&err={quote(str(exc.detail))}", status_code=303)
    return RedirectResponse(f"{back}&done={quote('Сохранено')}", status_code=303)


@router.post("/admin/tariffs/{plan}")
def admin_tariff(request: Request, plan: str, price: str = Form("")):
    actor = _staff(request, Perm.tariffs_manage)
    try:
        value = int(price.replace(" ", ""))
        if not 0 <= value <= 1_000_000:
            raise ValueError
    except ValueError:
        return _back("dicts", err="Цена: целое число от 0 до 1 000 000 ₸")
    try:
        adm.set_tariff(plan, value, actor)
    except HTTPException as exc:
        return _back("dicts", err=str(exc.detail))
    return _back("dicts", msg="Тариф сохранён. Новая цена действует для новых оплат")


@router.post("/admin/listings/{listing_id}/archive")
def admin_archive(request: Request, listing_id: str, reason: str = Form("")):
    actor = _staff(request, Perm.listings_manage)
    listing = repo.listing_by_id(listing_id)
    if not listing:
        raise HTTPException(404)
    if len(reason.strip()) < 3:
        return RedirectResponse(f"/listing/{listing_id}?err={quote('Укажите причину')}", status_code=303)
    adm.force_archive(listing, actor, reason.strip()[:300])
    return RedirectResponse(f"/listing/{listing_id}?done=archive", status_code=303)
