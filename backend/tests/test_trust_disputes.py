"""Verified seller via eGov, reviews only by receipt code, and disputes with a moderator decision."""
from __future__ import annotations

from datetime import date

from app.core import egov, repo
from app.core.db import PaymentEventRow, SessionLocal
from tests.test_app import API, _bought_with_code, _post, client, login_as
from tests.test_orders import _last_code, _listing_status, _pay
from tests.test_tz_gaps import _h, _phone


def _iin(born: date, century_digit: int, serial: str = "0123") -> str:
    """A valid test IIN: YYMMDD + century/gender digit + serial + check digit."""
    for tail in range(10000):
        body = f"{born:%y%m%d}{century_digit}{(int(serial) + tail) % 10000:04d}"
        d = [int(c) for c in body]
        check = sum(a * b for a, b in zip(d, egov.WEIGHTS_1)) % 11
        if check == 10:
            check = sum(a * b for a, b in zip(d, egov.WEIGHTS_2)) % 11
        if check != 10:
            return body + str(check)
    raise AssertionError


def _staff(phone: str) -> str:
    token = login_as(phone)
    repo.set_role(phone, "moderator")
    return token


def test_iin_checks():
    iin = _iin(date(1990, 5, 17), 3)
    assert egov.birth_date(iin) == date(1990, 5, 17)
    assert egov.birth_date(iin[:-1] + str((int(iin[-1]) + 1) % 10)) is None  # wrong check digit
    assert egov.birth_date("12345") is None and egov.birth_date("9013") is None
    assert egov.age(date(2010, 1, 1), date(2026, 12, 18)) == 16


def test_verified_seller_via_egov_stub_and_one_iin_per_account():
    seller = login_as(_phone())
    me = client.get(f"{API}/profile/me", headers=_h(seller)).json()["id"]
    assert client.get(f"{API}/users/{me}").json()["verified_seller"] is False
    check = client.post(f"{API}/identity", json={"method": "egov"}, headers=_h(seller)).json()
    assert check["status"] == "pending" and check["url"] == f"/identity/egov/{check['id']}"
    iin = _iin(date(1991, 2, 3), 3)
    client.cookies.set("sauda_session", seller)
    try:
        assert "eGov Mobile" in client.get(check["url"]).text
        r = client.post(check["url"], data={"iin": iin, "ok": "1"}, follow_redirects=False)
        assert r.status_code == 303
    finally:
        client.cookies.clear()
    p = client.get(f"{API}/users/{me}").json()
    assert p["verified_seller"] and p["identity_verified"]
    assert iin not in str(client.get(f"{API}/identity", headers=_h(seller)).json())  # the IIN is not kept

    other = login_as(_phone())  # the same IIN cannot verify a second account
    c2 = client.post(f"{API}/identity", json={"method": "egov"}, headers=_h(other)).json()
    client.cookies.set("sauda_session", other)
    try:
        client.post(c2["url"], data={"iin": iin, "ok": "1"})
    finally:
        client.cookies.clear()
    res = client.get(f"{API}/identity", headers=_h(other)).json()[0]
    assert res["status"] == "rejected" and "другом аккаунте" in res["note"]

    kid = login_as(_phone())  # under 18
    c3 = client.post(f"{API}/identity", json={"method": "egov"}, headers=_h(kid)).json()
    client.cookies.set("sauda_session", kid)
    try:
        client.post(c3["url"], data={"iin": _iin(date(2012, 1, 1), 5), "ok": "1"})
    finally:
        client.cookies.clear()
    assert "18 лет" in client.get(f"{API}/identity", headers=_h(kid)).json()[0]["note"]


def test_review_only_after_receipt_code():
    seller, buyer_phone = login_as(_phone()), _phone()
    buyer = login_as(buyer_phone)
    # QR in person and auto-release do not give a review; only the code does
    lid = _post(seller, price=5000)["id"]
    token = client.get(f"{API}/orders/qr/{lid}", headers=_h(seller)).json()["url"].split("qr=")[1]
    o = client.post(f"{API}/orders", json={"listing_id": lid, "method": "qr", "qr": token}, headers=_h(buyer)).json()
    o = _pay(buyer, o)
    assert o["status"] == "completed" and not o["can_review"]
    assert client.put(f"{API}/orders/{o['id']}/review", json={"rating": 5}, headers=_h(buyer)).status_code == 403
    assert client.put(f"{API}/listings/{lid}/review", json={"rating": 5}, headers=_h(buyer)).status_code == 403

    oid = _bought_with_code(seller, buyer, buyer_phone)
    assert client.put(f"{API}/orders/{oid}/review", json={"rating": 4, "text": "ok"},
                      headers=_h(seller)).status_code == 403  # the seller is not the buyer
    r = client.put(f"{API}/orders/{oid}/review", json={"rating": 4, "text": "Всё дошло"}, headers=_h(buyer))
    assert r.status_code == 200 and r.json()["review_rating"] == 4


def _paid_remote(seller: str, buyer: str, price: int = 20000) -> tuple[str, dict]:
    lid = _post(seller, delivery=True, price=price)["id"]
    order = client.post(f"{API}/orders", json={"listing_id": lid}, headers=_h(buyer)).json()
    return lid, _pay(buyer, order)


def test_dispute_refund_by_moderator():
    seller, buyer = login_as(_phone()), login_as(_phone())
    lid, o = _paid_remote(seller, buyer)
    client.post(f"{API}/orders/{o['id']}/ship", json={"tracking": "KZ1"}, headers=_h(seller))
    r = client.post(f"{API}/orders/{o['id']}/dispute", json={"reason": "not_received", "text": "Посылки нет"},
                    headers=_h(buyer))
    assert r.status_code == 200 and r.json()["status"] == "disputed" and r.json()["actions"] == ["withdraw"]
    assert client.post(f"{API}/orders/{o['id']}/receive", json={"code": "123456"}, headers=_h(buyer)).status_code == 409
    d = client.get(f"{API}/orders/{o['id']}/dispute", headers=_h(seller)).json()
    assert d["reason_name"] == "Товар не пришёл" and d["role"] == "seller" and not d["can_decide"]
    d = client.post(f"{API}/orders/{o['id']}/dispute/messages", json={"text": "Отправил, вот трек KZ1"},
                    headers=_h(seller)).json()
    assert d["status"] == "answered" and [m["role"] for m in d["messages"]] == ["buyer", "seller"]
    stranger = login_as(_phone())
    assert client.get(f"{API}/orders/{o['id']}/dispute", headers=_h(stranger)).status_code == 404
    assert client.post(f"{API}/admin/disputes/{o['id']}/decision", json={"decision": "refund"},
                       headers=_h(buyer)).status_code == 403

    mod = _staff(_phone())
    queue = client.get(f"{API}/admin/disputes", headers=_h(mod)).json()
    assert any(x["order_id"] == o["id"] and x["can_decide"] for x in queue)
    d = client.post(f"{API}/admin/disputes/{o['id']}/decision", json={"decision": "refund", "note": "Трек пустой"},
                    headers=_h(mod)).json()
    assert d["status"] == "resolved" and d["refund_amount"] == 20000
    o2 = client.get(f"{API}/orders/{o['id']}", headers=_h(buyer)).json()
    assert o2["status"] == "refunded" and not o2["can_review"]
    assert _listing_status(seller, lid) == "active"
    assert client.post(f"{API}/admin/disputes/{o['id']}/decision", json={"decision": "release"},
                       headers=_h(mod)).status_code == 409  # decided once
    titles = [n["title"] for n in client.get(f"{API}/notifications", headers=_h(buyer)).json()]
    assert "Решение по спору" in titles


def test_dispute_partial_release_and_withdraw():
    seller, buyer_phone = login_as(_phone()), _phone()
    buyer = login_as(buyer_phone)
    mod = _staff(_phone())
    lid, o = _paid_remote(seller, buyer, 30000)
    client.post(f"{API}/orders/{o['id']}/dispute", json={"reason": "damaged", "text": "Царапина"}, headers=_h(buyer))
    bad = client.post(f"{API}/admin/disputes/{o['id']}/decision", json={"decision": "partial", "refund_amount": 30000},
                      headers=_h(mod))
    assert bad.status_code == 422
    d = client.post(f"{API}/admin/disputes/{o['id']}/decision", json={"decision": "partial", "refund_amount": 5000},
                    headers=_h(mod)).json()
    assert d["decision"] == "partial" and d["refund_amount"] == 5000
    assert client.get(f"{API}/orders/{o['id']}", headers=_h(buyer)).json()["status"] == "completed"
    assert _listing_status(seller, lid) == "sold"
    with SessionLocal() as s:
        kinds = [e.kind for e in s.query(PaymentEventRow).filter_by(payment_id=o["payment_id"])]
    assert "partial_refund" in kinds

    # withdrawn: the order goes back to shipped, the code still works
    _, o = _paid_remote(seller, buyer)
    client.post(f"{API}/orders/{o['id']}/ship", json={}, headers=_h(seller))
    client.post(f"{API}/orders/{o['id']}/dispute", json={"text": "Пока не пришло"}, headers=_h(buyer))
    w = client.post(f"{API}/orders/{o['id']}/dispute/withdraw", headers=_h(buyer)).json()
    assert w["status"] == "withdrawn"
    assert client.get(f"{API}/orders/{o['id']}", headers=_h(buyer)).json()["status"] == "shipped"
    done = client.post(f"{API}/orders/{o['id']}/receive", json={"code": _last_code(buyer_phone)}, headers=_h(buyer))
    assert done.json()["status"] == "completed" and done.json()["can_review"]


def test_moderator_cannot_decide_own_dispute():
    seller_phone = _phone()
    seller = _staff(seller_phone)  # a moderator who also sells
    buyer = login_as(_phone())
    _, o = _paid_remote(seller, buyer)
    client.post(f"{API}/orders/{o['id']}/dispute", json={"text": "Не то"}, headers=_h(buyer))
    r = client.post(f"{API}/admin/disputes/{o['id']}/decision", json={"decision": "release"}, headers=_h(seller))
    assert r.status_code == 409


def test_dispute_web_pages():
    seller, buyer = login_as(_phone()), login_as(_phone())
    mod = _staff(_phone())
    _, o = _paid_remote(seller, buyer)
    client.cookies.set("sauda_session", buyer)
    try:
        r = client.post(f"/order/{o['id']}/dispute", data={"reason": "not_as_described", "text": "Другой цвет"},
                        follow_redirects=False)
        assert r.status_code == 303
        page = client.get(f"/order/{o['id']}").text
        assert "Другой цвет" in page and "Отозвать жалобу" in page
        client.post(f"/order/{o['id']}/dispute-message", data={"text": "Фото приложу в чате"})
    finally:
        client.cookies.clear()
    client.cookies.set("sauda_session", mod)
    try:
        page = client.get("/moderation").text
        assert "Споры по заказам" in page and "Другой цвет" in page and "Фото приложу в чате" in page
        r = client.post(f"/moderation/dispute/{o['id']}", data={"decision": "refund", "note": "ok"},
                        follow_redirects=False)
        assert r.status_code == 303 and "done" in r.headers["location"]
    finally:
        client.cookies.clear()
    assert client.get(f"{API}/orders/{o['id']}", headers=_h(buyer)).json()["status"] == "refunded"


def test_egov_stub_from_the_app():
    token = login_as(_phone())
    c = client.post(f"{API}/identity", json={"method": "egov"}, headers=_h(token)).json()
    r = client.post(f"{API}/identity/{c['id']}/egov-stub", json={"iin": _iin(date(1985, 7, 9), 3)}, headers=_h(token))
    assert r.status_code == 200 and r.json()["status"] == "verified"
    stranger = login_as(_phone())
    assert client.post(f"{API}/identity/{c['id']}/egov-stub", json={"iin": "1"}, headers=_h(stranger)).status_code == 404
