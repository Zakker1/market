from fastapi.testclient import TestClient

from app.main import app
from app.modules.bot import find_matches, parse_request
from app.core.models import MatchType

client = TestClient(app)
API = "/api/v1"


def login() -> str:
    client.post(f"{API}/auth/start", json={"phone": "+7 701 000 00 01"})
    r = client.post(f"{API}/auth/verify", json={"phone": "87010000001", "code": "1234"})
    assert r.status_code == 200
    return r.json()["token"]


def test_health():
    assert client.get(f"{API}/health").json()["status"] == "ok"


def test_pages_render():
    for path in ["/", "/catalog", "/catalog?direction=buy&category=laptops", "/bot?q=PS5", "/login"]:
        r = client.get(path)
        assert r.status_code == 200, path
    assert client.get("/nope").status_code == 404


def test_listing_page():
    first = client.get(f"{API}/search").json()[0]
    assert client.get(f"/listing/{first['id']}").status_code == 200


def test_search_filters():
    items = client.get(f"{API}/search", params={"category": "electronics", "price_max": 200000}).json()
    assert items and all(float(x["price"]) <= 200000 for x in items)
    assert client.get(f"{API}/search", params={"sort": "bad"}).status_code == 422


def test_wrong_sms_code():
    client.post(f"{API}/auth/start", json={"phone": "+77010000002"})
    assert client.post(f"{API}/auth/verify", json={"phone": "+77010000002", "code": "0000"}).status_code == 400


def test_create_listing_and_ownership():
    token = login()
    h = {"Authorization": f"Bearer {token}"}
    body = {"title": "Тестовый ноутбук", "category": "laptops", "price": "100000", "city": "Алматы"}
    assert client.post(f"{API}/listings", json=body).status_code == 401
    r = client.post(f"{API}/listings", json=body, headers=h)
    assert r.status_code == 201
    lid = r.json()["id"]
    r = client.patch(f"{API}/listings/{lid}/price", json={"price": "90000"}, headers=h)
    assert len(r.json()["price_history"]) == 2
    other = next(x["id"] for x in client.get(f"{API}/search").json() if x["owner_id"] is None)
    assert client.patch(f"{API}/listings/{other}/price", json={"price": "1"}, headers=h).status_code == 403


def test_bot_parses_russian_and_kazakh():
    p = parse_request("Куплю 15 ноутбуков Lenovo ThinkPad до 2,7 млн в Алматы")
    assert (p.category, p.quantity, p.budget_max, p.city) == ("laptops", 15, 2_700_000, "Алматы")
    p = parse_request("PlayStation 5 сатып аламын 270 000 дейін")
    assert p.category == "gaming" and p.budget_max == 270_000


def test_bot_aggregate_match():
    p = parse_request("Куплю 13 ноутбуков ThinkPad до 2,5 млн")
    types = [m.type for m in find_matches(p)]
    assert MatchType.aggregate in types


def test_bot_full_match():
    p = parse_request("Ищу iPhone 15 Pro до 470 000")
    assert find_matches(p)[0].type == MatchType.full
