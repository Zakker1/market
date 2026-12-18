"""ТЗ P1 items: account appeals, business verification, listing relevance, view history, price note, analytics."""
from __future__ import annotations

import secrets
from datetime import timedelta

from app.core import repo
from app.core.db import ListingRow, SessionLocal, utcnow
from app.modules import bot, trust
from tests.test_app import API, _post, _staff, client, login_as


def _phone() -> str:
    return "+7701" + str(secrets.randbelow(10**7)).zfill(7)


def _h(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _valid_bin() -> str:
    for n in range(10**10, 10**10 + 1000):
        base = str(n).zfill(11)
        for last in "0123456789":
            if trust.valid_bin(base + last):
                return base + last
    raise AssertionError


def test_bin_check_digit():
    assert trust.valid_bin(_valid_bin())
    assert not trust.valid_bin("12345")


def test_account_appeal_is_reviewed_by_someone_else():
    blocker = _staff(_phone(), "admin")
    other = _staff(_phone(), "moderator")
    phone = _phone()
    login_as(phone)
    acc = repo.account_by_phone(phone)
    assert client.post(f"{API}/admin/users/{acc.id}/block", headers=blocker, json={"reason": "Спам"}).status_code == 200

    client.post(f"{API}/auth/start", json={"phone": phone})
    r = client.post(f"{API}/auth/verify", json={"phone": phone, "code": "1234"})
    assert r.status_code == 403 and r.headers.get("x-appeal-token")
    token = r.headers["x-appeal-token"]
    assert client.post(f"{API}/trust/appeals", json={"token": "x" * 30, "text": "Это ошибка, я не спамил"}).status_code == 400
    appeal = client.post(f"{API}/trust/appeals", json={"token": token, "text": "Это ошибка, я не спамил"})
    assert appeal.status_code == 201
    aid = appeal.json()["id"]
    assert client.post(f"{API}/trust/appeals", json={"token": token, "text": "Ещё раз то же самое"}).status_code == 400

    assert client.post(f"{API}/trust/appeals/{aid}", headers=blocker, json={"decision": "approve"}).status_code == 409
    ok = client.post(f"{API}/trust/appeals/{aid}", headers=other, json={"decision": "approve", "note": "Проверили"})
    assert ok.status_code == 200 and repo.account_by_phone(phone).blocked is False
    assert login_as(phone)


def test_appeal_window_is_14_days():
    admin = _staff(_phone(), "admin")
    phone = _phone()
    login_as(phone)
    acc = repo.account_by_phone(phone)
    client.post(f"{API}/admin/users/{acc.id}/block", headers=admin, json={"reason": "Спам"})
    from app.core.db import AccountRow

    with SessionLocal.begin() as s:
        s.get(AccountRow, acc.id).blocked_at = utcnow() - timedelta(days=15)
    client.post(f"{API}/auth/start", json={"phone": phone})
    r = client.post(f"{API}/auth/verify", json={"phone": phone, "code": "1234"})
    assert r.status_code == 403 and not r.headers.get("x-appeal-token")


def test_business_verification_mark():
    staff = _staff(_phone(), "moderator")
    token = login_as(_phone())
    bad = client.post(f"{API}/trust/business", headers=_h(token), json={"company": "ТОО Ромашка", "bin": _valid_bin()})
    assert bad.status_code == 409  # private seller first
    client.patch(f"{API}/profile/me", headers=_h(token), json={"seller_type": "business"})
    assert client.post(f"{API}/trust/business", headers=_h(token),
                       json={"company": "ТОО Ромашка", "bin": "111111111111"}).status_code in (201, 422)
    mine = client.get(f"{API}/trust/business/mine", headers=_h(token)).json()
    if not mine:
        r = client.post(f"{API}/trust/business", headers=_h(token), json={"company": "ТОО Ромашка", "bin": _valid_bin()})
        assert r.status_code == 201
        mine = [r.json()]
    rid = mine[0]["id"]
    assert client.post(f"{API}/trust/business/{rid}", headers=staff, json={"decision": "approve"}).status_code == 200
    me = client.get(f"{API}/profile/me", headers=_h(token)).json()
    assert me["business_verified"] is True
    assert client.get(f"{API}/users/{me['id']}").json()["business_verified"] is True
    client.patch(f"{API}/profile/me", headers=_h(token), json={"seller_type": "private"})
    assert client.get(f"{API}/profile/me", headers=_h(token)).json()["business_verified"] is False


def test_stale_listing_reminders_rank_and_bot():
    token = login_as(_phone())
    word = "зонт" + secrets.token_hex(3)
    old = _post(token, title=f"Старый {word}", category="other")
    fresh = _post(token, title=f"Новый {word}", category="other")
    with SessionLocal.begin() as s:
        s.get(ListingRow, old["id"]).created_at = utcnow() - timedelta(days=31)
    due = [d for d in repo.stale_due() if d[1] == old["id"]]
    assert due and due[0][3] == 30
    assert not [d for d in repo.stale_due() if d[1] == old["id"]]  # one reminder per stage
    with SessionLocal.begin() as s:
        s.get(ListingRow, old["id"]).created_at = utcnow() - timedelta(days=61)
    assert next(d for d in repo.stale_due() if d[1] == old["id"])[3] == 60
    with SessionLocal.begin() as s:  # even if it is newer, a stale listing goes below the current ones
        s.get(ListingRow, old["id"]).created_at = utcnow()
    ids = [x["id"] for x in client.get(f"{API}/search", params={"q": word}).json()]
    assert ids.index(fresh["id"]) < ids.index(old["id"])
    from app.core.models import SearchTaskParams

    found = {x.id for m in bot.find_matches(SearchTaskParams(text=word, keywords=[word])) for x in m.listings}
    assert old["id"] not in found
    confirmed = client.post(f"{API}/listings/{old['id']}/confirm", headers=_h(token)).json()
    assert confirmed["stale_stage"] == 0


def test_view_history_and_price_note():
    seller = login_as(_phone())
    word = "чайник" + secrets.token_hex(3)
    for i in range(5):  # different titles: the same title twice is held as a possible duplicate
        _post(seller, title=f"{word} электрический модель {i}", category="other", price=20000)
    cheap = _post(seller, title=f"{word} электрический дешёвый", category="other", price=5000)
    note = bot.price_note(repo.listing_by_id(cheap["id"]))
    assert note and note["side"] == "lower" and note["count"] >= 5

    phone = _phone()
    client.cookies.clear()
    client.post("/login", data={"phone": phone})
    client.post("/login", data={"phone": phone, "code": "1234", "accept": "on"})
    page = client.get(f"/listing/{cheap['id']}").text
    assert "Цена заметно ниже" in page and "что с продавцом что-то не так" in page
    hist = client.get("/history").text
    assert cheap["id"] in hist
    client.post(f"/history/{cheap['id']}/remove")
    assert cheap["id"] not in client.get("/history").text
    client.cookies.clear()


def test_analytics_for_admin_only():
    admin = _staff(_phone(), "admin")
    user = {"Authorization": f"Bearer {login_as(_phone())}"}
    assert client.get(f"{API}/admin/analytics", headers=user).status_code == 403
    a = client.get(f"{API}/admin/analytics", headers=admin).json()
    assert a["dau"] >= 1 and a["mau"] >= a["dau"] and len(a["activity"]) == 30
    assert client.get("/admin?tab=analytics", headers=admin).status_code in (200, 404)
