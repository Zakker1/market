"""Real estate and cars in depth: mortgage, daily rental calendar and booking, make → model suggestions (ADR-0013)."""
import uuid
from datetime import date, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient

from app.core import realty
from app.main import app

client = TestClient(app)
API = "/api/v1"


def _token(phone: str) -> str:
    client.post(f"{API}/auth/start", json={"phone": phone})
    return client.post(f"{API}/auth/verify", json={"phone": phone, "code": "1234"}).json()["token"]


def _post(token: str, **fields) -> dict:
    body = {"direction": "sale", "title": f"Квартира {uuid.uuid4().hex[:6]}", "category": "apartments",
            "price": 20_000, "city": "Алматы"} | fields
    r = client.post(f"{API}/listings", json=body, headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 201, r.text
    return r.json()


def test_mortgage_payment():
    p = realty.payment(Decimal(30_000_000), Decimal(6_000_000), Decimal(7), 25)
    assert p["loan"] == 24_000_000 and p["months"] == 300
    assert 169_000 < p["monthly"] < 170_500  # 24 млн, 7%, 25 лет ≈ 169 600 ₸
    assert p["income"] == p["monthly"] * 2 and p["overpay"] > 0
    assert realty.payment(Decimal(1200), Decimal(0), Decimal(0), 1)["monthly"] == 100  # without interest
    r = client.get(f"{API}/listings/realty/mortgage", params={"price": 30_000_000, "down": 6_000_000, "rate": 7,
                                                              "years": 25})
    assert r.status_code == 200 and r.json()["monthly"] == p["monthly"] and len(r.json()["presets"]) == 3
    assert client.get(f"{API}/listings/realty/mortgage", params={"price": 100, "down": 200, "rate": 7,
                                                                 "years": 5}).status_code == 422


def test_deal_type_unit_and_mortgage_on_page():
    t = _token("+7 701 777 20 01")
    sale = _post(t, price=30_000_000, attributes={"Тип сделки": "Продажа", "Комнат": "2"})
    page = client.get(f"/listing/{sale['id']}").text
    assert "Ипотечный калькулятор" in page and "data-mortgage" in page
    month = _post(t, price=250_000, attributes={"Тип сделки": "Аренда помесячно"})
    page = client.get(f"/listing/{month['id']}").text
    assert "в месяц" in page and "Ипотечный калькулятор" not in page
    # filter by deal type; an old listing without the field counts as a sale
    old = _post(t, price=25_000_000, attributes={"Комнат": "1"})
    ids = {x["id"] for x in client.get(f"{API}/search", params={"category": "apartments", "attr": "Тип сделки:Продажа",
                                                                "limit": 200}).json()}
    assert sale["id"] in ids and old["id"] in ids and month["id"] not in ids


def test_daily_calendar_booking_and_free_dates_filter():
    owner, guest = _token("+7 701 777 20 02"), _token("+7 701 777 20 03")
    h = {"Authorization": f"Bearer {owner}"}
    flat = _post(owner, attributes={"Тип сделки": "Посуточно", "Спальных мест": "3"})
    other = _post(owner, attributes={"Тип сделки": "Посуточно"})
    d0 = date.today() + timedelta(days=5)
    days = [d0.isoformat(), (d0 + timedelta(days=1)).isoformat()]
    r = client.put(f"{API}/listings/{flat['id']}/calendar", json={"days": days}, headers=h)
    assert r.status_code == 200 and [str(d) for d in r.json()["busy"]] == days
    assert client.get(f"{API}/listings/{flat['id']}/calendar").json()["daily"] is True
    # someone else's calendar cannot be changed
    assert client.put(f"{API}/listings/{flat['id']}/calendar", json={"days": []},
                      headers={"Authorization": f"Bearer {guest}"}).status_code == 403
    # free dates: the taken one drops out, the free one stays
    s = {"category": "apartments", "check_in": (d0 + timedelta(days=1)).isoformat(),
         "check_out": (d0 + timedelta(days=3)).isoformat(), "limit": 200}
    ids = {x["id"] for x in client.get(f"{API}/search", params=s).json()}
    assert other["id"] in ids and flat["id"] not in ids
    later = {**s, "check_in": (d0 + timedelta(days=2)).isoformat()}
    assert flat["id"] in {x["id"] for x in client.get(f"{API}/search", params=later).json()}
    assert client.get(f"{API}/search", params={**s, "check_out": s["check_in"]}).status_code == 422
    # booking: taken nights and too many guests are refused, a free stay goes to the chat with the total
    g = {"Authorization": f"Bearer {guest}"}
    busy = {"listing_id": flat["id"], "check_in": days[0], "check_out": (d0 + timedelta(days=3)).isoformat()}
    assert client.post(f"{API}/chats/booking", json=busy, headers=g).status_code == 409
    free = {"listing_id": flat["id"], "check_in": (d0 + timedelta(days=2)).isoformat(),
            "check_out": (d0 + timedelta(days=4)).isoformat(), "guests": 2}
    assert client.post(f"{API}/chats/booking", json={**free, "guests": 5}, headers=g).status_code == 422
    r = client.post(f"{API}/chats/booking", json=free, headers=g)
    assert r.status_code == 201, r.text
    msgs = client.get(f"{API}/chats/{r.json()['id']}", headers=g).json()["messages"]
    text = msgs[-1]["body"] if "body" in msgs[-1] else str(msgs[-1])
    assert text.startswith("Хочу снять посуточно") and "2 ночи" in text and "40\u00a0000" in text
    # the page shows the calendar and the price per night
    page = client.get(f"/listing/{flat['id']}").text
    assert "data-stay" in page and "за сутки" in page and days[0] in page
    # a sale listing has no calendar
    sale = _post(owner, price=30_000_000, attributes={"Тип сделки": "Продажа"})
    assert client.put(f"{API}/listings/{sale['id']}/calendar", json={"days": days}, headers=h).status_code == 409


def test_car_model_suggestions():
    spec = client.get(f"{API}/search/filters", params={"category": "cars"}).json()
    model = next(a for a in spec["attributes"] if a["name"] == "Модель")
    assert model["depends_on"] == "Марка" and "Camry" in model["suggest"]["Toyota"]
    assert any(a["name"] == "Объём двигателя, л" and a["type"] == "range" for a in spec["attributes"])
    assert spec["stay"] is False
    assert client.get(f"{API}/search/filters", params={"category": "realty"}).json()["stay"] is True
    # the catalog offers the models of the chosen make as checkboxes
    page = client.get("/catalog", params=[("category", "cars"), ("attr", "Марка:Toyota")]).text
    assert 'value="Модель:Camry"' in page
    page = client.get("/catalog", params=[("category", "cars"), ("attr", "Марка:Toyota"),
                                          ("attr", "Модель:Camry")]).text
    assert "Toyota Camry 70" in page
