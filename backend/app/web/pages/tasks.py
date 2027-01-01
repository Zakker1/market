"""Search tasks and hidden listings."""
from __future__ import annotations

from decimal import Decimal
from urllib.parse import quote, urlencode

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from ...core import repo
from ...core.models import Condition
from ...modules import bot
from ...modules import tasks as tk
from ..ui import need_user, render, safe_path
from .catalog import saved_filters

router = APIRouter(include_in_schema=False)


@router.post("/catalog/save")
def catalog_save(request: Request, q: str = Form(""), category: str = Form(""), city: str = Form(""),
                 price_max: str = Form(""), direction: str = Form(""), condition: str = Form(""),
                 price_min: str = Form(""), seller_type: str = Form(""), with_photo: str = Form(""),
                 delivery: str = Form(""), district: str = Form(""),
                 attr: list[str] = Form(default_factory=list, max_length=30),
                 range_: list[str] = Form(default_factory=list, alias="range", max_length=10)):
    """«Сохранить поиск»: the catalog's query becomes a search task; the bot then reports new matches."""
    extra = {"direction": direction, "price_min": "".join(c for c in price_min if c.isdigit()), "seller_type": seller_type,
             "with_photo": with_photo, "delivery": delivery, "district": district,
             "attr": [a[:160] for a in attr], "range": [r[:80] for r in range_]}
    extra = {k: v if isinstance(v, list) else v[:80] for k, v in extra.items() if v}
    back = "/catalog?" + urlencode([(k, v) for k, v in (("q", q), ("category", category), ("city", city),
                                                        ("price_max", price_max), ("condition", condition)) if v]
                                   + [(k, v) for k, vs in extra.items() for v in (vs if isinstance(vs, list) else [vs])])
    user = need_user(request, back)
    if isinstance(user, RedirectResponse):
        return user
    if not q.strip() and not repo.category_by_slug(category):
        return RedirectResponse(back, status_code=303)
    params = _task_params(q[:200], category if repo.category_by_slug(category) else "", "1", price_max, city, "")
    params.text = q[:200]
    params.filters = extra
    if condition in Condition._value2member_map_:
        params.condition = Condition(condition)
    try:
        task = tk.create(user, tk.TaskIn(params=params))
    except HTTPException as exc:
        target = "/access" if exc.status_code == 402 else "/tasks"
        return RedirectResponse(f"{target}?err={quote(str(exc.detail))}", status_code=303)
    return RedirectResponse(f"/tasks/{task.id}", status_code=303)



def _task_params(q: str, category: str, quantity: str, budget: str, city: str, keywords: str):
    from ...core.models import SearchTaskParams

    params = bot.parse_request(q) if q.strip() else SearchTaskParams(text="")
    params.category = category or None
    params.quantity = max(1, min(int(quantity or 1), 10000)) if (quantity or "1").isdigit() else 1
    digits = "".join(ch for ch in budget if ch.isdigit())
    params.budget_max = Decimal(digits) if digits else None
    params.city = city if city in repo.CITIES else None
    params.keywords = [w for w in keywords.lower().replace(",", " ").split() if len(w) > 1][:8]
    return params


@router.post("/tasks")
def task_create(request: Request, q: str = Form(""), category: str = Form(""), quantity: str = Form("1"),
                budget: str = Form(""), city: str = Form(""), keywords: str = Form("")):
    user = need_user(request, f"/bot?q={quote(q)}")
    if isinstance(user, RedirectResponse):
        return user
    try:
        task = tk.create(user, tk.TaskIn(params=_task_params(q, category, quantity, budget, city, keywords)))
    except HTTPException as exc:
        return RedirectResponse(f"/tasks?err={quote(str(exc.detail))}", status_code=303)
    return RedirectResponse(f"/tasks/{task.id}", status_code=303)


@router.get("/tasks", response_class=HTMLResponse)
def tasks_page(request: Request):
    user = need_user(request, "/tasks")
    if isinstance(user, RedirectResponse):
        return user
    return render(request, "tasks.html", tasks=tk.list_tasks(user), limit=tk.DAILY_LIMIT,
                  hidden=[x for x in (repo.listing_by_id(i) for i in tk.hidden_ids(user.id)) if x])


@router.get("/tasks/{task_id}", response_class=HTMLResponse)
def task_page(request: Request, task_id: int):
    user = need_user(request, f"/tasks/{task_id}")
    if isinstance(user, RedirectResponse):
        return user
    task = tk.get(user, task_id)
    return render(request, "task.html", task=task, results=tk.results(user, task_id), labels=tk.LABELS,
                  chips=saved_filters(task.params),
                  cities=repo.CITIES, categories=repo.categories())


@router.post("/tasks/{task_id}")
def task_action(request: Request, task_id: int, action: str = Form(""), q: str = Form(""), category: str = Form(""),
                quantity: str = Form("1"), budget: str = Form(""), city: str = Form(""), keywords: str = Form("")):
    user = need_user(request, f"/tasks/{task_id}")
    if isinstance(user, RedirectResponse):
        return user
    if action == "delete":
        tk.remove(user, task_id)
        return RedirectResponse("/tasks", status_code=303)
    if action in ("pause", "resume"):
        tk.update(user, task_id, tk.TaskPatch(active=action == "resume"))
    elif action == "edit":
        params = _task_params(q, category, quantity, budget, city, keywords)
        params.text = q
        params.filters = tk.get(user, task_id).params.filters  # set in the catalog, kept while the words are edited
        tk.update(user, task_id, tk.TaskPatch(params=params))
    return RedirectResponse(f"/tasks/{task_id}", status_code=303)


@router.post("/hidden/{listing_id}")
def hide_listing(request: Request, listing_id: str, back: str = Form("/tasks"), hidden: str = Form("1")):
    user = need_user(request, "/tasks")
    if isinstance(user, RedirectResponse):
        return user
    tk.set_hidden(user, listing_id, hidden == "1")
    return RedirectResponse(safe_path(back), status_code=303)
