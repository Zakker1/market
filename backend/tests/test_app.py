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


# ---------- statuses, reserve, history (ТЗ ADV-003..ADV-005) ----------

def _new(token: str, direction: str = "sale") -> dict:
    body = {"direction": direction, "title": f"Лот {direction}", "description": "", "category": "furniture",
            "price": 10000, "city": "Астана"}
    r = client.post(f"{API}/listings", json=body, headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 201, r.text
    return r.json()


def _status(token: str, lid: str, status: str):
    return client.patch(f"{API}/listings/{lid}/status", json={"status": status},
                        headers={"Authorization": f"Bearer {token}"})


def test_reserve_72h_with_one_extension():
    from datetime import datetime, timedelta

    token = login()
    auth = {"Authorization": f"Bearer {token}"}
    lid = _new(token)["id"]
    r = _status(token, lid, "reserved")
    assert r.status_code == 200
    until = datetime.fromisoformat(r.json()["reserved_until"])
    assert timedelta(hours=71, minutes=59) < until - datetime.fromisoformat(r.json()["updated_at"]) <= timedelta(hours=72)
    r = client.post(f"{API}/listings/{lid}/reserve/extend", headers=auth)
    assert r.status_code == 200 and r.json()["reserve_extended"] is True
    assert datetime.fromisoformat(r.json()["reserved_until"]) - until == timedelta(hours=72)
    assert client.post(f"{API}/listings/{lid}/reserve/extend", headers=auth).status_code == 409


def test_reserve_expires_back_to_active_and_is_logged():
    from datetime import UTC, datetime, timedelta

    from app.core import repo

    token = login()
    lid = _new(token)["id"]
    _status(token, lid, "reserved")
    past = datetime.now(UTC) - timedelta(minutes=1)
    repo.update_listing(lid, None, "test", {"reserved_until": past})
    listing = client.get(f"{API}/listings/{lid}").json()
    assert listing["status"] == "active" and listing["reserved_until"] is None
    events = client.get(f"{API}/listings/{lid}/history", headers={"Authorization": f"Bearer {token}"}).json()
    expired = [e for e in events if e["kind"] == "reserve_expired"]
    assert expired and expired[0]["actor_id"] is None
    assert datetime.fromisoformat(expired[0]["at"]) == past


def test_buy_request_expires_into_archive():
    from datetime import UTC, datetime, timedelta

    from app.core import repo

    token = login()
    created = _new(token, "buy")
    assert created["expires_at"] is not None
    repo.update_listing(created["id"], None, "test", {"expires_at": datetime.now(UTC) - timedelta(seconds=1)})
    assert client.get(f"{API}/listings/{created['id']}").json()["status"] == "archived"
    ids = [x["id"] for x in client.get(f"{API}/search", params={"direction": "buy"}).json()]
    assert created["id"] not in ids
    assert _status(token, created["id"], "reserved").status_code == 409  # no reserve for requests
    restored = _status(token, created["id"], "active").json()
    assert restored["status"] == "active" and datetime.fromisoformat(restored["expires_at"]) > datetime.now(UTC)


def test_transitions_copy_edit_and_bulk():
    token = login()
    auth = {"Authorization": f"Bearer {token}"}
    lid = _new(token)["id"]
    assert _status(token, lid, "archived").status_code == 200
    assert _status(token, lid, "sold").status_code == 409  # restore first
    assert client.patch(f"{API}/listings/{lid}", json={"title": "Новое"}, headers=auth).status_code == 409

    copy = client.post(f"{API}/listings/{lid}/copy", headers=auth).json()
    assert copy["status"] == "draft" and copy["copied_from"] == lid
    assert client.get(f"{API}/listings/{copy['id']}").status_code == 404  # drafts are private
    assert client.get(f"{API}/listings/{copy['id']}", headers=auth).status_code == 200
    r = client.patch(f"{API}/listings/{copy['id']}", json={"title": "Стол дубовый", "city": "Алматы"}, headers=auth)
    assert r.json()["title"] == "Стол дубовый"
    events = client.get(f"{API}/listings/{copy['id']}/history", headers=auth).json()
    assert [e["kind"] for e in events] == ["copied", "edit"]
    assert events[1]["data"]["fields"]["city"] == ["Астана", "Алматы"]

    foreign = next(x["id"] for x in client.get(f"{API}/search").json() if x["owner_id"] is None)
    r = client.post(f"{API}/listings/bulk/status", json={"ids": [copy["id"], foreign], "status": "active"},
                    headers=auth)
    assert r.json()["updated"] == [copy["id"]] and foreign in r.json()["errors"]


def test_web_owner_actions_and_profile_tabs():
    token = login()
    lid = _new(token)["id"]
    client.cookies.set("sauda_session", token)
    try:
        page = client.get(f"/listing/{lid}").text
        assert "Управление объявлением" in page
        r = client.post(f"/listing/{lid}/action", data={"action": "reserve"}, follow_redirects=False)
        assert r.status_code == 303
        page = client.get(r.headers["location"]).text
        assert "Зарезервировано до" in page and "История изменений" in page
        assert lid in client.get("/profile?tab=reserved").text
        r = client.post("/profile/bulk", data={"ids": [lid], "status": "sold", "tab": "reserved"},
                        follow_redirects=False)
        assert "bulk=1" in r.headers["location"]
    finally:
        client.cookies.clear()
    assert "Управление объявлением" not in client.get(f"/listing/{lid}").text
