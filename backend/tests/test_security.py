"""Security checks: headers, cookies, access control on every write endpoint, escaping, odd input.

Kept apart from the feature tests so the list of guarantees is easy to read.
"""
import uuid
from pathlib import Path

from app.core.config import settings
from app.main import app
from tests.test_app import API, _auth, _post, client, login_as

# Write endpoints that work without a session on purpose.
PUBLIC_WRITES = {
    f"{API}/auth/start", f"{API}/auth/verify", f"{API}/bot/parse", f"{API}/bot/matches",
    f"{API}/payments/webhook/{{provider}}", f"{API}/feedback", f"{API}/client-errors",
}


def test_security_headers_on_pages_and_api():
    for path in ("/", f"{API}/health"):
        h = client.get(path).headers
        assert h["x-content-type-options"] == "nosniff"
        assert h["x-frame-options"] == "DENY"
        assert "frame-ancestors 'none'" in h["content-security-policy"]
        assert "script-src 'self';" in h["content-security-policy"]  # no inline or third-party scripts
        assert "object-src 'none'" in h["content-security-policy"]


def test_session_cookie_flags():
    client.post("/login", data={"phone": "+77010000098", "next": "/profile"})
    r = client.post("/login", data={"phone": "+77010000098", "code": "1234", "next": "/profile"},
                    follow_redirects=False)
    cookie = r.headers.get("set-cookie", "")
    assert "sauda_session=" in cookie and "HttpOnly" in cookie and "SameSite=lax" in cookie
    client.cookies.clear()


def test_every_write_endpoint_needs_a_session():
    """A request without a token must never succeed on a write endpoint (2xx would be a hole)."""
    import re

    checked = 0
    for path, ops in app.openapi()["paths"].items():
        if path in PUBLIC_WRITES:
            continue
        for method in ops.keys() & {"post", "put", "patch", "delete"}:
            url = re.sub(r"\{[^}]+\}", "1", path)
            r = client.request(method.upper(), url, json={})
            assert r.status_code >= 400, (method, path, r.status_code)
            checked += 1
    assert checked > 30


def test_private_reads_need_a_session():
    for path in ("/profile/me", "/chats", "/notifications", "/favorites", "/payments", "/tasks"):
        assert client.get(f"{API}{path}").status_code == 401, path


def test_bad_tokens_are_rejected():
    for token in ("", "x", "Bearer", "' OR 1=1 --", uuid.uuid4().hex):
        assert client.get(f"{API}/profile/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_user_text_is_escaped():
    seller = login_as("+77010000099")
    x = _post(seller, title="<script>alert(1)</script> телефон", description="<img src=x onerror=alert(1)>")
    page = client.get(f"/listing/{x['id']}").text
    assert "<script>alert(1)</script>" not in page and "&lt;script&gt;" in page
    assert "<img src=x onerror" not in page


def test_odd_search_input_does_not_break():
    for q in ("' OR 1=1 --", "%", "_", "\\", "a" * 2000, "😀", "<>", "\x00"):
        assert client.get(f"{API}/search", params={"q": q}).status_code == 200
        assert client.get("/catalog", params={"q": q}).status_code == 200


def test_other_people_cannot_touch_my_listing():
    owner, stranger = login_as("+77010000100"), login_as("+77010000101")
    x = _post(owner)
    h = _auth(stranger)
    assert client.patch(f"{API}/listings/{x['id']}", json={"title": "Чужое"}, headers=h).status_code in (403, 404)
    assert client.patch(f"{API}/listings/{x['id']}/status", json={"status": "archived"}, headers=h).status_code in (403, 404)
    assert client.get(f"{API}/listings/{x['id']}/stats", headers=h).status_code == 404


def test_staff_pages_hidden_from_users(monkeypatch):
    monkeypatch.setattr("app.core.repo.has_admin", lambda: True)  # without any admin a dev copy explains how to make one
    client.cookies.set("sauda_session", login_as("+77010000102"))
    try:
        for path in ("/admin", "/moderation"):
            assert client.get(path).status_code == 404
    finally:
        client.cookies.clear()


def test_webhook_rejects_bad_signature():
    r = client.post(f"{API}/payments/webhook/test", content=b'{"payment_id": "x", "paid": true}',
                    headers={"x-signature": "00"})
    assert r.status_code in (400, 401, 403)


def test_api_docs_not_exposed_in_production(monkeypatch):
    # The flag is read at startup; here we only check the default stays development-only.
    assert settings.environment == "development" or app.docs_url is None


def test_no_third_party_origins_in_csp_or_pages():
    csp = client.get("/").headers["content-security-policy"]
    assert "https://" not in csp.replace("https://schema.org", "")
    assert "fonts.googleapis.com" not in client.get("/").text
    assert client.get("/static/fonts/fonts.css").status_code == 200


def test_cross_site_form_post_with_session_is_rejected():
    from tests.test_app import login_as

    client.cookies.set("sauda_session", login_as("+77010000096"))
    try:
        r = client.post("/logout", headers={"Origin": "https://evil.example"}, follow_redirects=False)
        assert r.status_code == 403
        r = client.post("/logout", headers={"Origin": "http://testserver"}, follow_redirects=False)
        assert r.status_code == 303
    finally:
        client.cookies.clear()


def test_export_and_erase_my_account():
    from app.core import repo
    from tests.test_app import login_as

    phone = "+77010000097"
    token = login_as(phone)
    auth = {"Authorization": f"Bearer {token}"}
    created = client.post("/api/v1/listings", headers=auth, json={
        "title": "Велосипед горный", "category": "bikes", "price": 50000, "city": "Алматы",
        "attributes": {"Тип": "Горный"}})
    assert created.status_code == 201, created.text
    data = client.get("/api/v1/profile/me/export", headers=auth).json()
    assert data["account"]["phone"] == phone and "Велосипед горный" in {x["title"] for x in data["listings"]}
    assert client.delete("/api/v1/profile/me", headers=auth, params={"code": "0000"}).status_code == 400
    assert client.post("/api/v1/profile/me/delete-code", headers=auth).status_code == 200
    r = client.delete("/api/v1/profile/me", headers=auth, params={"code": "1234"})
    assert r.status_code == 202 and r.json()["delete_after"]
    assert client.get("/api/v1/profile/me", headers=auth).status_code == 401  # all sessions ended
    lid = created.json()["id"]
    assert lid not in {x["id"] for x in client.get("/api/v1/search").json()}  # hidden while waiting

    # signing in within 30 days cancels the deletion
    client.post("/api/v1/auth/start", json={"phone": phone})
    again = client.post("/api/v1/auth/verify", json={"phone": phone, "code": "1234"})
    assert again.json()["restored"] is True and not again.json()["account"]["delete_after"]
    assert lid in {x["id"] for x in client.get("/api/v1/search").json()}

    # after 30 days the account is erased by the background loop
    auth = {"Authorization": f"Bearer {again.json()['token']}"}
    client.post("/api/v1/profile/me/delete-code", headers=auth)
    client.delete("/api/v1/profile/me", headers=auth, params={"code": "1234"})
    acc = repo.account_by_phone(phone)
    from app.core import privacy
    from app.core.db import AccountRow, SessionLocal, utcnow

    with SessionLocal.begin() as s:
        s.get(AccountRow, acc.id).delete_after = utcnow()
    assert privacy.erase_due() == 1
    listing = repo.listing_by_id(lid)
    assert listing.status.value == "archived" and listing.seller_name == "Удалённый пользователь"
    assert repo.account_by_phone(phone) is None  # the phone is free for a new sign-up


def test_redirect_target_with_control_characters_stays_on_site():
    from app.web.ui import safe_path

    for bad in ("//evil.kz", "/\\evil.kz", "/\t/evil.kz", "/\n/evil.kz", "/\r//evil.kz", "https://evil.kz"):
        assert safe_path(bad) == "/profile", bad
    assert safe_path("/listing/1?x=2") == "/listing/1?x=2"


def test_rate_limiter_forgets_stale_keys():
    from app.core.ratelimit import RateLimiter

    lim = RateLimiter(limit=5, window_seconds=-1, name="test-stale")  # every hit is already outside the window
    for i in range(2000):
        lim.hit(f"k{i}")
    assert len(lim.hits) < 1000  # random one-off keys do not pile up in memory


def test_idempotency_key_reused_for_another_plan_fails_loudly(monkeypatch):
    monkeypatch.setattr(settings, "price_month", 900)
    me = _auth(login_as("+77010000097"))
    key = "k-reuse-" + uuid.uuid4().hex[:8]
    first = client.post(f"{API}/payments", json={"plan": "day", "idempotency_key": key}, headers=me)
    assert first.status_code == 201
    again = client.post(f"{API}/payments", json={"plan": "day", "idempotency_key": key}, headers=me)
    assert again.json()["id"] == first.json()["id"]
    other = client.post(f"{API}/payments", json={"plan": "month", "idempotency_key": key}, headers=me)
    assert other.status_code == 422


def test_pages_fetched_ahead_never_include_pages_that_change_state():
    """Speculation Rules: only pages whose GET just reads are fetched before the click; never chats, notifications,
    profile, logout or the language switch."""
    from app.core import places

    assert client.get("/").headers["speculation-rules"] == '"/speculation-rules.json"'
    assert "speculation-rules" not in client.get(f"{API}/health").headers
    r = client.get("/speculation-rules.json")
    assert r.headers["content-type"].startswith("application/speculationrules+json")
    rules = r.json()["prefetch"]
    allowed = {"/", "/catalog", "/bot", "/help", "/login", "/post", "/listing/*", "/catalog\\?*=*"}
    allowed |= {f"/{p}{rest}" for p in places.SLUGS for rest in ("", "/*")}  # catalog pages in words
    for rule in rules:
        assert set(rule["where"]["and"][0]["href_matches"]) <= allowed
    assert rules[1]["eagerness"] == "conservative"  # a listing view is counted, so only once the press has begun


# ---------- December 2026 audit ----------

def test_code_guessing_is_limited_per_phone():
    """A new code can be requested again and again; wrong guesses still stop after 15 per hour for one number."""
    from app.core.ratelimit import code_fail_limiter

    code_fail_limiter.reset()
    phone = "+77075550101"
    statuses = []
    for i in range(17):
        if i % 4 == 0:
            assert client.post("/api/v1/auth/start", json={"phone": phone}).status_code == 200
        statuses.append(client.post("/api/v1/auth/verify", json={"phone": phone, "code": "000000"}).status_code)
    assert statuses[:15] == [400] * 15 and statuses[15:] == [429, 429]
    # the right code does not help while the number is locked
    client.post("/api/v1/auth/start", json={"phone": phone})
    assert client.post("/api/v1/auth/verify", json={"phone": phone, "code": settings.dev_sms_code}).status_code == 429
    code_fail_limiter.reset()


def test_ipv6_clients_are_limited_by_prefix():
    from types import SimpleNamespace

    from app.core.ratelimit import client_ip

    def ip(host):
        return client_ip(SimpleNamespace(client=SimpleNamespace(host=host)))

    assert ip("2001:db8:1:2:aaaa::1") == ip("2001:db8:1:2:bbbb::2")
    assert ip("2001:db8:1:3::1") != ip("2001:db8:1:2::1")
    assert ip("::ffff:10.1.2.3") == "10.1.2.3" and ip("10.1.2.3") == "10.1.2.3"


def test_feedback_limit_ignores_forwarded_header():
    from app.modules.feedback import DAILY_LIMIT

    codes = [client.post("/api/v1/feedback", json={"text": "проверка лимита"},
                         headers={"X-Forwarded-For": f"203.0.113.{i}"}).status_code for i in range(DAILY_LIMIT + 1)]
    assert codes[-1] == 429


def test_web_push_accepts_only_push_services():
    from app.core import webpush

    assert webpush.allowed_endpoint("https://fcm.googleapis.com/fcm/send/abc")
    assert webpush.allowed_endpoint("https://updates.push.services.mozilla.com/wpush/v2/abc")
    assert webpush.allowed_endpoint("https://web.push.apple.com/abc")
    for bad in ("https://169.254.169.254/latest/meta-data", "https://db:5432/", "http://fcm.googleapis.com/x",
                "https://fcm.googleapis.com.evil.kz/x", "https://user@fcm.googleapis.com/x",
                "https://fcm.googleapis.com:8443/x", "https://evilpush.apple.com/x"):
        assert not webpush.allowed_endpoint(bad), bad
    token = login_as("+77075550102")
    r = client.post("/push/subscribe", cookies={"sauda_session": token},
                    json={"endpoint": "https://internal.example/x", "keys": {"p256dh": "k", "auth": "a"}})
    assert r.status_code == 422


def test_production_refuses_placeholder_secrets(monkeypatch):
    from app.core import prodcheck

    monkeypatch.setattr(settings, "environment", "production")
    monkeypatch.setattr(settings, "database_url", "postgresql+psycopg://sauda:Zx81kd02mmQp@db:5432/sauda")
    monkeypatch.setattr(settings, "seed_demo_data", False)
    monkeypatch.setattr(settings, "public_url", "https://sauda.kz")
    monkeypatch.setattr(settings, "payment_webhook_secret", "change-me")
    assert any("PAYMENT_WEBHOOK_SECRET" in x for x in prodcheck.problems()[0])
    monkeypatch.setattr(settings, "payment_webhook_secret", "9f2c7a1be4d85036a7c19e02bd4f6a8813c5e7f09a2b4d6c")
    assert prodcheck.problems()[0] == []
    monkeypatch.setattr(settings, "database_url", "postgresql+psycopg://sauda:change-me@db:5432/sauda")
    assert any("POSTGRES_PASSWORD" in x for x in prodcheck.problems()[0])


def test_api_docs_are_closed_outside_development():
    import importlib

    import app.main as main_mod

    assert main_mod.app.docs_url == "/docs"  # tests run in development
    src = importlib.util.find_spec("app.main").origin
    text = Path(src).read_text(encoding="utf-8")
    assert 'docs_url="/docs" if _DEV else None' in text and 'openapi_url="/openapi.json" if _DEV else None' in text


def test_listing_price_has_a_ceiling():
    token = login_as("+77075550103")
    r = client.post("/api/v1/listings", headers=_auth(token),
                    json={"title": "Очень дорогой товар", "category": "other", "price": "1e30", "city": "Алматы"})
    assert r.status_code == 422


def test_payment_after_cancel_is_refunded_and_old_checkout_dies():
    from app.core.db import PaymentRow, SessionLocal
    from app.modules import payments

    seller, buyer = login_as("+77075550104"), login_as("+77075550105")
    lid = _post(seller, price=30000)["id"]
    order = client.post(f"{API}/orders", json={"listing_id": lid}, headers=_auth(buyer)).json()
    pid = order["payment_id"]
    # the buyer cancels with the checkout page still open: that checkout can no longer be paid
    assert client.post(f"{API}/orders/{order['id']}/cancel", headers=_auth(buyer)).json()["status"] == "cancelled"
    out = client.post(f"{API}/payments/{pid}/test-answer", json={"answer": "pay"}, headers=_auth(buyer)).json()
    assert out["status"] == "failed"
    assert client.get(f"{API}/listings/{lid}").json()["status"] == "active"

    # a provider that confirms a payment for an order that is not waiting: the money goes back
    order = client.post(f"{API}/orders", json={"listing_id": lid}, headers=_auth(buyer)).json()
    pid = order["payment_id"]
    with SessionLocal.begin() as s:
        from app.core.db import OrderRow

        s.get(OrderRow, order["id"]).status = "cancelled"
    payments.confirm(pid, True, "late", source="test")
    with SessionLocal() as s:
        assert s.get(PaymentRow, pid).status == "refunded"
    assert client.get(f"{API}/orders/{order['id']}", headers=_auth(buyer)).json()["status"] == "cancelled"

    # the price changed while an order waited: pressing «Купить» again gives a checkout for the new sum only
    order = client.post(f"{API}/orders", json={"listing_id": lid}, headers=_auth(buyer)).json()
    old = order["payment_id"]
    assert client.patch(f"{API}/listings/{lid}/price", json={"price": 45000}, headers=_auth(seller)).status_code == 200
    again = client.post(f"{API}/orders", json={"listing_id": lid}, headers=_auth(buyer)).json()
    assert again["id"] == order["id"] and again["amount"] == 45000 and again["payment_id"] != old
    with SessionLocal() as s:
        assert s.get(PaymentRow, old).status == "failed" and s.get(PaymentRow, again["payment_id"]).amount == 45000


def test_security_forms_return_to_the_security_page():
    """The result of an action is shown where the person pressed the button, not in the admin panel."""
    from fastapi.testclient import TestClient

    with TestClient(app) as c:
        phone = "+77015550199"
        c.post("/login", data={"phone": phone})
        c.post("/login", data={"phone": phone, "code": "1234", "accept": "on"})
        bad_email = c.post("/security/email", data={"email": "не почта"}, follow_redirects=False)
        ended = c.post("/security/sessions/end-others", follow_redirects=False)
    assert bad_email.headers["location"].startswith("/security?err=")
    assert bad_email.headers["location"].endswith("#email")
    assert ended.headers["location"].startswith("/security?ok=")
