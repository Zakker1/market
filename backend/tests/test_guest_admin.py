"""USER-001 guest favorites that join the account after sign-in."""
from __future__ import annotations

from tests.test_app import API, _post, client, login_as
from tests.test_tz_gaps import _h, _phone


def test_guest_favorites_merge_without_duplicates():
    seller = login_as(_phone())
    a, b, own = _post(seller), _post(seller), None
    fan_phone = _phone()
    fan = login_as(fan_phone)
    own = _post(fan)
    client.put(f"{API}/favorites/{a['id']}", json={}, headers=_h(fan))  # already saved on another device

    ids = [a["id"], b["id"], b["id"], own["id"], "missing-id", ""]
    r = client.post(f"{API}/favorites/merge", json={"listing_ids": ids}, headers=_h(fan))
    assert r.status_code == 200 and r.json()["added"] == 1
    assert set(r.json()["ids"]) == {a["id"], b["id"]}
    assert len(client.get(f"{API}/favorites", headers=_h(fan)).json()) == 2
    assert client.post(f"{API}/favorites/merge", json={"listing_ids": ["x"] * 201}, headers=_h(fan)).status_code == 422
    assert client.post(f"{API}/favorites/merge", json={"listing_ids": []}).status_code == 401


def test_web_guest_favorites_page_and_merge():
    seller = login_as(_phone())
    listing = _post(seller)
    page = client.get("/favorites")
    assert page.status_code == 200 and "data-guest-favs" in page.text  # guests see the page, filled by app.js
    cards = client.get(f"/favorites/cards?ids={listing['id']},nope").text
    assert listing["title"] in cards and cards.count("data-fav-item") == 1
    assert client.post("/favorites/merge", data={"ids": listing["id"]}).status_code == 401

    client.cookies.set("sauda_session", login_as(_phone()))
    try:
        r = client.post("/favorites/merge", data={"ids": f"{listing['id']},{listing['id']}"},
                        headers={"x-requested-with": "fetch"})
        assert r.json()["added"] == 1 and listing["id"] in r.json()["ids"]
        assert "data-signed-in" in client.get("/favorites").text
        assert listing["title"] in client.get("/favorites").text
    finally:
        client.cookies.clear()


# ---------- ADM-002: characteristics, filters and tariffs edited in the admin panel ----------

def _staff(role: str) -> str:
    from app.core import repo

    phone = _phone()
    token = login_as(phone)
    repo.set_role(phone, role)
    return token


def test_admin_edits_attributes_with_history_and_reset():
    from app.core import repo

    admin, moderator = _staff("admin"), _staff("moderator")
    body = {"attributes": {"  Бренд ": ["Apple", "Apple", "Samsung"], "Модель": None, "Цвет": []}}
    assert client.put(f"{API}/admin/categories/phones/attributes", json=body, headers=_h(moderator)).status_code == 403
    r = client.put(f"{API}/admin/categories/phones/attributes", json=body, headers=_h(admin))
    assert r.status_code == 200, r.text
    assert r.json()["attributes"] == ["Бренд", "Модель", "Цвет"]
    assert r.json()["options"] == {"Бренд": ["Apple", "Samsung"]}
    assert client.put(f"{API}/admin/categories/phones/attributes", json={"attributes": {"x" * 41: None}},
                      headers=_h(admin)).status_code == 422
    assert client.put(f"{API}/admin/categories/nope/attributes", json=body, headers=_h(admin)).status_code == 404

    # start-up sync keeps the admin's set, the reset brings the built-in one back
    from app.core.db import SessionLocal
    with SessionLocal.begin() as s:
        repo.sync_categories(s)
    assert repo.category_by_slug("phones").options == {"Бренд": ["Apple", "Samsung"]}
    entries = client.get(f"{API}/admin/audit?action=category.attributes&target_id=phones", headers=_h(admin)).json()
    assert entries and entries[0]["actor_id"] and "Память" in entries[0]["data"]["from"]
    r = client.delete(f"{API}/admin/categories/phones/attributes", headers=_h(admin))
    assert "Память" in r.json()["attributes"] and not repo.category_attrs_custom("phones")


def test_admin_tariffs_with_history(monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "price_month", 0)
    admin, moderator = _staff("admin"), _staff("moderator")
    assert client.get(f"{API}/admin/tariffs", headers=_h(moderator)).status_code == 403
    assert client.put(f"{API}/admin/tariffs/day", json={"price": -1}, headers=_h(admin)).status_code == 422
    assert client.put(f"{API}/admin/tariffs/vip", json={"price": 1}, headers=_h(admin)).status_code == 404
    monkeypatch.setattr(settings, "paywall_enabled", True)
    assert client.put(f"{API}/admin/tariffs/day", json={"price": 0}, headers=_h(admin)).status_code == 409
    monkeypatch.setattr(settings, "paywall_enabled", False)
    try:
        assert client.put(f"{API}/admin/tariffs/month", json={"price": 900}, headers=_h(admin)).status_code == 200
        plans = {p["id"]: p["price"] for p in client.get(f"{API}/payments/plans").json()["plans"]}
        assert plans["month"] == 900
        month = next(t for t in client.get(f"{API}/admin/tariffs", headers=_h(admin)).json() if t["plan"] == "month")
        assert month == {"plan": "month", "name": month["name"], "price": 900, "default": 0, "custom": True}
        log = client.get(f"{API}/admin/audit?action=tariff.set&target_id=month", headers=_h(admin)).json()
        assert log[0]["data"] == {"from": 0, "to": 900}
    finally:  # other tests set prices through settings: leave no override behind
        from app.core.db import SessionLocal, TariffRow
        with SessionLocal.begin() as s:
            s.query(TariffRow).delete()


def test_admin_dicts_page():
    admin = _staff("admin")
    client.cookies.set("sauda_session", admin)
    try:
        page = client.get("/admin?tab=dicts&cat=laptops").text
        assert "Справочники и тарифы" in page and "Бренд: Apple, Lenovo" in page and "Тарифы" in page
        r = client.post("/admin/categories/laptops/attributes", data={"text": "Бренд: Apple, Lenovo\nМодель"},
                        follow_redirects=False)
        assert r.status_code == 303 and "done=" in r.headers["location"]
        page = client.get("/admin?tab=dicts&cat=laptops").text
        assert "Вернуть набор из кода" in page and "Характеристики категории" in page
        client.post("/admin/categories/laptops/attributes", data={"mode": "reset"})
        assert "Процессор" in client.get("/admin?tab=dicts&cat=laptops").text
        r = client.post("/admin/tariffs/day", data={"price": "abc"}, follow_redirects=False)
        assert "err=" in r.headers["location"]
    finally:
        client.cookies.clear()
