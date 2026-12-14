"""Catalog filters as on the big marketplaces: any-of options, number ranges, seller type, district, date, delivery."""
import uuid

from fastapi.testclient import TestClient

from app.main import app
from app.modules.search import number, parse_ranges

client = TestClient(app)
API = "/api/v1"


def _token(phone: str) -> str:
    client.post(f"{API}/auth/start", json={"phone": phone})
    return client.post(f"{API}/auth/verify", json={"phone": phone, "code": "1234"}).json()["token"]


def _car(token: str, **fields) -> dict:
    body = {"direction": "sale", "title": f"Toyota Camry {uuid.uuid4().hex[:6]}", "category": "cars",
            "price": 9_000_000, "city": "Астана"} | fields
    r = client.post(f"{API}/listings", json=body, headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 201, r.text
    return r.json()


def _ids(**params) -> set[str]:
    r = client.get(f"{API}/search", params={"category": "cars", "limit": 200, **params})
    assert r.status_code == 200, r.text
    return {x["id"] for x in r.json()}


def test_number_and_range_parsing():
    assert number("120 000 км") == 120000 and number("65,5") == 65.5 and number("нет") is None
    assert parse_ranges(["Год:2015-2020", "Пробег, км:-100000", "Этаж:3-", "bad", "Год2:-"]) == {
        "Год": (2015, 2020), "Пробег, км": (None, 100000), "Этаж": (3, None)}


def test_car_filters():
    t = _token("+7 701 555 10 01")
    old = _car(t, attributes={"Марка": "Toyota", "Год": "2012", "Пробег, км": "210 000", "Коробка": "Автомат"},
               district="Есиль")
    new = _car(t, attributes={"Марка": "Hyundai", "Год": "2021", "Пробег, км": "35000", "Коробка": "Механика"},
               delivery=True, district="Нура")
    kia = _car(t, attributes={"Марка": "Kia", "Год": "2019", "Коробка": "Автомат"})
    ids = {old["id"], new["id"], kia["id"]}
    assert new["delivery"] is True and old["delivery"] is False

    assert _ids(range="Год:2015-") & ids == {new["id"], kia["id"]}
    assert _ids(range="Пробег, км:-100000") & ids == {new["id"]}  # no mileage given: not in a mileage range
    assert _ids(attr=["Марка:Toyota", "Марка:Kia"]) & ids == {old["id"], kia["id"]}  # any of
    assert _ids(attr=["Марка:Toyota", "Коробка:Механика"]) & ids == set()  # different names: all of
    assert _ids(delivery="true") & ids == {new["id"]}
    assert _ids(city="Астана", district="Нура") & ids == {new["id"]}
    assert _ids(district="Нура") & ids == ids  # a district means nothing without its city
    assert _ids(posted="1") & ids == ids and _ids(posted="bad") & ids == ids
    assert _ids(seller_type="business") & ids == set() and _ids(seller_type="private") & ids == ids
    assert _ids(with_photo="true") & ids == set()


def test_free_text_attribute_contains():
    t = _token("+7 701 555 10 02")
    x = _car(t, attributes={"Марка": "Toyota", "Модель": "Land Cruiser Prado"})
    assert x["id"] in _ids(attr="Модель:cruiser")
    assert x["id"] not in _ids(attr="Марка:toy")  # a list option is matched exactly


def test_filter_spec_and_page():
    spec = client.get(f"{API}/search/filters", params={"category": "cars", "city": "Астана", "lang": "kk"}).json()
    kinds = {a["name"]: a["type"] for a in spec["attributes"]}
    assert kinds["Год"] == "range" and kinds["Марка"] == "select" and kinds["Модель"] == "text"
    assert next(a for a in spec["attributes"] if a["name"] == "Год")["label"] == "Жылы"
    assert {"value": "Есиль", "label": "Есіл"} in spec["districts"]
    assert {o["value"] for o in spec["posted"]} == {"1", "3", "7", "30"}
    r = client.get("/catalog", params=[("category", "cars"), ("city", "Астана"), ("attr", "Марка:Toyota"),
                                       ("rmin.Год", "2010"), ("t.Модель", "Camry"), ("with_photo", "1")])
    assert r.status_code == 200
    page = r.text
    assert 'name="rmin.Год"' in page and 'value="2010"' in page and "Есиль" in page
    assert "activefilters" in page and "Марка: Toyota" in page
