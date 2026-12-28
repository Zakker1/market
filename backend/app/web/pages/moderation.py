"""Moderation queue: cases, disputes, trust checks."""
from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from ...core import repo
from ...core.rbac import Perm, can
from ...modules import moderation as mod
from ...modules import trust
from ..ui import render, user_of

router = APIRouter(include_in_schema=False)


CASE_KINDS = {"auto": "Автопроверка", "report": "Жалоба", "appeal": "Апелляция"}


@router.get("/moderation", response_class=HTMLResponse)
def moderation_page(request: Request):
    user = user_of(request)
    if not user:
        return RedirectResponse("/login?next=/moderation", status_code=303)
    if user.role_pending:
        return RedirectResponse("/admin/2fa?next=/moderation", status_code=303)
    if not can(user, Perm.moderate):
        raise HTTPException(404)
    items = [(c, repo.listing_by_id(c.listing_id)) for c in repo.cases(status="open")]
    from ...modules import disputes

    return render(request, "moderation.html", items=[(c, x) for c, x in items if x], kinds=CASE_KINDS,
                  appeals=trust.appeals(), business=trust.business_requests(), disputes=disputes.queue(user))


@router.post("/moderation/dispute/{order_id}")
def dispute_resolve(request: Request, order_id: str, decision: str = Form(...), refund_amount: int = Form(0),
                    note: str = Form(""), text: str = Form("")):
    """A moderator writes in a dispute or decides it: refund, release or partial."""
    from ...modules import disputes

    user = user_of(request)
    if not can(user, Perm.moderate):
        raise HTTPException(404)
    try:
        if decision == "message":
            disputes.write(user, order_id, text)
        elif decision in ("refund", "release", "partial"):
            disputes.decide(user, order_id, disputes.DecisionIn(decision=decision, refund_amount=max(refund_amount, 0),
                                                                note=note[:1000]))
        else:
            raise HTTPException(404)
    except HTTPException as exc:
        if exc.status_code == 404:
            raise
        return RedirectResponse(f"/moderation?err={quote(str(exc.detail))}#disputes", status_code=303)
    return RedirectResponse("/moderation?done=1#disputes", status_code=303)


@router.post("/moderation/{kind}/{item_id}")
def trust_resolve(request: Request, kind: str, item_id: int, decision: str = Form(...), note: str = Form("")):
    """Account appeals (PROF-004) and business checks (ID-003) from the moderation page."""
    user = user_of(request)
    if not can(user, Perm.moderate) or kind not in ("appeal", "business") or decision not in ("approve", "reject"):
        raise HTTPException(404)
    body = trust.Decision(decision=decision, note=note[:1000])
    try:
        (trust.decide_appeal if kind == "appeal" else trust.decide_business)(item_id, body, user)
    except HTTPException as exc:
        return RedirectResponse(f"/moderation?err={quote(str(exc.detail))}#{kind}", status_code=303)
    return RedirectResponse(f"/moderation?done=1#{kind}", status_code=303)


@router.post("/moderation/{case_id}")
def moderation_resolve(request: Request, case_id: int, decision: str = Form(...), note: str = Form("")):
    user = user_of(request)
    if not can(user, Perm.moderate):
        raise HTTPException(404)
    case = repo.case_by_id(case_id)
    if case is None or decision not in ("approve", "reject", "dismiss"):
        raise HTTPException(404)
    try:
        mod.resolve(case, mod.ResolveIn(decision=decision, note=note[:1000]), user)
    except HTTPException as exc:
        return RedirectResponse(f"/moderation?err={quote(str(exc.detail))}", status_code=303)
    return RedirectResponse("/moderation?done=1", status_code=303)
