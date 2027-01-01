"""Search tasks: a confirmed bot request that keeps searching in the background (concept 5.4, BOT-002/003/005/008).

- Up to 20 new tasks a day; editing a task or pausing it does not count.
- Each run compares the matches with what the task already found. A listing is announced when it is new
  to the task or its price or match type changed; unchanged results are never repeated.
- One notification per listing: when it fits several tasks of the same person, the tasks are listed in it.
- Without paid access the tasks pause (kept with their results) and resume after payment.
- Sold, removed and hidden listings drop out of the current results; history is kept 90 days.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select

from ..core import notify, privacy, repo
from ..core.config import settings
from ..core.db import HiddenListingRow, SearchTaskRow, SessionLocal, TaskResultRow, utcnow
from ..core.models import Account, Listing, ListingStatus, MatchType, SearchTaskParams
from . import bot
from .auth import current_account

log = logging.getLogger("sauda.tasks")
router = APIRouter(prefix="/tasks", tags=["tasks"])

DAILY_LIMIT = 20
KEEP_DAYS = 90
LABELS = {MatchType.full: "полное", MatchType.aggregate: "совокупное", MatchType.partial: "частичное",
          MatchType.undetermined: "неопределённое"}


class TaskOut(BaseModel):
    id: int
    name: str
    params: SearchTaskParams
    active: bool
    paused_no_access: bool = False
    created_at: datetime
    last_run_at: datetime | None = None
    results: int = 0


class ResultOut(BaseModel):
    listing: Listing
    match_type: MatchType
    first_seen: datetime
    is_new: bool  # found since the person last opened the task


class TaskIn(BaseModel):
    params: SearchTaskParams
    name: str = Field(default="", max_length=120)


class TaskPatch(BaseModel):
    params: SearchTaskParams | None = None
    name: str | None = Field(default=None, max_length=120)
    active: bool | None = None


def _name(p: SearchTaskParams) -> str:
    return (p.text.strip() or " ".join(p.keywords) or "Поиск")[:120]


def _out(row: SearchTaskRow, count: int, access: bool) -> TaskOut:
    return TaskOut(id=row.id, name=row.name, params=SearchTaskParams.model_validate(row.params), active=row.active,
                   paused_no_access=row.active and not access, created_at=row.created_at,
                   last_run_at=row.last_run_at, results=count)


def _access(account_id: str) -> bool:
    from .payments import has_access

    account = repo.account_by_id(account_id)
    return bool(account and not account.deactivated) and has_access(account)  # deactivation pauses searches


def list_tasks(account: Account) -> list[TaskOut]:
    access = _access(account.id)
    with SessionLocal() as s:
        rows = s.scalars(select(SearchTaskRow).where(SearchTaskRow.account_id == account.id)
                         .order_by(SearchTaskRow.created_at.desc())).all()
        counts = dict(s.execute(select(TaskResultRow.task_id, func.count()).where(
            TaskResultRow.task_id.in_([r.id for r in rows])).group_by(TaskResultRow.task_id)).all())
        return [_out(r, counts.get(r.id, 0), access) for r in rows]


def _own(s, task_id: int, account: Account) -> SearchTaskRow:
    row = s.get(SearchTaskRow, task_id)
    if row is None or row.account_id != account.id:
        raise HTTPException(404, "Задание не найдено")
    return row


def create(account: Account, body: TaskIn) -> TaskOut:
    from .payments import require_access

    require_access(account, "поисковым заданиям")
    since = utcnow() - timedelta(days=1)
    with SessionLocal.begin() as s:
        made = s.scalar(select(func.count()).select_from(SearchTaskRow).where(
            SearchTaskRow.account_id == account.id, SearchTaskRow.created_at >= since)) or 0
        if made >= DAILY_LIMIT:
            raise HTTPException(429, f"Можно создать не больше {DAILY_LIMIT} заданий в сутки. "
                                     "Измените существующее: это не расходует лимит.")
        row = SearchTaskRow(account_id=account.id, name=body.name.strip() or _name(body.params),
                            params=body.params.model_dump(mode="json"))
        s.add(row)
        s.flush()
        task_id = row.id
    run_task(task_id, announce=False)  # the first run fills the results without a burst of notifications
    _seen(task_id)
    return get(account, task_id)


def _seen(task_id: int) -> None:
    with SessionLocal.begin() as s:
        s.get(SearchTaskRow, task_id).updated_at = utcnow()


def get(account: Account, task_id: int) -> TaskOut:
    with SessionLocal() as s:
        row = _own(s, task_id, account)
        count = s.scalar(select(func.count()).select_from(TaskResultRow).where(TaskResultRow.task_id == task_id)) or 0
        return _out(row, count, _access(account.id))


def update(account: Account, task_id: int, body: TaskPatch) -> TaskOut:
    rerun = False
    with SessionLocal.begin() as s:
        row = _own(s, task_id, account)
        if body.params is not None:
            row.params = body.params.model_dump(mode="json")
            s.execute(delete(TaskResultRow).where(TaskResultRow.task_id == task_id))  # new criteria, new results
            rerun = True
        if body.name is not None:
            row.name = body.name.strip() or row.name
        if body.active is not None:
            row.active = body.active
        row.updated_at = utcnow()
    if rerun:
        run_task(task_id, announce=False)
        _seen(task_id)
    return get(account, task_id)


def remove(account: Account, task_id: int) -> None:
    with SessionLocal.begin() as s:
        s.delete(_own(s, task_id, account))


def hidden_ids(account_id: str) -> set[str]:
    with SessionLocal() as s:
        return set(s.scalars(select(HiddenListingRow.listing_id).where(HiddenListingRow.account_id == account_id)))


def set_hidden(account: Account, listing_id: str, hidden: bool) -> None:
    with SessionLocal.begin() as s:
        row = s.get(HiddenListingRow, (account.id, listing_id))
        if hidden and row is None:
            if repo.listing_by_id(listing_id) is None:
                raise HTTPException(404, "Объявление не найдено")
            s.add(HiddenListingRow(account_id=account.id, listing_id=listing_id))
        elif not hidden and row is not None:
            s.delete(row)


def results(account: Account, task_id: int, mark_seen: bool = True) -> list[ResultOut]:
    hidden = hidden_ids(account.id)
    with SessionLocal.begin() as s:
        task = _own(s, task_id, account)
        seen_at = task.updated_at
        rows = s.scalars(select(TaskResultRow).where(TaskResultRow.task_id == task_id)
                         .order_by(TaskResultRow.first_seen.desc())).all()
        out = []
        for r in rows:
            listing = repo.listing_by_id(r.listing_id)
            if listing is None or r.listing_id in hidden or listing.status not in (
                    ListingStatus.active, ListingStatus.reserved):
                continue  # sold, removed or hidden: out of the current results
            out.append(ResultOut(listing=listing, match_type=MatchType(r.match_type), first_seen=r.first_seen,
                                 is_new=r.first_seen > seen_at))
        if mark_seen:
            task.updated_at = utcnow()
    order = list(LABELS)
    out.sort(key=lambda x: (order.index(x.match_type), -x.first_seen.timestamp()))
    return out


# ---------- background runs ----------

def run_task(task_id: int, announce: bool = True) -> list[tuple[str, str]]:
    """Run one task; return (listing_id, task name) for results that are new or changed."""
    with SessionLocal() as s:
        task = s.get(SearchTaskRow, task_id)
        if task is None:
            return []
        owner, name, params = task.account_id, task.name, SearchTaskParams.model_validate(task.params)
    hidden = hidden_ids(owner)
    found: dict[str, tuple[MatchType, Listing]] = {}
    for m in bot.find_matches(params):
        if m.type == MatchType.undetermined:
            continue  # not announced: the bot is not sure enough
        for x in m.listings:
            if x.owner_id != owner and x.id not in hidden and x.id not in found:
                found[x.id] = (m.type, x)
    changed: list[tuple[str, str]] = []
    now = utcnow()
    with SessionLocal.begin() as s:
        known = {r.listing_id: r for r in s.scalars(select(TaskResultRow).where(TaskResultRow.task_id == task_id))}
        for lid, (kind, x) in found.items():
            row = known.get(lid)
            if row is None:
                s.add(TaskResultRow(task_id=task_id, listing_id=lid, match_type=kind.value, price=x.price,
                                    first_seen=now, last_seen=now))
                changed.append((lid, name))
            else:
                if row.match_type != kind.value or row.price != x.price:
                    changed.append((lid, name))
                row.match_type, row.price, row.last_seen = kind.value, x.price, now
        s.get(SearchTaskRow, task_id).last_run_at = now
    return changed if announce else []


STALE_TEXT = {
    30: "Объявлению «{t}» 30 дней. Если оно ещё актуально, подтвердите это на странице объявления.",
    45: "Объявлению «{t}» 45 дней без подтверждения. Через 15 дней оно опустится ниже в поиске.",
    60: "Объявление «{t}» не подтверждалось 60 дней: оно показывается ниже актуальных и не попадает в подборки "
        "бота. Подтвердите актуальность, чтобы вернуть его на место.",
}


def weekly_digest(force: bool = False) -> int:
    """On Mondays (Kazakhstan time): one summary per person of favourites that are now cheaper than when saved.
    Returns how many summaries were sent. `force` skips the weekday check (tests, manual runs)."""
    from ..core.db import FavoriteRow, ListingRow, NotificationRow
    from ..core.repo import _kz_day

    today = _kz_day(utcnow())
    if not force and today.weekday() != 0:
        return 0
    year, week, _ = today.isocalendar()
    key = f"digest:{year}-W{week:02d}"
    with SessionLocal() as s:
        rows = s.execute(select(FavoriteRow.account_id, ListingRow.id, ListingRow.title, ListingRow.price,
                                FavoriteRow.price_at_add)
                         .join(ListingRow, ListingRow.id == FavoriteRow.listing_id)
                         .where(ListingRow.status.in_(("active", "reserved")), FavoriteRow.price_at_add.is_not(None),
                                ListingRow.price < FavoriteRow.price_at_add)).all()
        done = set(s.scalars(select(NotificationRow.account_id).where(NotificationRow.dedup_key == key)))
    cheaper: dict[str, list[tuple]] = {}
    for account_id, lid, title, price, was in rows:
        if account_id not in done:
            cheaper.setdefault(account_id, []).append((lid, title, price, was))
    for account_id, items in cheaper.items():
        items.sort(key=lambda x: x[2] / x[3])  # the biggest drop first
        lines = [f"{t}: {int(was):,} → {int(p):,} ₸".replace(",", " ") for _, t, p, was in items[:3]]
        more = f" и ещё {len(items) - 3}" if len(items) > 3 else ""
        notify.notify(account_id, "digest", f"Подешевело в избранном: {len(items)}", "; ".join(lines) + more,
                      "/favorites", dedup_key=key)
    return len(cheaper)


def housekeeping() -> None:
    """Daily chores of the background loop: scheduled erasures, relevance reminders, old view history."""
    privacy.erase_due()  # accounts whose 30 days to cancel deletion have passed
    for owner, lid, title, days in repo.stale_due():  # ADV-007
        notify.notify(owner, "listing", "Объявление ещё актуально?", STALE_TEXT[days].format(t=title),
                      f"/listing/{lid}", dedup_key=f"stale:{lid}:{days}")
    repo.purge_history()  # USER-002: 90 days
    from . import shipping
    from .orders import auto_release

    shipping.sync()  # where the parcels of the delivery company are
    auto_release()  # safe deal: shipped orders with no code and no complaint after 14 days
    weekly_digest()


def run_all() -> int:
    """One pass over all active tasks of people with access. Returns the number of notifications sent."""
    purge()
    try:
        housekeeping()
    except Exception:
        log.exception("housekeeping failed")
    with SessionLocal() as s:
        tasks = s.execute(select(SearchTaskRow.id, SearchTaskRow.account_id).where(SearchTaskRow.active)).all()
    per_person: dict[str, dict[str, list[str]]] = {}
    access: dict[str, bool] = {}
    for task_id, owner in tasks:
        if owner not in access:
            access[owner] = _access(owner)
        if not access[owner]:
            continue  # paused until the person pays again; tasks and results are kept
        for lid, name in run_task(task_id):
            per_person.setdefault(owner, {}).setdefault(lid, []).append(name)
    sent = 0
    for owner, listings in per_person.items():
        for lid, names in listings.items():
            listing = repo.listing_by_id(lid)
            if listing is None:
                continue
            body = f"{listing.title}, {listing.price:,.0f} ₸. ".replace(",", " ")
            body += ("Задание: «" + names[0] + "»") if len(names) == 1 else "Задания: " + ", ".join(
                f"«{n}»" for n in names)
            notify.notify(owner, "search", "Новое совпадение по поиску", body, f"/listing/{lid}",
                          dedup_key=f"match:{lid}")
            sent += 1
    return sent


def purge() -> None:
    cutoff = utcnow() - timedelta(days=KEEP_DAYS)
    with SessionLocal.begin() as s:
        s.execute(delete(TaskResultRow).where(TaskResultRow.last_seen < cutoff))


async def loop() -> None:
    """Started from the app lifespan; one pass every `tasks_interval_sec` seconds."""
    while True:
        await asyncio.sleep(settings.tasks_interval_sec)
        try:
            sent = await asyncio.to_thread(run_all)
            if sent:
                log.info("search tasks: %s notifications", sent)
        except Exception:  # a failed pass must not stop the loop
            log.exception("search tasks pass failed")


# ---------- API ----------

@router.get("", response_model=list[TaskOut])
def api_list(account: Account = Depends(current_account)):
    return list_tasks(account)


@router.post("", response_model=TaskOut, status_code=201)
def api_create(body: TaskIn, account: Account = Depends(current_account)):
    return create(account, body)


@router.get("/hidden", response_model=list[str])
def api_hidden(account: Account = Depends(current_account)):
    return sorted(hidden_ids(account.id))


@router.put("/hidden/{listing_id}")
def api_hide(listing_id: str, account: Account = Depends(current_account)):
    set_hidden(account, listing_id, True)
    return {"ok": True}


@router.delete("/hidden/{listing_id}")
def api_unhide(listing_id: str, account: Account = Depends(current_account)):
    set_hidden(account, listing_id, False)
    return {"ok": True}


@router.get("/{task_id}", response_model=TaskOut)
def api_get(task_id: int, account: Account = Depends(current_account)):
    return get(account, task_id)


@router.patch("/{task_id}", response_model=TaskOut)
def api_update(task_id: int, body: TaskPatch, account: Account = Depends(current_account)):
    return update(account, task_id, body)


@router.delete("/{task_id}", status_code=204)
def api_delete(task_id: int, account: Account = Depends(current_account)):
    remove(account, task_id)


@router.get("/{task_id}/results", response_model=list[ResultOut])
def api_results(task_id: int, account: Account = Depends(current_account)):
    return results(account, task_id)
