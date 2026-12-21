"""ADR-0017: /admin for the owner's numbers and a second factor (TOTP) for staff."""
from __future__ import annotations

import re
import time

import pyotp
import pytest

from app.core import repo, staff2fa
from app.core.config import settings
from tests.test_app import API, client, login_as
from tests.test_tz_gaps import _h, _phone


@pytest.fixture
def two_fa(monkeypatch):
    monkeypatch.setattr(settings, "staff_2fa", "on")
    staff2fa.attempts.reset()
    yield
    staff2fa.attempts.reset()
    client.cookies.clear()


def _code(secret: str, shift: int = 0) -> str:
    totp = pyotp.TOTP(secret)
    return totp.at(time.time() + shift * totp.interval)


def test_admin_url_with_slash_and_guest():
    assert client.get("/admin/", follow_redirects=False).headers["location"] == "/admin"
    r = client.get("/admin", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login?next=/admin"


def test_owner_phone_becomes_admin_on_sign_in(monkeypatch):
    phone = _phone()
    monkeypatch.setattr(settings, "admin_phones", f" 8{phone[2:]} , ")
    client.cookies.set("sauda_session", login_as(phone))
    try:
        assert repo.account_by_phone(phone).role == "admin"
        assert client.get("/admin").status_code == 200  # development: no second factor by default
    finally:
        client.cookies.clear()


def test_plain_user_gets_404_and_first_install_hint(monkeypatch):
    client.cookies.set("sauda_session", login_as(_phone()))
    try:
        assert client.get("/admin").status_code == 404 if repo.has_admin() else True
        monkeypatch.setattr(repo, "has_admin", lambda: False)
        page = client.get("/admin")
        assert page.status_code == 200 and "SAUDA_ADMIN_PHONES" in page.text
        monkeypatch.setattr(settings, "environment", "production")
        assert client.get("/admin").status_code == 404  # never a hint outside development
    finally:
        client.cookies.clear()


def test_staff_needs_code_from_app(two_fa):
    phone = _phone()
    token = login_as(phone)
    repo.set_role(phone, "admin")
    # until the second factor the session has no staff powers, on the site and in the API
    assert client.get(f"{API}/admin/users", headers=_h(token)).status_code == 403
    client.cookies.set("sauda_session", token)
    r = client.get("/admin", follow_redirects=False)
    assert r.headers["location"] == "/admin/2fa?next=/admin"
    assert client.get("/moderation", follow_redirects=False).headers["location"] == "/admin/2fa?next=/moderation"
    page = client.get("/admin/2fa")
    assert page.status_code == 200 and "<svg" in page.text
    secret = re.search(r'class="otp-secret">([A-Z2-7]+)<', page.text).group(1)
    assert repo.totp_state(repo.account_by_phone(phone).id)["secret"] != secret  # stored encrypted

    assert "Неверный код" in client.post("/admin/2fa", data={"code": "000000"}).text
    done = client.post("/admin/2fa", data={"code": _code(secret)})
    backup = re.findall(r"<li><code>([0-9a-f]{8})</code></li>", done.text)
    assert len(backup) == 10
    assert client.get("/admin").status_code == 200
    assert client.get(f"{API}/admin/users", headers=_h(token)).status_code == 200

    # a new session asks again; the same code does not work twice, a backup code works once
    token2 = login_as(phone)
    client.cookies.set("sauda_session", token2)
    assert "Неверный код" in client.post("/admin/2fa", data={"code": _code(secret)}).text
    assert client.post("/admin/2fa", data={"code": backup[0]}, follow_redirects=False).status_code == 303
    assert client.get("/admin").status_code == 200
    client.cookies.set("sauda_session", login_as(phone))
    assert "Неверный код" in client.post("/admin/2fa", data={"code": backup[0]}).text

    # the app confirms its own session with the API
    token3 = login_as(phone)
    staff2fa.attempts.reset()
    assert client.post(f"{API}/auth/staff-2fa", json={"code": "000000"}, headers=_h(token3)).status_code == 400
    ok = client.post(f"{API}/auth/staff-2fa", json={"code": _code(secret, 1)}, headers=_h(token3))
    assert ok.status_code == 200 and ok.json()["role"] == "admin"
    assert client.get(f"{API}/admin/users", headers=_h(token3)).status_code == 200

    # lost phone: reset from the command line, every session must pass again
    repo.reset_totp(phone)
    assert client.get(f"{API}/admin/users", headers=_h(token3)).status_code == 403


def test_wrong_codes_are_limited(two_fa):
    phone = _phone()
    client.cookies.set("sauda_session", login_as(phone))
    repo.set_role(phone, "moderator")
    client.get("/admin/2fa")
    for _ in range(5):
        client.post("/admin/2fa", data={"code": "123456"})
    assert "Слишком много попыток" in client.post("/admin/2fa", data={"code": "123456"}).text


def test_ordinary_user_is_not_asked(two_fa):
    token = login_as(_phone())
    assert client.get(f"{API}/account/sessions", headers=_h(token)).status_code == 200
    r = client.post(f"{API}/auth/staff-2fa", json={"code": "123456"}, headers=_h(token))
    assert r.json() == {"ok": True, "role": "user"}


def test_production_refuses_staff_without_second_factor(monkeypatch):
    from app.core import prodcheck

    monkeypatch.setattr(settings, "environment", "production")
    monkeypatch.setattr(settings, "staff_2fa", "off")
    fatal, _ = prodcheck.problems()
    assert any("SAUDA_STAFF_2FA" in f for f in fatal)
    monkeypatch.setattr(settings, "staff_2fa", "auto")
    assert repo.staff_2fa_required()
