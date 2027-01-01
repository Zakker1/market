import uuid

import pytest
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
    other = next(x["id"] for x in client.get(f"{API}/search").json() if x["owner_id"] != r.json()["owner_id"])
    assert client.patch(f"{API}/listings/{other}/price", json={"price": "1"}, headers=h).status_code == 403


def test_bot_parses_russian_and_kazakh():
    p = parse_request("Куплю 15 ноутбуков Lenovo ThinkPad до 2,7 млн в Алматы")
    assert (p.category, p.quantity, p.budget_max, p.city) == ("laptops", 15, 2_700_000, "Алматы")
    p = parse_request("PlayStation 5 сатып аламын 270 000 дейін")
    assert p.category == "gaming" and p.budget_max == 270_000


def test_bot_aggregate_match():
    p = parse_request("Куплю 13 ноутбуков ThinkPad до 2,5 млн")
    matches = find_matches(p)
    assert MatchType.aggregate in [m.type for m in matches]
    batch = next(m for m in matches if m.type == MatchType.aggregate)
    # BOT-004: units per seller add up to the request, the total is built only from listing prices
    assert len(batch.take) == len(batch.listings) and sum(batch.take) == batch.total_quantity == 13
    assert all(0 < n <= x.quantity for n, x in zip(batch.take, batch.listings, strict=True))
    assert batch.total_price == sum(x.price * n for n, x in zip(batch.take, batch.listings, strict=True))
    assert batch.model_dump()["unit_price"] == round(batch.total_price / 13)
    assert batch.model_dump()["sellers"] == len({x.owner_id or x.seller_name for x in batch.listings}) >= 2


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
    body = {"direction": "sale", "title": f"Тестовый стул {uuid.uuid4().hex[:6]}", "description": "", "category": "furniture",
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
    body = {"direction": direction, "title": f"Лот {direction} {uuid.uuid4().hex[:6]}", "description": "", "category": "furniture",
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

    foreign = next(x["id"] for x in client.get(f"{API}/search").json() if x["owner_id"] != copy["owner_id"])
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


# ---------- moderation (ТЗ MOD-001, MOD-002) ----------

def login_as(phone: str) -> str:
    client.post(f"{API}/auth/start", json={"phone": phone})
    r = client.post(f"{API}/auth/verify", json={"phone": phone, "code": "1234"})
    assert r.status_code == 200
    return r.json()["token"]


def _post(token: str, **fields) -> dict:
    body = {"direction": "sale", "title": f"Товар {uuid.uuid4().hex[:6]}", "description": "", "category": "other",
            "price": 10000, "city": "Алматы"} | fields
    r = client.post(f"{API}/listings", json=body, headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 201, r.text
    return r.json()


def test_auto_moderation_decisions():
    token = login_as("+77010000002")
    auth = {"Authorization": f"Bearer {token}"}
    assert _post(token)["status"] == "active"
    rejected = _post(token, description="Продам травмат, без документов")
    assert rejected["status"] == "rejected"
    pending = _post(token, description="Только предоплата, пишите в whatsapp +7 701 123 45 67")
    assert pending["status"] == "pending"
    assert client.get(f"{API}/listings/{pending['id']}").status_code == 404  # hidden from others
    info = client.get(f"{API}/listings/{pending['id']}/moderation", headers=auth).json()
    assert "Просьба о предоплате" in info["reasons"] and any("Телефон" in r for r in info["reasons"])
    title = f"Кот британец {uuid.uuid4().hex[:4]}"
    assert _post(token, category="pets", title=title)["status"] == "pending"  # sensitive category
    dup = _post(token, title="Одинаковый заголовок")
    assert dup["status"] == "active"
    assert _post(token, title="Одинаковый  заголовок!")["status"] == "pending"  # duplicate of own listing


def test_edit_fixes_rejection_and_appeal_goes_to_moderator():
    from app.core import repo

    token = login_as("+77010000003")
    auth = {"Authorization": f"Bearer {token}"}
    bad = _post(token, description="фальшивые купюры")
    assert bad["status"] == "rejected"
    r = client.patch(f"{API}/listings/{bad['id']}", json={"description": "Сувенирные открытки"}, headers=auth)
    assert r.json()["status"] == "active"
    r = client.patch(f"{API}/listings/{bad['id']}", json={"description": "А вот поддельные часы"}, headers=auth)
    assert r.json()["status"] == "rejected"

    short = client.post(f"{API}/listings/{bad['id']}/appeal", json={"text": "нет"}, headers=auth)
    assert short.status_code == 422
    r = client.post(f"{API}/listings/{bad['id']}/appeal", json={"text": "Это реплика, так и написано в описании"},
                    headers=auth)
    assert r.status_code == 201 and r.json()["kind"] == "appeal"
    assert client.post(f"{API}/listings/{bad['id']}/appeal", json={"text": "Ещё раз прошу проверить"},
                       headers=auth).status_code == 409

    mod_token = login_as("+77010000009")
    mod_auth = {"Authorization": f"Bearer {mod_token}"}
    assert client.get(f"{API}/moderation/queue", headers=mod_auth).status_code == 403
    repo.set_role("+77010000009", "moderator")
    queue = client.get(f"{API}/moderation/queue", headers=mod_auth).json()
    case = next(i["case"] for i in queue if i["listing"]["id"] == bad["id"])
    r = client.post(f"{API}/moderation/cases/{case['id']}/resolve", json={"decision": "approve", "note": "Реплика"},
                    headers=mod_auth)
    assert r.json()["decision"] == "approve"
    assert client.get(f"{API}/listings/{bad['id']}").json()["status"] == "active"
    kinds = [e["kind"] for e in client.get(f"{API}/listings/{bad['id']}/history", headers=auth).json()]
    assert kinds.count("moderation") >= 3


def test_three_reports_hide_listing_until_moderator_decides():
    from app.core import repo

    seller = login_as("+77010000004")
    listing = _post(seller)
    reporters = [login_as(f"+7701000001{i}") for i in range(3)]
    for i, token in enumerate(reporters):
        auth = {"Authorization": f"Bearer {token}"}
        r = client.post(f"{API}/listings/{listing['id']}/report", json={"reason": "fraud", "text": "Просит предоплату"},
                        headers=auth)
        if i == 0:
            assert client.post(f"{API}/listings/{listing['id']}/report", json={"reason": "fraud"},
                               headers=auth).status_code == 409  # one report per person
        assert r.status_code == 201
    assert client.get(f"{API}/listings/{listing['id']}").status_code == 404  # hidden after 3 reports
    seller_auth = {"Authorization": f"Bearer {seller}"}
    assert client.post(f"{API}/listings/{listing['id']}/report", json={"reason": "fraud"},
                       headers=seller_auth).status_code in (404, 409)

    repo.set_role("+77010000009", "moderator")
    mod_auth = {"Authorization": f"Bearer {login_as('+77010000009')}"}
    cases = [i["case"] for i in client.get(f"{API}/moderation/queue", headers=mod_auth).json()
             if i["listing"]["id"] == listing["id"]]
    assert len(cases) == 3
    for c in cases:
        client.post(f"{API}/moderation/cases/{c['id']}/resolve", json={"decision": "dismiss"}, headers=mod_auth)
    assert client.get(f"{API}/listings/{listing['id']}").json()["status"] == "active"


def test_web_moderation_page_and_report_form():
    from app.core import repo

    seller = login_as("+77010000005")
    listing = _post(seller, description="Предоплата обязательна")
    buyer = login_as("+77010000006")
    client.cookies.set("sauda_session", seller)
    try:
        page = client.get(f"/listing/{listing['id']}").text
        assert "Объявление проверяет модератор" in page and "Просьба о предоплате" in page
        assert client.get("/moderation").status_code == 404  # not a moderator
    finally:
        client.cookies.clear()
    clean = _post(seller)
    client.cookies.set("sauda_session", buyer)
    try:
        assert "Пожаловаться" in client.get(f"/listing/{clean['id']}").text
        r = client.post(f"/listing/{clean['id']}/report", data={"reason": "sold"}, follow_redirects=False)
        assert "reported=1" in r.headers["location"]
    finally:
        client.cookies.clear()
    repo.set_role("+77010000006", "moderator")
    client.cookies.set("sauda_session", buyer)
    try:
        page = client.get("/moderation").text
        assert "Очередь модерации" in page and listing["title"] in page
    finally:
        client.cookies.clear()


# ---------- admin panel, RBAC, audit log ----------

def _staff(phone: str, role: str) -> dict:
    from app.core import repo

    token = login_as(phone)
    repo.set_role(phone, role)
    return {"Authorization": f"Bearer {token}"}


def test_rbac_permissions_per_role():
    user = {"Authorization": f"Bearer {login_as('+77010000020')}"}
    support = _staff("+77010000021", "support")
    moderator = _staff("+77010000022", "moderator")
    admin = _staff("+77010000023", "admin")
    for headers, users_ok, queue_ok, audit_ok in [(user, 403, 403, 403), (support, 200, 403, 403),
                                                  (moderator, 403, 200, 403), (admin, 200, 200, 200)]:
        assert client.get(f"{API}/admin/users", headers=headers).status_code == users_ok
        assert client.get(f"{API}/moderation/queue", headers=headers).status_code == queue_ok
        assert client.get(f"{API}/admin/audit", headers=headers).status_code == audit_ok
    target = login_as("+77010000024")
    target_id = client.get(f"{API}/profile/me", headers={"Authorization": f"Bearer {target}"}).json()["id"]
    assert client.post(f"{API}/admin/users/{target_id}/role", json={"role": "admin"},
                       headers=support).status_code == 403  # support cannot grant roles


def test_block_signs_out_hides_listings_and_is_audited():
    admin = _staff("+77010000025", "admin")
    seller = login_as("+77010000026")
    seller_auth = {"Authorization": f"Bearer {seller}"}
    listing = _post(seller)
    seller_id = client.get(f"{API}/profile/me", headers=seller_auth).json()["id"]

    assert client.post(f"{API}/admin/users/{seller_id}/block", json={"reason": "x"}, headers=admin).status_code == 422
    r = client.post(f"{API}/admin/users/{seller_id}/block", json={"reason": "Мошенничество"}, headers=admin)
    assert r.json()["blocked"] is True
    assert client.get(f"{API}/profile/me", headers=seller_auth).status_code == 401  # session revoked
    client.post(f"{API}/auth/start", json={"phone": "+77010000026"})
    r = client.post(f"{API}/auth/verify", json={"phone": "+77010000026", "code": "1234"})
    assert r.status_code == 403
    assert listing["id"] not in [x["id"] for x in client.get(f"{API}/search").json()]

    client.post(f"{API}/admin/users/{seller_id}/unblock", headers=admin)
    assert listing["id"] in [x["id"] for x in client.get(f"{API}/search").json()]
    actions = [e["action"] for e in client.get(f"{API}/admin/audit", params={"target_id": seller_id},
                                               headers=admin).json()]
    assert [a for a in actions if a.startswith("user.")] == ["user.unblock", "user.block"]
    assert "auth.login_blocked" in actions  # the blocked person tried to sign in: the journal has it

    me = client.get(f"{API}/profile/me", headers=admin).json()["id"]
    assert client.post(f"{API}/admin/users/{me}/block", json={"reason": "тест"}, headers=admin).status_code == 409
    assert client.post(f"{API}/admin/users/{me}/role", json={"role": "user"}, headers=admin).status_code == 409


def test_admin_categories_and_forced_archive():
    admin = _staff("+77010000027", "admin")
    slug = f"hobby-{uuid.uuid4().hex[:4]}"
    r = client.post(f"{API}/admin/categories", json={"slug": slug, "name": "Хобби", "name_kk": "Хобби"}, headers=admin)
    assert r.status_code == 201
    assert client.post(f"{API}/admin/categories", json={"slug": "Bad Slug", "name": "Хобби", "name_kk": "Хобби"},
                       headers=admin).status_code == 422
    r = client.patch(f"{API}/admin/categories/{slug}", json={"name": "Хобби и творчество", "name_kk": "Хобби"},
                     headers=admin)
    assert r.json()["name"] == "Хобби и творчество"
    listing = _post(login_as("+77010000028"))
    r = client.post(f"{API}/admin/listings/{listing['id']}/archive", json={"reason": "Нарушение правил"},
                    headers=admin)
    assert r.json()["status"] == "archived"
    actions = {e["action"] for e in client.get(f"{API}/admin/audit", headers=admin).json()}
    assert {"category.create", "category.rename", "listing.archive"} <= actions


def test_web_admin_page_only_for_staff():
    from app.core import repo

    token = login_as("+77010000029")
    client.cookies.set("sauda_session", token)
    try:
        assert client.get("/admin").status_code == 404
        repo.set_role("+77010000029", "admin")
        page = client.get("/admin?tab=users&q=7010000029").text
        assert "Администрирование" in page and "+77010000029" in page
        assert "Журнал действий" in client.get("/admin?tab=audit").text
    finally:
        client.cookies.clear()


def test_sms_rate_limit_and_security_headers():
    for _ in range(10):
        assert client.post(f"{API}/auth/start", json={"phone": "+77010000030"}).status_code == 200
    r = client.post(f"{API}/auth/start", json={"phone": "+77010000030"})
    assert r.status_code == 429 and "Retry-After" in r.headers
    page = client.get("/")
    assert page.headers["X-Frame-Options"] == "DENY"
    assert "default-src 'self'" in page.headers["Content-Security-Policy"]
    assert page.headers["X-Content-Type-Options"] == "nosniff"


# ---------- chat ----------

def test_chat_dialog_unread_and_warning():
    seller = login_as("+77010000040")
    buyer = login_as("+77010000041")
    s_auth, b_auth = {"Authorization": f"Bearer {seller}"}, {"Authorization": f"Bearer {buyer}"}
    listing = _post(seller)

    assert client.post(f"{API}/chats", json={"listing_id": listing["id"]}, headers=s_auth).status_code == 409
    r = client.post(f"{API}/chats", json={"listing_id": listing["id"], "text": "Здравствуйте, ещё продаётся?"},
                    headers=b_auth)
    assert r.status_code == 201
    conv = r.json()
    again = client.post(f"{API}/chats", json={"listing_id": listing["id"]}, headers=b_auth).json()
    assert again["id"] == conv["id"]  # one dialog per listing and person

    assert client.get(f"{API}/chats/unread", headers=s_auth).json()["unread"] == 1
    seller_list = client.get(f"{API}/chats", headers=s_auth).json()
    assert seller_list[0]["id"] == conv["id"] and seller_list[0]["unread"] == 1
    thread = client.get(f"{API}/chats/{conv['id']}", headers=s_auth).json()
    assert [m["mine"] for m in thread["messages"]] == [False]
    assert client.get(f"{API}/chats/unread", headers=s_auth).json()["unread"] == 0  # read on open

    r = client.post(f"{API}/chats/{conv['id']}/messages", json={"text": "Да. Нужна предоплата на карту"},
                    headers=s_auth)
    last_id = r.json()["id"]
    msgs = client.get(f"{API}/chats/{conv['id']}", headers=b_auth).json()["messages"]
    assert msgs[-1]["warning"] is True and msgs[-1]["mine"] is False
    assert client.get(f"{API}/chats/{conv['id']}", params={"after": last_id}, headers=b_auth).json()["messages"] == []

    outsider = {"Authorization": f"Bearer {login_as('+77010000042')}"}
    assert client.get(f"{API}/chats/{conv['id']}", headers=outsider).status_code == 404


def test_chat_block_stops_both_sides():
    seller = {"Authorization": f"Bearer {login_as('+77010000043')}"}
    buyer = {"Authorization": f"Bearer {login_as('+77010000044')}"}
    listing = _post(seller["Authorization"].split()[1])
    conv = client.post(f"{API}/chats", json={"listing_id": listing["id"], "text": "Привет"}, headers=buyer).json()

    r = client.post(f"{API}/chats/{conv['id']}/block", headers=seller)
    assert r.json()["blocked_by_me"] is True
    assert client.post(f"{API}/chats/{conv['id']}/messages", json={"text": "?"}, headers=buyer).status_code == 403
    assert client.post(f"{API}/chats/{conv['id']}/messages", json={"text": "!"}, headers=seller).status_code == 403
    assert client.get(f"{API}/chats/{conv['id']}", headers=buyer).json()["conversation"]["blocked_me"] is True

    client.post(f"{API}/chats/{conv['id']}/unblock", headers=seller)
    assert client.post(f"{API}/chats/{conv['id']}/messages", json={"text": "ок"}, headers=buyer).status_code == 201


def test_chat_only_on_open_listings_and_rate_limited():
    seller = login_as("+77010000045")
    buyer = {"Authorization": f"Bearer {login_as('+77010000046')}"}
    listing = _post(seller)
    conv = client.post(f"{API}/chats", json={"listing_id": listing["id"]}, headers=buyer).json()
    for i in range(30):
        client.post(f"{API}/chats/{conv['id']}/messages", json={"text": f"m{i}"}, headers=buyer)
    assert client.post(f"{API}/chats/{conv['id']}/messages", json={"text": "x"}, headers=buyer).status_code == 429

    _status(seller, listing["id"], "archived")
    assert client.post(f"{API}/chats", json={"listing_id": listing["id"]}, headers=buyer).status_code == 404
    assert client.post(f"{API}/chats", json={"listing_id": "Lnope"}, headers=buyer).status_code == 404


def test_web_chat_flow():
    seller = login_as("+77010000047")
    listing = _post(seller)
    buyer = login_as("+77010000048")
    client.cookies.set("sauda_session", buyer)
    try:
        r = client.post(f"/listing/{listing['id']}/chat", data={"text": "Добрый день"}, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"].startswith("/chats/")
        url = r.headers["location"]
        page = client.get(url).text
        assert "Добрый день" in page and "Не переводите деньги продавцу напрямую" in page
        r = client.post(url, data={"text": "Второе"}, headers={"x-requested-with": "fetch"})
        assert r.json() == {"ok": True}
        assert [m["body"] for m in client.get(f"{url}/poll").json()["messages"]] == ["Добрый день", "Второе"]
        client.cookies.set("sauda_session", seller)
        assert '<b class="count">2</b>' in client.get("/").text
    finally:
        client.cookies.clear()


def test_web_login_flow_and_safe_redirect():
    r = client.post("/login", data={"phone": "+77010000049"})
    assert r.status_code == 200 and 'name="code"' in r.text
    r = client.post("/login", data={"phone": "+77010000049", "code": "1234", "next": "/\\evil.example"},
                    follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/profile"
    client.cookies.clear()


# ---------- notifications ----------

def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_chat_notification_dedup_and_read_on_open():
    from app.core import channels, notify

    seller, buyer = login_as("+77010000050"), login_as("+77010000051")
    listing = _post(seller)
    seller_id = client.get(f"{API}/profile/me", headers=_auth(seller)).json()["id"]
    notify.add_device(seller_id, "test-device-token-0000000001", "android")
    before = len(channels.push.sent)
    conv = client.post(f"{API}/chats", json={"listing_id": listing["id"], "text": "Первое"}, headers=_auth(buyer)).json()
    client.post(f"{API}/chats/{conv['id']}/messages", json={"text": "Второе"}, headers=_auth(buyer))

    items = client.get(f"{API}/notifications", headers=_auth(seller)).json()
    chat_items = [n for n in items if n["kind"] == "chat"]
    assert len(chat_items) == 1 and chat_items[0]["body"] == "Второе"  # one per dialog while unread
    assert chat_items[0]["link"] == f"/chats/{conv['id']}"
    assert len(channels.push.sent) == before + 1  # pushed once, not per message
    client.get(f"{API}/chats/{conv['id']}", headers=_auth(seller))
    assert client.get(f"{API}/notifications/unread", headers=_auth(seller)).json()["unread"] == 0


def test_moderation_decision_notifies_owner_by_settings():
    from app.core import channels

    owner = login_as("+77010000052")
    moderator = _staff("+77010000053", "moderator")
    r = client.put(f"{API}/notifications/settings", headers=_auth(owner),
                   json={"prefs": {"moderation": {"push": True, "sms": True, "email": True}}, "email": "a@example.com"})
    assert r.json()["prefs"]["moderation"]["sms"] is True and r.json()["email"] == "a@example.com"
    assert r.json()["prefs"]["chat"]["push"] is True  # untouched kinds keep defaults
    sms_before, mail_before = len(channels.sms.sent), len(channels.email.sent)

    listing = _post(owner, title="Продам оружие травмат")  # forbidden word: rejected automatically
    assert listing["status"] == "rejected"
    titles = [n["title"] for n in client.get(f"{API}/notifications", headers=_auth(owner)).json()]
    assert "Объявление отклонено модератором" in titles
    assert len(channels.sms.sent) == sms_before + 1 and len(channels.email.sent) == mail_before + 1

    client.post(f"{API}/listings/{listing['id']}/appeal", json={"text": "Это сигнальный пистолет, разрешён"},
                headers=_auth(owner))
    case = client.get(f"{API}/moderation/queue", headers=moderator).json()
    case_id = next(c["case"]["id"] for c in case if c["case"]["listing_id"] == listing["id"]
                   and c["case"]["kind"] == "appeal")
    client.post(f"{API}/moderation/cases/{case_id}/resolve", json={"decision": "approve", "note": "Ок"},
                headers=moderator)
    titles = [n["title"] for n in client.get(f"{API}/notifications", headers=_auth(owner)).json()]
    assert titles[0] == "Объявление прошло проверку и опубликовано"
    r = client.post(f"{API}/notifications/read", json={}, headers=_auth(owner))
    assert r.json()["unread"] == 0


def test_reserve_expiry_notifies_and_bad_email_rejected():
    from datetime import timedelta

    from app.core import repo
    from app.core.db import utcnow

    owner = login_as("+77010000054")
    listing = _post(owner)
    _status(owner, listing["id"], "reserved")
    repo.update_listing(listing["id"], None, "test", {"reserved_until": utcnow() - timedelta(minutes=1)})
    repo.expire_due()
    titles = [n["title"] for n in client.get(f"{API}/notifications", headers=_auth(owner)).json()]
    assert "Резерв закончился, объявление снова активно" in titles
    assert client.put(f"{API}/notifications/settings", json={"prefs": {}, "email": "not-an-email"},
                      headers=_auth(owner)).status_code == 422
    assert client.post(f"{API}/notifications/devices", json={"token": "short"}, headers=_auth(owner)).status_code == 422


def test_web_notifications_page_and_settings():
    from app.core import notify

    token = login_as("+77010000055")
    me = client.get(f"{API}/profile/me", headers=_auth(token)).json()["id"]
    notify.notify(me, "listing", "Проверка уведомления", "текст", "/catalog")
    client.cookies.set("sauda_session", token)
    try:
        assert 'class="count">1<' in client.get("/catalog").text.replace(" ", "")  # bell counter
        page = client.get("/notifications").text
        assert "Проверка уведомления" in page and "is-new" in page
        r = client.post("/notifications/settings", data={"chat.push": "on", "chat.sms": "on", "email": "x@example.com"},
                        follow_redirects=False)
        assert r.status_code == 303
        prefs, email = notify.get_settings(me)
        assert prefs["chat"]["sms"] is True and prefs["moderation"]["push"] is False and email == "x@example.com"
    finally:
        client.cookies.clear()


def test_mobizon_request_shape(monkeypatch):
    from app.core import channels
    from app.core.config import settings

    seen = {}

    class Resp:
        def raise_for_status(self):
            pass

        def json(self):
            return {"code": 0, "data": {"messageId": "1"}, "message": ""}

    def fake_post(url, params=None, data=None, timeout=None):
        seen.update(url=url, params=params, data=data)
        return Resp()

    monkeypatch.setattr(channels.httpx, "post", fake_post)
    monkeypatch.setattr(settings, "mobizon_api_key", "test-key")
    channels.MobizonSms().send("+77010000056", "Код 1234")
    assert seen["url"].endswith("/service/message/sendSmsMessage")
    assert seen["params"]["apiKey"] == "test-key" and seen["params"]["output"] == "json"
    assert seen["data"] == {"recipient": "77010000056", "text": "Код 1234"}


# ---------- favorites and price watch ----------

def test_favorites_and_price_drop_notification():
    seller, fan, watcher = login_as("+77010000060"), login_as("+77010000061"), login_as("+77010000062")
    listing = _post(seller, price=100000)
    lid = listing["id"]
    assert client.put(f"{API}/favorites/{lid}", json={}, headers=_auth(seller)).status_code == 409  # own
    assert client.put(f"{API}/favorites/{lid}", json={}, headers=_auth(fan)).json()["watch"] is False
    r = client.put(f"{API}/favorites/{lid}", json={"watch": True, "target_price": 85000}, headers=_auth(watcher))
    assert r.json()["watch"] is True and float(r.json()["price_at_add"]) == 100000
    assert lid in client.get(f"{API}/favorites/ids", headers=_auth(fan)).json()

    client.patch(f"{API}/listings/{lid}/price", json={"price": 90000}, headers=_auth(seller))
    price_titles = lambda t: [n for n in client.get(f"{API}/notifications", headers=_auth(t)).json()
                              if n["kind"] == "price"]
    assert price_titles(watcher) == []  # target 85 000 not reached yet
    client.patch(f"{API}/listings/{lid}/price", json={"price": 80000}, headers=_auth(seller))
    got = price_titles(watcher)
    assert len(got) == 1 and "100 000" not in got[0]["body"] and "80 000" in got[0]["body"]
    assert price_titles(fan) == []  # saved without watching

    favs = client.get(f"{API}/favorites", headers=_auth(fan)).json()
    assert favs[0]["listing"]["id"] == lid and float(favs[0]["listing"]["price"]) == 80000
    client.delete(f"{API}/favorites/{lid}", headers=_auth(fan))
    assert client.get(f"{API}/favorites", headers=_auth(fan)).json() == []


def test_web_favorite_toggle_and_page():
    seller = login_as("+77010000063")
    listing = _post(seller)
    r = client.post(f"/favorites/{listing['id']}", headers={"x-requested-with": "fetch"})
    assert r.status_code == 401 and r.json()["login"].startswith("/login")
    client.cookies.set("sauda_session", login_as("+77010000064"))
    try:
        r = client.post(f"/favorites/{listing['id']}", headers={"x-requested-with": "fetch"})
        assert r.json() == {"fav": True, "watch": False}
        r = client.post(f"/favorites/{listing['id']}", data={"what": "watch"}, headers={"x-requested-with": "fetch"})
        assert r.json() == {"fav": True, "watch": True}
        page = client.get("/favorites").text
        assert listing["title"] in page and "Слежу за ценой" in page
        assert f'data-fav="{listing["id"]}"' in client.get(f"/listing/{listing['id']}").text
    finally:
        client.cookies.clear()


# ---------- paid access and payments ----------

def test_paywall_and_payment_flow(monkeypatch):
    import hashlib
    import hmac
    import json as _json

    from app.core.config import settings

    monkeypatch.setattr(settings, "paywall_enabled", True)
    monkeypatch.setattr(settings, "price_month", 0)
    token = login_as("+77010000070")
    me = _auth(token)
    params = client.post(f"{API}/bot/parse", json={"text": "куплю iPhone до 400 000"}).json()
    assert client.post(f"{API}/bot/matches", json=params, headers=me).status_code == 402
    body = {"direction": "buy", "title": "Куплю велосипед", "description": "", "category": "other", "price": 50000,
            "city": "Алматы"}
    assert client.post(f"{API}/listings", json=body, headers=me).status_code == 402
    assert _post(token)["status"] == "active"  # selling stays free

    plans = client.get(f"{API}/payments/plans").json()
    assert plans["paywall"] is True and [p["id"] for p in plans["plans"] if p["kind"] == "access"] == ["day"]  # month price set to 0 here
    assert client.post(f"{API}/payments", json={"plan": "month", "idempotency_key": "k-month-0001"},
                       headers=me).status_code == 409
    p1 = client.post(f"{API}/payments", json={"plan": "day", "idempotency_key": "k-day-00000001"}, headers=me).json()
    again = client.post(f"{API}/payments", json={"plan": "day", "idempotency_key": "k-day-00000001"}, headers=me).json()
    assert again["id"] == p1["id"] and p1["amount"] == 50 and p1["checkout_url"].startswith("/pay/test/")

    raw = _json.dumps({"payment_id": p1["id"], "status": "paid", "provider_ref": "T1"}).encode()
    assert client.post(f"{API}/payments/webhook/test", content=raw, headers={"x-signature": "bad"}).status_code == 401
    sig = hmac.new(settings.payment_webhook_secret.encode(), raw, hashlib.sha256).hexdigest()
    for _ in range(2):  # a repeated callback must not extend access twice
        r = client.post(f"{API}/payments/webhook/test", content=raw, headers={"x-signature": sig})
        assert r.json() == {"ok": True, "status": "paid"}
    access = client.get(f"{API}/payments/access", headers=me).json()
    assert access["active"] is True
    hist = client.get(f"{API}/payments", headers=me).json()
    assert hist[0]["status"] == "paid" and hist[0]["period_end"] == access["until"]
    assert client.post(f"{API}/bot/matches", json=params, headers=me).status_code == 200
    assert client.post(f"{API}/listings", json=body, headers=me).status_code == 201

    p2 = client.post(f"{API}/payments", json={"plan": "day", "idempotency_key": "k-day-00000002"}, headers=me).json()
    client.cookies.set("sauda_session", token)
    try:
        r = client.post(f"/pay/test/{p2['id']}", data={"answer": "pay"}, follow_redirects=False)
        assert r.status_code == 303 and "done" in r.headers["location"]
        until2 = client.get(f"{API}/payments/access", headers=me).json()["until"]
        assert until2 > access["until"]  # the second period starts where the first ends
        assert "Мои платежи" in client.get("/access").text
        # PAY-002: a receipt for a paid payment, none for an unpaid one, never for someone else
        rec = client.get(f"{API}/payments/{p1['id']}/receipt", headers=me).json()
        assert rec["payment"]["amount"] == 50 and rec["payment"]["provider_ref"] == "T1" and "+7701" in rec["payer"]
        assert "0000070" not in rec["payer"]
        page = client.get(f"/access/receipt/{p1['id']}")
        assert page.status_code == 200 and "Квитанция об оплате" in page.text and "T1" in page.text
        assert f"/access/receipt/{p1['id']}" in client.get("/access").text
        p4 = client.post(f"{API}/payments", json={"plan": "day", "idempotency_key": "k-day-00000004"}, headers=me).json()
        assert client.get(f"{API}/payments/{p4['id']}/receipt", headers=me).status_code == 409
    finally:
        client.cookies.clear()
    other = _auth(login_as("+77010000071"))
    p3 = client.post(f"{API}/payments", json={"plan": "day", "idempotency_key": "k-day-00000002"}, headers=other)
    assert p3.status_code == 409  # someone else's key
    assert client.get(f"{API}/payments/{p1['id']}/receipt", headers=other).status_code == 404


def test_web_bot_paywall(monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "paywall_enabled", True)
    page = client.get("/bot", params={"q": "куплю ноутбук Lenovo"}).text
    assert "Открыть доступ" in page and "Совпадения:" not in page
    monkeypatch.setattr(settings, "paywall_enabled", False)
    assert "Совпадения:" in client.get("/bot", params={"q": "куплю ноутбук Lenovo"}).text


# ---------- reputation: deals, reviews, levels, statistics ----------

def test_levels_by_sales():
    from app.modules.reputation import level_for

    assert [level_for(n) for n in (0, 1, 5, 20, 50, 100, 500)] == [
        None, "Начинающий продавец", "Активный продавец", "Опытный продавец", "Профессиональный продавец",
        "Эксперт продаж", "Мастер продаж"]


def _bought_with_code(seller: str, buyer: str, buyer_phone: str) -> str:
    """A safe-deal order sent by delivery and closed by the buyer with the receipt code."""
    import re

    from app.core import channels

    lid = _post(seller, delivery=True, price=9000)["id"]
    order = client.post(f"{API}/orders", json={"listing_id": lid}, headers=_auth(buyer)).json()
    client.post(f"{API}/payments/{order['payment_id']}/test-answer", json={"answer": "pay"}, headers=_auth(buyer))
    assert client.post(f"{API}/orders/{order['id']}/ship", json={}, headers=_auth(seller)).status_code == 200
    sms = next(a[1] for a in reversed(channels.sms.sent) if a[0] == buyer_phone and "код получения" in a[1])
    code = re.search(r"»: (\d{6})", sms).group(1)
    done = client.post(f"{API}/orders/{order['id']}/receive", json={"code": code}, headers=_auth(buyer)).json()
    assert done["status"] == "completed" and done["can_review"]
    return order["id"]


def test_deal_review_rating_after_three_and_reply():
    seller = login_as("+77010000080")
    seller_id = client.get(f"{API}/profile/me", headers=_auth(seller)).json()["id"]
    for i, rating in enumerate((5, 4, 2)):
        buyer = login_as(f"+7701000008{i + 1}")
        listing = _post(seller)
        lid = listing["id"]
        assert client.post(f"{API}/listings/{lid}/deal", headers=_auth(buyer)).status_code == 409  # still active
        _status(seller, lid, "sold")
        assert client.post(f"{API}/listings/{lid}/deal", headers=_auth(buyer)).status_code == 409  # never wrote
        conv = client.post(f"{API}/chats", json={"listing_id": lid}, headers=_auth(buyer))
        assert conv.status_code == 404  # sold listings take no new dialogs
        assert client.put(f"{API}/listings/{lid}/review", json={"rating": 5}, headers=_auth(buyer)).status_code == 403
        assert client.post(f"{API}/listings/{lid}/deal", headers=_auth(seller)).status_code == 409  # self
        # buyer who wrote while it was active
        listing2 = _post(seller)
        client.post(f"{API}/chats", json={"listing_id": listing2["id"], "text": "Беру"}, headers=_auth(buyer))
        _status(seller, listing2["id"], "sold")
        assert client.post(f"{API}/listings/{listing2['id']}/deal", headers=_auth(buyer)).status_code == 201
        # a purchase confirmed from the chat counts as a sale, but only the receipt code gives a review
        assert client.put(f"{API}/listings/{listing2['id']}/review", json={"rating": 5},
                          headers=_auth(buyer)).status_code == 403
        order = _bought_with_code(seller, buyer, f"+7701000008{i + 1}")
        r = client.put(f"{API}/orders/{order}/review", json={"rating": rating, "text": f"Отзыв {i}"},
                       headers=_auth(buyer))
        assert r.status_code == 200 and r.json()["review_rating"] == rating
        p = client.get(f"{API}/users/{seller_id}").json()
        if i < 2:
            assert p["rating"] is None and p["reviews"] == []  # published from three ratings
    assert p["rating"] == 3.7 and len(p["reviews"]) == 3 and p["confirmed_sales"] == 6
    assert p["sales"] == 9 and p["level"] == "Активный продавец"
    assert "phone" not in p
    bad = next(r for r in p["reviews"] if r["rating"] == 2)
    good = next(r for r in p["reviews"] if r["rating"] == 5)
    assert client.post(f"{API}/reviews/{good['id']}/reply", json={"text": "Спасибо"},
                       headers=_auth(seller)).status_code == 409
    assert client.post(f"{API}/reviews/{bad['id']}/reply", json={"text": "Товар был исправен, жаль"},
                       headers=_auth(seller)).json() == {"ok": True}
    client.patch(f"{API}/profile/me", json={"hide_sales": True, "hide_since": True}, headers=_auth(seller))
    p = client.get(f"{API}/users/{seller_id}").json()
    assert p["sales"] is None and p["since"] is None and p["level"] == "Активный продавец"
    assert next(r for r in p["reviews"] if r["id"] == bad["id"])["reply"] == "Товар был исправен, жаль"


def test_listing_stats_for_owner_only():
    seller = login_as("+77010000085")
    listing = _post(seller)
    lid = listing["id"]
    client.get(f"{API}/listings/{lid}")  # anonymous
    client.get(f"{API}/listings/{lid}")  # same visitor again: not counted twice
    client.get(f"{API}/listings/{lid}", headers=_auth(seller))  # owner: not counted
    fan = login_as("+77010000086")
    client.get(f"{API}/listings/{lid}", headers=_auth(fan))
    client.put(f"{API}/favorites/{lid}", json={"watch": True}, headers=_auth(fan))
    stats = client.get(f"{API}/listings/{lid}/stats", headers=_auth(seller)).json()
    assert stats["views_total"] == 2 and stats["favorites"] == 1 and stats["watching_price"] == 1
    assert len(stats["views_7d"]) == 7 and stats["views_7d"][-1][1] == 2
    assert client.get(f"{API}/listings/{lid}/stats", headers=_auth(fan)).status_code == 404
    client.cookies.set("sauda_session", seller)
    try:
        page = client.get(f"/listing/{lid}").text
        assert "Статистика" in page and "Просмотры" in page
        assert "Как меня видят другие" in client.get("/profile").text
    finally:
        client.cookies.clear()


# ---------- search tasks ----------

def _task(token, word, **params):
    return client.post(f"{API}/tasks", json={"params": {"text": word, "keywords": [word]} | params},
                       headers=_auth(token))


def test_search_task_announces_new_and_changed_once():
    from app.modules import tasks

    seller = login_as("+77010000090")
    buyer = login_as("+77010000091")
    old = _post(seller, title="Zorblax старый")
    r = _task(buyer, "zorblax")
    assert r.status_code == 201
    task = r.json()
    assert task["results"] == 1  # first run fills results without notifications
    assert tasks.run_all() == 0
    second = _task(buyer, "zorblax", city="Алматы").json()
    fresh = _post(seller, title="Zorblax новый")
    assert tasks.run_all() == 1  # one notification although the listing fits two tasks
    notes = client.get(f"{API}/notifications", headers=_auth(buyer)).json()
    match = next(n for n in notes if n["link"] == f"/listing/{fresh['id']}")
    assert "Задания:" in match["body"]
    assert tasks.run_all() == 0  # unchanged results are not repeated
    client.patch(f"{API}/listings/{fresh['id']}/price", json={"price": 9000}, headers=_auth(seller))
    assert tasks.run_all() == 1
    # hiding removes a listing from all searches and can be undone
    client.put(f"{API}/tasks/hidden/{old['id']}", headers=_auth(buyer))
    ids = [x["listing"]["id"] for x in client.get(f"{API}/tasks/{task['id']}/results", headers=_auth(buyer)).json()]
    assert old["id"] not in ids and fresh["id"] in ids
    client.delete(f"{API}/tasks/hidden/{old['id']}", headers=_auth(buyer))
    # sold listings drop out of current results
    _status(seller, fresh["id"], "sold")
    ids = [x["listing"]["id"] for x in client.get(f"{API}/tasks/{task['id']}/results", headers=_auth(buyer)).json()]
    assert fresh["id"] not in ids and old["id"] in ids
    # pause, other people's tasks, delete
    p = client.patch(f"{API}/tasks/{second['id']}", json={"active": False}, headers=_auth(buyer)).json()
    assert p["active"] is False
    assert client.get(f"{API}/tasks/{task['id']}", headers=_auth(seller)).status_code == 404
    assert client.delete(f"{API}/tasks/{second['id']}", headers=_auth(buyer)).status_code == 204


def test_search_task_daily_limit_and_paywall_pause(monkeypatch):
    from app.core.config import settings
    from app.modules import tasks

    who = login_as("+77010000092")
    made = [_task(who, f"limit{i}") for i in range(20)]
    assert all(r.status_code == 201 for r in made)
    assert _task(who, "limit20").status_code == 429
    # editing does not count against the limit
    edit = client.patch(f"{API}/tasks/{made[0].json()['id']}", json={"params": {"text": "x", "keywords": ["xyz"]}},
                        headers=_auth(who))
    assert edit.status_code == 200
    monkeypatch.setattr(settings, "paywall_enabled", True)
    listed = client.get(f"{API}/tasks", headers=_auth(who)).json()
    assert all(t["paused_no_access"] for t in listed)
    assert _task(login_as("+77010000093"), "nopay").status_code == 402
    assert tasks.run_all() == 0


def test_web_task_from_bot_page():
    token = login_as("+77010000094")
    client.cookies.set("sauda_session", token)
    try:
        page = client.get("/bot", params={"q": "Ищу iPhone 15 до 500 000"}).text
        assert 'action="/tasks"' in page
        r = client.post("/tasks", data={"q": "Ищу iPhone 15 до 500 000", "category": "phones", "quantity": "1",
                                         "budget": "500 000", "city": "", "keywords": "iphone"},
                        follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"].startswith("/tasks/")
        page = client.get(r.headers["location"]).text
        assert "Ищу iPhone 15" in page and "Совпадения" in page
        assert "Ищу iPhone 15" in client.get("/tasks").text
    finally:
        client.cookies.clear()


def test_nlp_quality_on_labeled_set():
    """Per-field accuracy on tests/data/nlp_cases.jsonl must not drop below the agreed floor."""
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location("nlp_eval", Path(__file__).parents[1] / "scripts" / "nlp_eval.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    result = mod.evaluate()
    for group in ("ru", "kk", "mixed"):
        for field, accuracy in result[group].items():
            assert accuracy >= 0.9, (group, field, accuracy)


def test_compare_up_to_five_without_guessing():
    seller = login_as("+77010000095")
    from app.core.db import ListingRow, SessionLocal

    a = _post(seller, title="Сравнение A", price=100000)
    b = _post(seller, title="Сравнение B", price=90000)
    with SessionLocal.begin() as s:  # characteristics come from the category form, set directly here
        s.get(ListingRow, a["id"]).attributes = {"Память": "128 ГБ"}
        s.get(ListingRow, b["id"]).attributes = {"Цвет": "синий"}
    r = client.get(f"{API}/compare", params={"ids": f"{a['id']},{b['id']},{a['id']}"})
    assert r.status_code == 200, r.text
    data = r.json()
    assert len(data["columns"]) == 2
    assert [c["cheapest"] for c in data["columns"]] == [False, True]
    rows = {row["label"]: row for row in data["rows"]}
    assert rows["Память"]["values"] == ["128 ГБ", "не указано"]  # unknown stays unknown
    assert rows["Город"]["differs"] is False
    assert client.get(f"{API}/compare", params={"ids": a["id"]}).status_code == 422
    six = ",".join(_post(seller)["id"] for _ in range(6))
    assert len(client.get(f"{API}/compare", params={"ids": six}).json()["columns"]) == 5
    page = client.get("/compare", params={"ids": f"{a['id']},{b['id']}"}).text
    assert "самая низкая цена" in page and "не указано" in page


def test_search_synonyms_and_stems():
    from app.core.search_index import sql_match
    from app.modules.search import search_listings

    found = search_listings("айфон")
    assert found and all("iphone" in x.title.lower() for x in found)
    assert search_listings("ноутбуки")  # stem of "ноутбук"
    items = search_listings()
    assert sql_match(items, "zzzqqq") == []
    assert client.get(f"{API}/search", params={"q": "iphone", "sort": "relevant"}).status_code == 200


def test_opensearch_index_follows_listings():
    """Runs only with SAUDA_TEST_OPENSEARCH_URL (docker compose up -d search)."""
    import time

    import pytest

    from app.core import search_index

    if search_index.index is None:
        pytest.skip("OpenSearch backend not configured")
    search_index.index.recreate()
    seller = login_as("+77010000096")
    x = _post(seller, title="Квантовый самовар Q7")
    for _ in range(50):
        search_index.index.refresh()
        if x["id"] in search_index.index.ids("самовары"):
            break
        time.sleep(0.1)
    else:
        raise AssertionError("listing did not reach the index")
    assert [i["id"] for i in client.get(f"{API}/search", params={"q": "самовар", "sort": "relevant"}).json()] == [x["id"]]
    _status(seller, x["id"], "sold")
    assert client.get(f"{API}/search", params={"q": "самовар"}).json() == []  # status comes from the database


def test_kazakh_interface_and_switch():
    r = client.get("/lang/kk", params={"next": "/catalog"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/catalog"
    client.cookies.set("lang", "kk")
    try:
        page = client.get("/").text
        assert '<html lang="kk" ' in page and "Ақылды іздеу" in page and "Хабарландыру беру" in page
        assert "Смартфондар" in page  # category names come from data and are translated too
        assert "Кіру және тіркелу" in client.get("/login").text
    finally:
        client.cookies.clear()
    assert '<html lang="ru" ' in client.get("/").text
    assert '<html lang="kk" ' in client.get("/", headers={"Accept-Language": "kk-KZ,ru;q=0.8"}).text
    assert client.get("/lang/xx", params={"next": "//evil.example"}, follow_redirects=False).headers["location"] == "/profile"


def test_every_template_string_has_kazakh():
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location("i18n_check", Path(__file__).parents[1] / "scripts" / "i18n_check.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.missing() == []


def test_seo_pages_and_app_links(monkeypatch):
    import json as _json

    from app.core.config import settings

    robots = client.get("/robots.txt").text
    assert "Disallow: /profile" in robots and "Sitemap:" in robots
    sitemap = client.get("/sitemap.xml")
    assert sitemap.headers["content-type"].startswith("application/xml") and "/sitemap-listings-1.xml" in sitemap.text
    assert "/listing/" in client.get("/sitemap-listings-1.xml").text
    seller = login_as("+77010000097")
    x = _post(seller, title="SEO телефон")
    page = client.get(f"/listing/{x['id']}").text
    assert 'property="og:title" content="SEO телефон"' in page and 'rel="canonical"' in page
    ld = page.split('<script type="application/ld+json">')[1].split("</script>")[0]
    data = _json.loads(ld)
    assert data["@type"] == "Product" and data["offers"]["priceCurrency"] == "KZT"
    _status(seller, x["id"], "sold")
    assert 'content="noindex"' in client.get(f"/listing/{x['id']}").text
    assert client.get("/.well-known/assetlinks.json").status_code == 404
    monkeypatch.setattr(settings, "android_sha256", "AA:BB")
    links = client.get("/.well-known/assetlinks.json").json()
    assert links[0]["target"]["sha256_cert_fingerprints"] == ["AA:BB"]


def test_openapi_contract_is_up_to_date():
    """docs/api/openapi.json is the contract for the app and other clients; regenerate with scripts/export_openapi.py."""
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location("export_openapi", Path(__file__).parents[1] / "scripts" / "export_openapi.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.TARGET.read_text(encoding="utf-8") == mod.contract(), "run scripts/export_openapi.py"
    r = client.get(f"{API}/search", params={"limit": 2, "offset": 0})
    assert len(r.json()) <= 2 and int(r.headers["x-total-count"]) >= len(r.json())


def test_monitoring_and_feedback():
    r = client.get(f"{API}/health/ready")
    assert r.status_code == 200 and r.json()["status"] == "ready" and r.headers["x-request-id"]
    assert client.get(f"{API}/health", headers={"X-Request-ID": "abc123"}).headers["x-request-id"] == "abc123"
    text = client.get("/metrics").text
    assert 'sauda_requests_total{method="GET",route="/api/v1/health/ready",status="200"}' in text
    assert "sauda_request_seconds_bucket" in text
    user = login_as("+77010000103")
    assert client.post(f"{API}/feedback", json={"kind": "bug", "text": "Не грузится фото"}, headers=_auth(user)).status_code == 201
    assert client.post(f"{API}/feedback", json={"kind": "bad", "text": "x"}).status_code == 422
    assert client.get(f"{API}/feedback", headers=_auth(user)).status_code == 403
    for _ in range(10):
        client.post(f"{API}/feedback", json={"text": "ещё одно"}, headers=_auth(user))
    assert client.post(f"{API}/feedback", json={"text": "лишнее"}, headers=_auth(user)).status_code == 429
    r = client.post("/feedback", data={"kind": "idea", "text": "Добавьте тёмную тему"})
    assert r.status_code == 200 and "Спасибо" in r.text


def test_home_film_switch(monkeypatch):
    from app.web.ui import templates

    page = client.get("/").text
    assert "data-hero-film" in page  # app.js fetches the film only after load
    js = client.get("/static/js/app.js").text
    for name in ("hero-film.mp4", "hero-loop.mp4", "hero-loop.webm"):  # full size, old computers, no H.264
        assert name in js
        r = client.get(f"/static/video/{name}", headers={"Range": "bytes=0-99"})
        assert r.status_code == 206  # Safari plays only files served in parts
        assert r.headers["content-type"] == f"video/{name[-4:].strip('.')}"
    three = client.get("/static/vendor/three/three.module.min.js", headers={"Accept-Encoding": "gzip"})
    assert three.headers["content-encoding"] == "gzip"
    assert "immutable" in three.headers["cache-control"]
    assert client.get("/static/css/app.css").headers["cache-control"] == "public, max-age=3600"
    monkeypatch.setitem(templates.env.globals, "hero_3d", False)
    assert "data-hero-film" not in client.get("/").text


def test_installable_web_app():
    m = client.get("/manifest.webmanifest")
    assert m.headers["content-type"].startswith("application/manifest+json")
    data = m.json()
    assert data["display"] == "standalone" and {i["sizes"] for i in data["icons"]} == {"192x192", "512x512"}
    for icon in data["icons"]:
        assert client.get(icon["src"]).status_code == 200
    sw = client.get("/sw.js")
    assert sw.headers["cache-control"] == "no-cache" and "/static/css/app.css?v=" in sw.text and "/*ASSETS*/" not in sw.text
    assert client.get("/offline").status_code == 200
    assert 'rel="manifest"' in client.get("/").text


def test_category_tree_and_characteristics():
    from app.core import repo as r

    cats = r.categories()
    sections = [c for c in cats if c.parent is None]
    assert len(sections) >= 15 and len(cats) >= 90
    assert all(c.parent in {s.slug for s in sections} for c in cats if c.parent)  # two levels only
    assert {"cars", "apartments", "tires", "repair-services"} <= {c.slug for c in cats}
    # the catalogue landing lists sections, a section shows its subcategories, a leaf shows characteristic filters
    assert "Транспорт" in client.get("/catalog").text
    page = client.get("/catalog", params={"category": "transport"}).text
    assert 'class="subcats"' in page and "Легковые автомобили" in page
    page = client.get("/catalog", params={"category": "phones"}).text
    assert 'name="attr"' in page and "Бренд:Apple" in page
    # filter by characteristic: only Apple phones remain
    items = client.get("/api/v1/search", params={"category": "phones", "attr": "Бренд:Apple"}).json()
    assert items and all(x["attributes"]["Бренд"] == "Apple" for x in items)
    assert len(client.get("/api/v1/search", params={"category": "phones"}).json()) > len(items)


def test_listing_characteristics_are_validated():
    from fastapi import HTTPException

    from app.modules.listings import clean_attributes

    assert clean_attributes("cars", {"Марка": "Toyota", "Год": " 2018 ", "Лишнее": "x", "Коробка": ""}) == \
        {"Марка": "Toyota", "Год": "2018"}
    with pytest.raises(HTTPException):
        clean_attributes("cars", {"Коробка": "Телепорт"})
    # a subcategory inherits its section's characteristics (appliances: brand)
    assert clean_attributes("fridges", {"No Frost": "Да"}) == {"No Frost": "Да"}


def test_category_sync_keeps_admin_names(monkeypatch):
    from app.core import repo as r
    from app.core.db import CategoryRow, SessionLocal

    r.rename_category("phones", "Телефоны", "Телефондар")
    with SessionLocal.begin() as s:
        s.get(CategoryRow, "phones").attributes = []
        r.sync_categories(s)
    c = r.category_by_slug("phones")
    assert c.name == "Телефоны" and "Бренд" in c.attributes
    r.rename_category("phones", "Смартфоны", "Смартфондар")


def test_post_form_sends_characteristics():
    token = login_as("+77010000095")
    client.cookies.set("sauda_session", token)
    try:
        page = client.get("/post").text
        assert 'id="attr-map"' in page and '"cars": [' in page and "<optgroup" in page
        r = client.post("/post", data={"direction": "sale", "title": "Toyota Camry 70", "category": "cars",
                                       "price": "12000000", "city": "Алматы", "condition": "used",
                                       "attr.Марка": "Toyota", "attr.Год": "2019", "attr.Коробка": "Автомат"},
                        follow_redirects=False)
        assert r.status_code == 303
        page = client.get(r.headers["location"]).text
        assert "Toyota" in page and "Автомат" in page and "2019" in page
    finally:
        client.cookies.clear()


def test_section_filter_offers_only_its_own_categories():
    page = client.get("/catalog", params={"category": "laptops"}).text
    assert page.count("<optgroup") == 1 and "Ноутбуки" in page and 'value="cars"' not in page
    assert client.get("/catalog").text.count("<optgroup") >= 15
    assert "data-totop" in page  # back-to-top arrow on every page


def test_home_blocks_drawn_as_scenes():
    # Three directions, fresh listings and perks: scenes instead of icon tiles, fresh ones by freshness only
    html = client.get("/").text
    assert 'class="dirs2"' in html and html.count('class="dir2 ') == 3
    assert 'class="feed"' in html and "fc--lead" not in html  # 18.12.2026: equal cards, no 2x2 lead
    assert html.count('class="perk2__art"') == 4
    assert "VIP" not in html.split('class="feed"')[1].split("</section>")[0]


def test_changed_file_gets_a_new_address(tmp_path, monkeypatch):
    """Nobody raises ?v= by hand: the address follows the content, in pages and in the service worker."""
    import re

    from app.web import assets

    page = client.get("/").text
    url = re.search(r'/static/css/app\.css\?v=\w+', page).group()
    assert url in client.get("/sw.js").text
    assert "immutable" in client.get(url).headers["cache-control"]
    assert client.get("/static/css/app.css?v=1").headers["cache-control"] == "public, max-age=3600"

    (tmp_path / "css").mkdir()
    (tmp_path / "css" / "app.css").write_text("body{}")
    (tmp_path / "sw.js").write_text("/*RELEASE*/")
    monkeypatch.setattr(assets, "STATIC", tmp_path)
    assert url not in client.get("/").text
    assets.release.cache_clear()
    before = client.get("/sw.js").text
    (tmp_path / "css" / "app.css").write_text("body{color:red}")
    assets.release.cache_clear()
    assert client.get("/sw.js").text != before
    monkeypatch.undo()
    assets.release.cache_clear()
