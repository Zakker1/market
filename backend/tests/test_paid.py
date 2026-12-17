"""ТЗ 12: closing fee (100/200 ₸, «Продано» free), seller packages and the monthly plan."""
from __future__ import annotations

import secrets

import pytest

from app.core.config import settings
from tests.test_app import API, _post, client, login_as
from tests.test_tz_gaps import _h, _phone


@pytest.fixture
def fees(monkeypatch):
    monkeypatch.setattr(settings, "price_close", 100)
    monkeypatch.setattr(settings, "price_close_multi", 200)


def _pay(token: str, plan: str, listing_id: str | None = None, answer: str = "pay") -> dict:
    body = {"plan": plan, "idempotency_key": secrets.token_hex(8), "listing_id": listing_id}
    r = client.post(f"{API}/payments", json=body, headers=_h(token))
    assert r.status_code == 201, r.text
    return client.post(f"{API}/payments/{r.json()['id']}/test-answer", json={"answer": answer}, headers=_h(token)).json()


def _status(token: str, lid: str, status: str):
    return client.patch(f"{API}/listings/{lid}/status", json={"status": status}, headers=_h(token))


def test_closing_fee_and_free_sold(fees):
    token = login_as(_phone())
    lid = _post(token)["id"]
    assert client.get(f"{API}/payments/closing/{lid}", headers=_h(token)).json() == {"plan": "close", "price": 100}
    r = _status(token, lid, "archived")
    assert r.status_code == 402 and "100 ₸" in r.json()["detail"] and "Продано" in r.json()["detail"]

    # someone else cannot pay for it, the wrong plan is refused, a failed payment changes nothing
    other = login_as(_phone())
    body = {"plan": "close", "idempotency_key": secrets.token_hex(8), "listing_id": lid}
    assert client.post(f"{API}/payments", json=body, headers=_h(other)).status_code == 403
    body |= {"plan": "close_multi"}
    assert client.post(f"{API}/payments", json=body, headers=_h(token)).status_code == 422
    first = client.post(f"{API}/payments", json=body | {"plan": "close", "idempotency_key": "k1" + secrets.token_hex(6)},
                        headers=_h(token)).json()
    second = client.post(f"{API}/payments", json=body | {"plan": "close", "idempotency_key": "k2" + secrets.token_hex(6)},
                         headers=_h(token)).json()
    assert first["id"] == second["id"]  # no second charge for the same closing
    client.post(f"{API}/payments/{first['id']}/test-answer", json={"answer": "fail"}, headers=_h(token))
    assert _pay(token, "close", lid, "fail")["status"] == "failed"
    assert client.get(f"{API}/listings/{lid}", headers=_h(token)).json()["status"] == "active"

    paid = _pay(token, "close", lid)
    assert paid["status"] == "paid" and paid["kind"] == "close" and paid["amount"] == 100
    assert client.get(f"{API}/listings/{lid}", headers=_h(token)).json()["status"] == "archived"
    # restored and closed again: already paid once, so free
    assert _status(token, lid, "active").status_code == 200
    assert _status(token, lid, "archived").status_code == 200

    # «Продано» and archiving after it are free; requests and drafts are free too
    sold = _post(token)["id"]
    assert _status(token, sold, "sold").status_code == 200
    assert _status(token, sold, "archived").status_code == 200
    request = _post(token, direction="buy")["id"]
    assert _status(token, request, "archived").status_code == 200


def test_closing_multi_listing_costs_200(fees):
    token = login_as(_phone())
    lid = _post(token, items=[{"title": "Стул"}, {"title": "Стол"}])["id"]
    assert client.get(f"{API}/payments/closing/{lid}", headers=_h(token)).json() == {"plan": "close_multi",
                                                                                      "price": 200}
    assert _pay(token, "close_multi", lid)["amount"] == 200
    assert client.get(f"{API}/listings/{lid}", headers=_h(token)).json()["status"] == "archived"


def test_admin_price_zero_makes_closing_free(monkeypatch, fees):
    monkeypatch.setattr(settings, "price_close", 0)
    token = login_as(_phone())
    lid = _post(token)["id"]
    assert client.get(f"{API}/payments/closing/{lid}", headers=_h(token)).json() == {"plan": None, "price": 0}
    assert _status(token, lid, "archived").status_code == 200


def test_seller_package_raises_daily_limit_only(monkeypatch):
    monkeypatch.setattr(settings, "daily_publications", 2)
    monkeypatch.setattr(settings, "pack_s_daily", 3)
    token = login_as(_phone())
    _post(token), _post(token)
    body = {"direction": "sale", "title": "Ещё товар", "category": "other", "price": 1, "city": "Алматы"}
    assert client.post(f"{API}/listings", json=body, headers=_h(token)).status_code == 429
    plans = {p["id"]: p for p in client.get(f"{API}/payments/plans").json()["plans"]}
    assert plans["pack_s"]["kind"] == "pack" and plans["pack_s"]["daily"] == 3 and "close" not in plans
    paid = _pay(token, "pack_s")
    assert paid["status"] == "paid" and paid["period_end"]
    access = client.get(f"{API}/payments/access", headers=_h(token)).json()
    assert access["package_daily"] == 3 and access["package_until"]
    listing = client.post(f"{API}/listings", json=body, headers=_h(token)).json()
    assert listing["status"] in ("active", "pending")
    assert client.post(f"{API}/listings", json=body, headers=_h(token)).status_code == 429
    # the same package again continues from the end of the current one
    again = _pay(token, "pack_s")
    assert again["period_start"][:16] == paid["period_end"][:16]


def test_month_plan_on_sale_by_default_and_web_close(fees):
    assert any(p["id"] == "month" and p["price"] == settings.price_month > 0
               for p in client.get(f"{API}/payments/plans").json()["plans"])
    token = login_as(_phone())
    lid = _post(token)["id"]
    client.cookies.set("sauda_session", token)
    try:
        page = client.get(f"/listing/{lid}").text
        assert "Закрыть за 100 ₸" in page and "Продано" in page
        r = client.post(f"/listing/{lid}/close", data={"key": secrets.token_hex(8)}, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"].startswith("/pay/test/")
        r = client.post(r.headers["location"], data={"answer": "pay"}, follow_redirects=False)
        assert r.headers["location"] == f"/listing/{lid}?done=archive"
        assert "Пакет продавца" in client.get("/access").text
    finally:
        client.cookies.clear()
