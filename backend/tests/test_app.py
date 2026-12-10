from fastapi.testclient import TestClient

from app.core.models import MatchType
from app.main import app
from app.modules.bot import find_matches, parse_request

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


def _png(size=(40, 30), color=(200, 30, 30)) -> bytes:
    import io

    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, "PNG")
    return out.getvalue()


def _own_listing(token: str) -> str:
    body = {"direction": "sale", "title": "Тестовый стул", "description": "", "category": "furniture",
            "price": 5000, "city": "Алматы"}
    r = client.post(f"{API}/listings", json=body, headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 201
    return r.json()["id"]


def test_photo_upload_and_delete():
    token = login()
    auth = {"Authorization": f"Bearer {token}"}
    lid = _own_listing(token)
    r = client.post(f"{API}/listings/{lid}/photos", files={"file": ("a.png", _png(), "image/png")}, headers=auth)
    assert r.status_code == 201, r.text
    photo = r.json()["photos"][0]
    assert photo["url"].endswith(".webp")
    img = client.get(photo["url"])
    assert img.status_code == 200 and img.content[:4] == b"RIFF"  # re-encoded as WebP, metadata stripped
    assert client.get(f"/listing/{lid}").text.count(photo["url"]) >= 1
    r = client.delete(f"{API}/listings/{lid}/photos/{photo['id']}", headers=auth)
    assert r.status_code == 200 and r.json()["photos"] == []
    assert client.get(photo["url"]).status_code == 404


def test_photo_rejects_non_images_and_strangers():
    token = login()
    lid = _own_listing(token)
    fake = ("x.png", b"<?php echo 1; ?>", "image/png")
    r = client.post(f"{API}/listings/{lid}/photos", files={"file": fake}, headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 400
    r = client.post(f"{API}/listings/{lid}/photos", files={"file": ("a.png", _png(), "image/png")})
    assert r.status_code == 401


def test_web_post_form_with_photos():
    token = login()
    form = {"direction": "sale", "title": "Велосипед с фото", "category": "other", "price": "30000",
            "quantity": "1", "condition": "used", "city": "Алматы", "description": ""}
    files = [("photos", ("a.png", _png(), "image/png")), ("photos", ("bad.png", b"not an image", "image/png"))]
    client.cookies.set("sauda_session", token)
    try:
        r = client.post("/post", data=form, files=files, follow_redirects=False)
        assert r.status_code == 303 and "skipped=1" in r.headers["location"]
        page = client.get(r.headers["location"])
    finally:
        client.cookies.clear()
    assert ".webp" in page.text and "Часть фото не подошла" in page.text
