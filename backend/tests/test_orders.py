"""Safe deal: «Купить» in one tap, QR from the seller, SMS invoice, «Отправлено» and the receipt code."""
from __future__ import annotations

import re
from datetime import timedelta

from app.core import channels
from app.core.db import ListingRow, OrderRow, SessionLocal
from tests.test_app import API, _post, client, login_as
from tests.test_tz_gaps import _h, _phone


def _pay(token: str, order: dict, answer: str = "pay") -> dict:
    pid = order["payment_id"]
    assert order["checkout_url"].endswith(pid)
    r = client.post(f"{API}/payments/{pid}/test-answer", json={"answer": answer}, headers=_h(token))
    assert r.status_code == 200, r.text
    return client.get(f"{API}/orders/{order['id']}", headers=_h(token)).json()


def _listing_status(token: str, lid: str) -> str:
    return client.get(f"{API}/listings/{lid}", headers=_h(token)).json()["status"]


def _last_code(phone: str) -> str:
    for args in reversed(channels.sms.sent):
        if args[0] == phone and "код получения" in args[1]:
            return re.search(r"»: (\d{6})", args[1]).group(1)
    raise AssertionError("no code sent")


def test_one_button_remote_purchase_with_receipt_code():
    seller, buyer_phone = login_as(_phone()), _phone()
    buyer = login_as(buyer_phone)
    lid = _post(seller, delivery=True, price=25000)["id"]

    r = client.post(f"{API}/orders", json={"listing_id": lid}, headers=_h(buyer))
    assert r.status_code == 201, r.text
    order = r.json()
    assert order["mode"] == "remote" and order["amount"] == 25000 and order["actions"] == ["pay", "cancel"]
    again = client.post(f"{API}/orders", json={"listing_id": lid}, headers=_h(buyer)).json()
    assert again["id"] == order["id"] and again["payment_id"] == order["payment_id"]  # no double charge

    order = _pay(buyer, order)
    assert order["status"] == "paid" and order["actions"] == ["dispute"]
    assert _listing_status(seller, lid) == "reserved"
    # the buyer cannot mark it shipped; the seller cannot confirm receipt
    assert client.post(f"{API}/orders/{order['id']}/ship", json={}, headers=_h(buyer)).status_code == 403
    sold = client.post(f"{API}/orders/{order['id']}/ship", json={"tracking": "KZ123"}, headers=_h(seller)).json()
    assert sold["status"] == "shipped" and sold["tracking"] == "KZ123"
    code = _last_code(buyer_phone)

    wrong = client.post(f"{API}/orders/{order['id']}/receive", json={"code": "000000" if code != "000000" else "111111"},
                        headers=_h(buyer))
    assert wrong.status_code == 422 and "осталось попыток: 4" in wrong.json()["detail"]
    done = client.post(f"{API}/orders/{order['id']}/receive", json={"code": code}, headers=_h(buyer)).json()
    assert done["status"] == "completed"
    assert _listing_status(seller, lid) == "sold"
    # the deal gives the right to a review
    assert client.put(f"{API}/listings/{lid}/review", json={"rating": 5, "text": "ок"},
                       headers=_h(buyer)).status_code in (200, 201)
    # every step reached both sides
    titles = [n["title"] for n in client.get(f"{API}/notifications", headers=_h(seller)).json()]
    assert {"Заказ оплачен, отправьте товар", "Покупатель получил товар"} <= set(titles)


def test_qr_payment_completes_at_once():
    seller, buyer = login_as(_phone()), login_as(_phone())
    lid = _post(seller, price=7000)["id"]
    qr = client.get(f"{API}/orders/qr/{lid}", headers=_h(seller)).json()
    assert f"/buy/{lid}?qr=" in qr["url"] and qr["amount"] == 7000
    assert client.get(f"{API}/orders/qr/{lid}", headers=_h(buyer)).status_code in (403, 404)
    token = qr["url"].split("qr=")[1]

    bad = client.post(f"{API}/orders", json={"listing_id": lid, "method": "qr", "qr": "0" * 16}, headers=_h(buyer))
    assert bad.status_code == 409
    order = client.post(f"{API}/orders", json={"listing_id": lid, "method": "qr", "qr": token},
                        headers=_h(buyer)).json()
    assert order["mode"] == "meet"
    order = _pay(buyer, order)
    assert order["status"] == "completed"
    assert _listing_status(seller, lid) == "sold"
    seen = client.get(f"{API}/orders/qr/{lid}", params={"since": "2000-01-01T00:00:00Z"}, headers=_h(seller)).json()
    assert seen["paid"]["id"] == order["id"]


def test_sms_invoice_to_a_new_number_and_seller_cancel_refunds():
    seller, buyer_phone = login_as(_phone()), _phone()
    lid = _post(seller, price=12000)["id"]
    r = client.post(f"{API}/orders/invoice", json={"listing_id": lid, "phone": buyer_phone}, headers=_h(seller))
    assert r.status_code == 201, r.text
    order = r.json()
    assert order["method"] == "sms" and any(a[0] == buyer_phone and f"/order/{order['id']}" in a[1]
                                            for a in channels.sms.sent)
    buyer = login_as(buyer_phone)  # signs up from the SMS link
    assert any(o["id"] == order["id"] for o in client.get(f"{API}/orders", headers=_h(buyer)).json())
    stranger = login_as(_phone())
    assert client.post(f"{API}/orders/{order['id']}/pay", headers=_h(stranger)).status_code == 404

    order = client.post(f"{API}/orders/{order['id']}/pay", headers=_h(buyer)).json()
    order = _pay(buyer, order)
    assert order["status"] == "paid" and order["mode"] == "meet"
    # the buyer cannot cancel a paid order, the seller can, and the money goes back
    assert client.post(f"{API}/orders/{order['id']}/cancel", headers=_h(buyer)).status_code == 409
    out = client.post(f"{API}/orders/{order['id']}/cancel", headers=_h(seller)).json()
    assert out["status"] == "cancelled"
    pays = client.get(f"{API}/payments", headers=_h(buyer)).json()
    assert [p["status"] for p in pays if p["order_id"] == order["id"]] == ["refunded"]
    assert _listing_status(seller, lid) == "active"


def test_rules_own_listing_no_price_and_auto_release():
    from app.core.db import utcnow
    from app.modules import orders

    seller, buyer = login_as(_phone()), login_as(_phone())
    lid = _post(seller, delivery=True)["id"]
    assert client.post(f"{API}/orders", json={"listing_id": lid}, headers=_h(seller)).status_code == 409
    free = _post(seller, price=0)["id"]
    assert client.post(f"{API}/orders", json={"listing_id": free}, headers=_h(buyer)).status_code == 409
    assert client.post(f"{API}/payments", json={"plan": "order", "idempotency_key": "x" * 10},
                       headers=_h(buyer)).status_code == 422

    order = _pay(buyer, client.post(f"{API}/orders", json={"listing_id": lid}, headers=_h(buyer)).json())
    client.post(f"{API}/orders/{order['id']}/ship", json={}, headers=_h(seller))
    with SessionLocal.begin() as s:
        s.get(OrderRow, order["id"]).shipped_at = utcnow() - timedelta(days=15)
    assert orders.auto_release() >= 1
    assert client.get(f"{API}/orders/{order['id']}", headers=_h(buyer)).json()["status"] == "completed"


def test_dispute_holds_the_money():
    seller, buyer = login_as(_phone()), login_as(_phone())
    lid = _post(seller, delivery=True)["id"]
    order = _pay(buyer, client.post(f"{API}/orders", json={"listing_id": lid}, headers=_h(buyer)).json())
    client.post(f"{API}/orders/{order['id']}/ship", json={}, headers=_h(seller))
    out = client.post(f"{API}/orders/{order['id']}/dispute", json={"text": "Пришёл не тот товар"},
                      headers=_h(buyer)).json()
    assert out["status"] == "disputed" and out["actions"] == ["withdraw"]


def test_web_pages_buy_qr_and_order():
    seller, buyer = login_as(_phone()), login_as(_phone())
    lid = _post(seller, delivery=True, price=9000)["id"]
    try:
        client.cookies.set("sauda_session", seller)
        page = client.get(f"/listing/{lid}").text
        assert "Показать QR покупателю" in page and "Счёт по номеру телефона" in page
        qr = client.get(f"/listing/{lid}/qr").text
        assert "<svg" in qr and "data-qr-poll" in qr
        client.cookies.set("sauda_session", buyer)
        page = client.get(f"/listing/{lid}").text
        assert f'action="/listing/{lid}/buy"' in page
        r = client.post(f"/listing/{lid}/buy", follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"].startswith("/pay/test/")
        r = client.post(r.headers["location"], data={"answer": "pay"}, follow_redirects=False)
        assert r.headers["location"].startswith("/order/")
        order_url = r.headers["location"].split("?")[0]
        page = client.get(order_url).text
        assert "Оплачено" in page and "Проблема с заказом" in page
        assert "Покупки и продажи" in client.get("/orders").text
        client.cookies.set("sauda_session", seller)
        assert "Отправлено" in client.get(order_url).text
        r = client.post(f"{order_url}/ship", data={"tracking": "KZ1"}, follow_redirects=False)
        assert r.headers["location"].endswith("?done=ship")
        # the QR landing page opens for anyone with the link
        client.cookies.clear()
        other_l = _post(seller, price=5000)
        assert other_l["status"] == "active"  # a very low price would go to a moderator
        other = other_l["id"]
        url = client.get(f"{API}/orders/qr/{other}", headers=_h(seller)).json()["url"]
        landing = client.get("/" + url.split("://", 1)[1].split("/", 1)[1]).text
        assert "Оплатить" in landing
    finally:
        client.cookies.clear()


def test_two_buyers_paying_at_once_second_gets_refund():
    seller, first, second = login_as(_phone()), login_as(_phone()), login_as(_phone())
    lid = _post(seller, price=8000)["id"]
    a = client.post(f"{API}/orders", json={"listing_id": lid}, headers=_h(first)).json()
    b = client.post(f"{API}/orders", json={"listing_id": lid}, headers=_h(second)).json()
    assert _pay(first, a)["status"] == "paid"
    assert _pay(second, b)["status"] == "cancelled"
    pays = client.get(f"{API}/payments", headers=_h(second)).json()
    assert [p["status"] for p in pays if p["order_id"] == b["id"]] == ["refunded"]


def test_flats_and_cars_have_no_buy_button_and_animals_no_return():
    seller, buyer = login_as(_phone()), login_as(_phone())
    car = _post(seller, category="cars", price=9000000)["id"]
    r = client.post(f"{API}/orders", json={"listing_id": car}, headers=_h(buyer))
    assert r.status_code == 409  # a car changes owner at a registration office, not by the button
    assert "/listing/" + car + "/buy" not in client.get(f"/listing/{car}").text

    cat = _post(seller, category="cats", price=40000, delivery=True)["id"]
    with SessionLocal.begin() as s:  # animals go to a moderator first; here the moderator has approved
        s.get(ListingRow, cat).status = "active"
    client.cookies.set("sauda_session", buyer)
    try:
        assert "Животных не возвращают" in client.get(f"/listing/{cat}").text
    finally:
        client.cookies.clear()
    order = _pay(buyer, client.post(f"{API}/orders", json={"listing_id": cat}, headers=_h(buyer)).json())
    client.post(f"{API}/orders/{order['id']}/ship", json={}, headers=_h(seller))
    bad = client.post(f"{API}/orders/{order['id']}/dispute", json={"text": "Котёнок не понравился",
                                                                    "reason": "not_as_described"}, headers=_h(buyer))
    assert bad.status_code == 409 and "Животных не возвращают" in bad.json()["detail"]
    ok = client.post(f"{API}/orders/{order['id']}/dispute", json={"text": "Котёнка так и не отдали",
                                                                   "reason": "not_received"}, headers=_h(buyer))
    assert ok.json()["status"] == "disputed"


def test_journal_keeps_sign_ins_with_address_and_every_deal_step():
    from app.core import repo

    phone = _phone()
    client.post(f"{API}/auth/start", json={"phone": phone})
    assert client.post(f"{API}/auth/verify", json={"phone": phone, "code": "9999"},
                       headers={"user-agent": "TestPhone/1"}).status_code == 400
    buyer = login_as(phone)
    seller = login_as(_phone())
    lid = _post(seller, price=5000)["id"]
    order = _pay(buyer, client.post(f"{API}/orders", json={"listing_id": lid}, headers=_h(buyer)).json())
    client.post(f"{API}/orders/{order['id']}/ship", json={}, headers=_h(seller))

    failed = repo.audit_entries(action="auth.login_failed", target_id=phone)
    assert failed and failed[0].ip == "testclient" and failed[0].user_agent == "TestPhone/1"
    assert repo.audit_entries(prefix="auth.", search=phone[-7:])  # found by the phone number
    steps = [e.action for e in repo.audit_entries(target_id=order["id"])]
    assert steps == ["order.ship", "order.paid", "order.create"]
    assert repo.audit_entries(prefix="payment.", target_id=order["payment_id"])[0].action == "payment.paid"


def test_seo_empty_pages_not_indexed_and_share_cards():
    empty = client.get("/catalog?category=moto").text
    assert 'name="robots" content="noindex' in empty
    assert "category=moto<" not in client.get("/sitemap.xml").text  # no listings: not offered to search engines
    home = client.get("/").text
    assert 'property="og:image"' in home and 'name="twitter:card"' in home
    missing = client.get("/no-such-page")
    assert missing.status_code == 404 and 'rel="canonical"' not in missing.text and "noindex" in missing.text
    from app.web.routes import ads_word
    assert [ads_word(n, "ru") for n in (1, 3, 5, 11, 21, 112)] == [
        "объявление", "объявления", "объявлений", "объявлений", "объявление", "объявлений"]


def test_seller_accepts_chat_offer_and_buyer_pays_agreed_price():
    seller, buyer = login_as(_phone()), login_as(_phone())
    lid = _post(seller, delivery=True, price=70000)["id"]
    conv = client.post(f"{API}/chats/offer", json={"listing_id": lid, "price": 65000}, headers=_h(buyer))
    assert conv.status_code == 201, conv.text
    cid = conv.json()["id"]
    try:
        client.cookies.set("sauda_session", buyer)
        assert "Принять и выставить заказ" not in client.get(f"/chats/{cid}").text  # only the seller accepts
        client.cookies.set("sauda_session", seller)
        page = client.get(f"/chats/{cid}").text
        assert "Принять и выставить заказ" in page and "пока покупатель не оплатил" in page
        mid = int(re.search(rf'/chats/{cid}/offer/(\d+)/accept', page).group(1))
        r = client.post(f"/chats/{cid}/offer/{mid}/accept", follow_redirects=False)
        assert r.status_code == 303 and "err=" not in r.headers["location"]
        after = client.get(f"/chats/{cid}").text
        assert "Согласен на 65" in after and "Принять и выставить заказ" not in after  # accepted once
    finally:
        client.cookies.clear()
    orders = client.get(f"{API}/orders", headers=_h(buyer)).json()
    order = next(o for o in (orders["items"] if isinstance(orders, dict) else orders) if o["listing_id"] == lid)
    assert order["amount"] == 65000 and order["status"] == "awaiting"
    # «Купить» keeps the agreed price instead of the listing price
    again = client.post(f"{API}/orders", json={"listing_id": lid}, headers=_h(buyer)).json()
    assert again["id"] == order["id"] and again["amount"] == 65000
    assert _pay(buyer, again)["status"] == "paid"
