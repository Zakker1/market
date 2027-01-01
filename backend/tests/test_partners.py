"""Things that wait only for a contract (ADR-0025): CDEK, the eGov Mobile signature, the VIN report, our own map."""
from __future__ import annotations

import base64
import json
import time
from datetime import timedelta

import httpx
import pytest

from app.core import delivery, egov, prodcheck
from app.core.config import settings
from app.core.db import OrderRow, SessionLocal, utcnow
from app.modules import identity, orders, shipping
from tests.test_app import API, _post, client, login_as
from tests.test_orders import _last_code, _pay
from tests.test_tz_gaps import _h, _phone


class FakeCdek:
    """Answers like api.cdek.ru/v2."""

    def __init__(self):
        self.calls: list[tuple[str, str]] = []
        self.order: dict = {}
        self.statuses = [{"code": "CREATED", "name": "Создан", "date_time": "2027-01-02T10:00:00+0000"}]
        self.invalid = ""
        self.tokens = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/v2/")
        self.calls.append((request.method, path))
        if path == "oauth/token":
            self.tokens += 1
            return httpx.Response(200, json={"access_token": "t", "expires_in": 3600})
        assert request.headers["authorization"] == "Bearer t"
        if path == "location/cities":
            return httpx.Response(200, json=[{"code": {"Алматы": 1, "Астана": 2}[request.url.params["city"]]}])
        if path == "deliverypoints":
            n = request.url.params["city_code"]
            return httpx.Response(200, json=[
                {"code": f"P{n}", "location": {"address": f"ул. Абая, {n}"}, "work_time": "Пн-Пт 9-18",
                 "is_reception": True, "is_handout": True},
                {"code": f"OUT{n}", "location": {"address": "ул. Мира"}, "is_reception": False, "is_handout": True}])
        if path == "calculator/tariff":
            kg = json.loads(request.content)["packages"][0]["weight"] / 1000
            return httpx.Response(200, json={"total_sum": 1000 + 300 * kg, "period_min": 2, "period_max": 4})
        if path == "orders":
            self.order = json.loads(request.content)
            return httpx.Response(202, json={"entity": {"uuid": "u-1"}, "requests": [{"type": "CREATE", "state": "ACCEPTED"}]})
        if request.method == "DELETE":
            return httpx.Response(202, json={"entity": {"uuid": "u-1"}, "requests": [{"state": "ACCEPTED"}]})
        req = {"type": "CREATE", "state": "INVALID" if self.invalid else "SUCCESSFUL",
               "errors": [{"message": self.invalid}] if self.invalid else []}
        number = {} if self.invalid else {"cdek_number": "1105550001"}
        return httpx.Response(200, json={"entity": {"uuid": "u-1", "statuses": self.statuses, **number}, "requests": [req]})


@pytest.fixture
def cdek(monkeypatch):
    fake = FakeCdek()
    monkeypatch.setattr(settings, "delivery_provider", "cdek")
    monkeypatch.setattr(settings, "cdek_account", "a")
    monkeypatch.setattr(settings, "cdek_secret", "b")
    monkeypatch.setattr(delivery, "_cdek", delivery.Cdek(httpx.Client(transport=httpx.MockTransport(fake))))
    monkeypatch.setattr(shipping.limiter, "limit", 1000)
    return fake


def _paid():
    seller, buyer_phone = login_as(_phone()), _phone()
    buyer = login_as(buyer_phone)
    lid = _post(seller, delivery=True, price=25000, city="Алматы")["id"]
    order = client.post(f"{API}/orders", json={"listing_id": lid}, headers=_h(buyer)).json()
    return seller, buyer, buyer_phone, _pay(buyer, order)


def _get(token, order):
    return client.get(f"{API}/orders/{order['id']}", headers=_h(token)).json()


def _ready(cdek):
    """Paid, the office chosen, the request made."""
    seller, buyer, phone, order = _paid()
    url = f"{API}/orders/{order['id']}"
    assert client.post(f"{url}/parcel", json={"point": "P1", "weight_kg": 2}, headers=_h(seller)).status_code == 409
    got = client.get(f"{url}/points", params={"city": "Астана"}, headers=_h(buyer)).json()
    assert got["cost"] == 1300 and got["days_max"] == 4 and {p["code"] for p in got["points"]} == {"P2", "OUT2"}
    r = client.post(f"{url}/point", json={"city": "Астана", "code": "P2", "name": "Айша  Серик"}, headers=_h(buyer))
    assert r.status_code == 200 and r.json()["delivery"]["point"] == "ул. Абая, 2"
    d = _get(seller, order)["delivery"]
    assert d["can_send"] and d["city"] == "Астана" and d["point"] == ""  # the seller sees only the city
    r = client.post(f"{url}/parcel", json={"point": "P1", "weight_kg": 2}, headers=_h(seller))
    assert r.status_code == 200, r.text
    return seller, buyer, phone, r.json()


def test_cdek_from_the_office_to_the_receipt_code(cdek):
    seller, buyer, phone, order = _ready(cdek)
    assert order["tracking"] == "1105550001" and order["delivery"]["cost"] == 1600 and order["status"] == "paid"
    sent = cdek.order
    assert (sent["shipment_point"], sent["delivery_point"], sent["delivery_recipient_cost"]["value"]) == ("P1", "P2", 1600)
    assert sent["packages"][0]["items"][0]["payment"]["value"] == 0  # the goods are already paid in the safe deal
    assert sent["recipient"] == {"name": "Айша Серик", "phones": [{"number": phone}]}
    url = f"{API}/orders/{order['id']}"
    assert client.post(f"{url}/parcel", json={"point": "P1", "weight_kg": 2}, headers=_h(seller)).status_code == 409
    assert client.post(f"{url}/point", json={"city": "Астана", "code": "P2", "name": "Кто-то"},
                       headers=_h(buyer)).status_code == 409

    cdek.statuses.append({"code": "RECEIVED_AT_SHIPMENT_WAREHOUSE", "name": "Принят", "date_time": "2027-01-02T12:00:00+0000"})
    shipping.sync()
    got = _get(buyer, order)
    assert got["status"] == "shipped" and got["tracking"] == "1105550001"
    with SessionLocal() as s:
        assert s.get(OrderRow, order["id"]).recipient_name == ""
    cdek.statuses.insert(0, {"code": "ACCEPTED_AT_PICK_UP_POINT", "name": "", "date_time": "2027-01-04T12:00:00+0000"})
    shipping.sync()
    assert "В пункте выдачи" in _get(buyer, order)["delivery"]["status"]

    # time alone does not close the deal while the parcel is not handed over
    with SessionLocal.begin() as s:
        s.get(OrderRow, order["id"]).shipped_at = utcnow() - timedelta(days=15)
    orders.auto_release()
    assert _get(buyer, order)["status"] == "shipped"
    done = client.post(f"{url}/receive", json={"code": _last_code(phone)}, headers=_h(buyer)).json()
    assert done["status"] == "completed" and cdek.tokens == 1


def test_parcel_sent_back_opens_a_dispute(cdek):
    _, buyer, _, order = _ready(cdek)
    cdek.statuses.append({"code": "NOT_DELIVERED", "name": "Не вручен", "date_time": "2027-01-20T12:00:00+0000"})
    shipping.sync()
    got = _get(buyer, order)
    assert got["status"] == "disputed" and got["dispute_id"]


def test_refused_request_can_be_repeated_and_cancel_drops_it(cdek):
    seller, _, _, order = _ready(cdek)
    cdek.invalid = "Вес больше допустимого"
    shipping.sync()
    d = _get(seller, order)["delivery"]
    assert d["can_send"] and not d["registered"]
    cdek.invalid = ""
    url = f"{API}/orders/{order['id']}"
    assert client.post(f"{url}/parcel", json={"point": "OUT1", "weight_kg": 1}, headers=_h(seller)).status_code == 422
    assert client.post(f"{url}/parcel", json={"point": "P1", "weight_kg": 1}, headers=_h(seller)).status_code == 200
    assert client.post(f"{url}/cancel", headers=_h(seller)).json()["status"] == "cancelled"
    assert ("DELETE", "orders/u-1") in cdek.calls


def test_order_page_walks_through_delivery(cdek):
    seller, buyer, _, order = _paid()
    page = f"/order/{order['id']}"

    def web(token, method, url, **kw):
        client.cookies.set("sauda_session", token)
        try:
            return client.request(method, url, follow_redirects=False, **kw)
        finally:
            client.cookies.clear()

    assert "ещё не выбрал пункт" in web(seller, "GET", page).text
    html = web(buyer, "GET", f"{page}?city=Астана").text
    assert "ул. Абая, 2" in html and "Получить здесь" in html
    r = web(buyer, "POST", f"{page}/point", data={"city": "Астана", "point": "P2", "name": "Айша Серик"})
    assert r.headers["location"].endswith("?done=point")
    assert "Оформить отправку" in web(seller, "GET", page).text
    assert "err=" in web(seller, "POST", f"{page}/parcel", data={"point": "P1", "weight": "сто"}).headers["location"]
    r = web(seller, "POST", f"{page}/parcel", data={"point": "P1", "weight": "1,5"})
    assert r.headers["location"].endswith("?done=parcel")
    assert "1105550001" in web(seller, "GET", page).text


def test_without_a_company_nothing_changes():
    _, buyer, _, order = _paid()
    assert order["delivery"] is None
    assert client.get(f"{API}/orders/{order['id']}/points?city=Астана", headers=_h(buyer)).status_code == 404


def test_cdek_down_is_a_plain_message(cdek, monkeypatch):
    _, buyer, _, order = _paid()

    def down(request):
        raise httpx.ConnectError("no")

    monkeypatch.setattr(delivery, "_cdek", delivery.Cdek(httpx.Client(transport=httpx.MockTransport(down))))
    r = client.get(f"{API}/orders/{order['id']}/points?city=Астана", headers=_h(buyer))
    assert r.status_code == 502 and "не отвечает" in r.json()["detail"]


# ---------- eGov ----------

def _iin() -> str:
    """A valid IIN nobody in the other tests uses."""
    for n in range(1000, 9999):
        for last in "0123456789":
            if egov.birth_date(f"8802153{n}{last}"):
                return f"8802153{n}{last}"
    raise AssertionError


class FakeSign:
    def __init__(self, iin="", valid=True, cancel=False, host="https://sigex.kz"):
        self.iin, self.valid, self.cancel, self.host, self.text, self.cuts = iin, valid, cancel, host, "", 1

    def __call__(self, request):
        path = request.url.path
        if path == "/api/egovQr":
            return httpx.Response(200, json={"qrCode": base64.b64encode(b"GIF89a").decode(),
                                             "dataURL": f"{self.host}/api/egovQr/1", "signURL": f"{self.host}/api/egovQr/1/s",
                                             "eGovMobileLaunchLink": "https://m.egov.kz/x"})
        if path == "/api/egovQr/1":
            if self.cuts:
                self.cuts -= 1
                raise httpx.ReadTimeout("still waiting")
            self.text = json.loads(request.content)["documentsToSign"][0]["document"]["file"]["data"]
            return httpx.Response(200, json={})
        if path == "/api/egovQr/1/s":
            if self.cancel:
                return httpx.Response(200, json={"status": "CANCELED"})
            return httpx.Response(200, json={"documentsToSign": [{"document": {"file": {"data": "Y21z"}}}]})
        body = json.loads(request.content)
        assert path == "/cms/verify" and body["cms"] == "Y21z" and body["data"] == self.text
        assert body["revocationCheck"] == ["OCSP"]
        return httpx.Response(200, json={"valid": self.valid, "signers": [
            {"certificates": [{"valid": self.valid, "subject": {"iin": self.iin}}]}]})


@pytest.fixture
def sign(monkeypatch):
    def use(fake):
        p = egov.SigexProvider(httpx.Client(transport=httpx.MockTransport(fake)))
        monkeypatch.setattr(egov, "provider", lambda: p)
        monkeypatch.setattr(egov.time, "sleep", lambda _: None)
        return fake

    return use


def _sign(token):
    check = client.post(f"{API}/identity", json={"method": "egov"}, headers=_h(token)).json()
    assert check["provider"] == "sigex"
    r = client.post(f"{API}/identity/{check['id']}/egov-sign", headers=_h(token))
    if r.status_code != 200:
        return r, check
    for _ in range(100):
        now = client.get(f"{API}/identity", headers=_h(token)).json()[0]
        if now["status"] != "pending":
            return r, now
        time.sleep(0.02)
    return r, now


def test_signature_in_egov_mobile_verifies_the_seller(sign):
    fake = sign(FakeSign(iin=_iin()))
    token = login_as(_phone())
    r, check = _sign(token)
    assert r.json()["link"] == "https://m.egov.kz/x" and check["status"] == "verified"
    assert check["id"] in base64.b64decode(fake.text).decode()  # the signature fits this check only
    # the same person cannot verify a second account
    _, other = _sign(login_as(_phone()))
    assert other["status"] == "rejected"


def test_refusal_bad_signature_and_foreign_address(sign):
    sign(FakeSign(cancel=True))
    assert _sign(login_as(_phone()))[1]["status"] == "rejected"
    sign(FakeSign(iin=_iin(), valid=False))
    assert _sign(login_as(_phone()))[1]["status"] == "pending"  # not proved: nothing is decided
    sign(FakeSign(host="https://evil.example"))
    assert _sign(login_as(_phone()))[0].status_code == 502


def test_signature_page(sign):
    sign(FakeSign(cancel=True))
    token = login_as(_phone())
    check = client.post(f"{API}/identity", json={"method": "egov"}, headers=_h(token)).json()
    client.cookies.set("sauda_session", token)
    try:
        html = client.get(f"/identity/egov/{check['id']}").text
        assert "data:image/gif;base64," in html and "data-sign-poll" in html
        assert client.get(f"/identity/egov/{check['id']}/status").json()["status"] in ("pending", "rejected")
    finally:
        client.cookies.clear()
    assert client.get(f"/identity/egov/{check['id']}/status").status_code == 401
    assert identity.MIN_AGE == 18


# ---------- map and VIN ----------

def test_own_map_asks_nobody_else(monkeypatch):
    monkeypatch.setattr(settings, "map_pmtiles_url", "/tiles/kazakhstan.pmtiles")
    page = client.get("/map")
    assert 'data-pmtiles="/tiles/kazakhstan.pmtiles"' in page.text and "protomaps-leaflet.js" in page.text
    assert "openstreetmap.org" not in page.headers["content-security-policy"]


def test_vin_report_button(monkeypatch):
    token = login_as(_phone())
    car = _post(token, category="cars", title="Hyundai Tucson 2019", price=9_000_000,
                attributes={"Марка": "Toyota", "Год": "2019", "VIN": "JTNB11HK0K3000001"})
    client.cookies.set("sauda_session", token)
    try:
        page = client.get(f"/listing/{car['id']}")
        assert page.status_code == 200 and "Полный отчёт по VIN" not in page.text
        monkeypatch.setattr(settings, "vin_report_url", "https://partner.kz/report?vin={vin}")
        assert "https://partner.kz/report?vin=JTNB11HK0K3000001" in client.get(f"/listing/{car['id']}").text
    finally:
        client.cookies.clear()


def test_production_warnings(monkeypatch):
    monkeypatch.setattr(settings, "environment", "production")
    monkeypatch.setattr(settings, "delivery_provider", "cdek")
    warn = " ".join(prodcheck.problems()[1])
    assert "get-map.sh" in warn and "SAUDA_CDEK_ACCOUNT" in warn
    monkeypatch.setattr(settings, "map_pmtiles_url", "/tiles/kazakhstan.pmtiles")
    assert "get-map.sh" not in " ".join(prodcheck.problems()[1])
