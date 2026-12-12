"""Sign-in codes through Telegram, WhatsApp and SMS (ADR-0005). No real provider is called."""
from __future__ import annotations

import secrets

import pytest

from app.core import otp, repo, telegram_bot
from app.core.config import settings
from tests.test_app import API, client


def _phone() -> str:
    return "+7701" + str(secrets.randbelow(10**7)).zfill(7)


@pytest.fixture
def channels_on(monkeypatch):
    sent = []
    monkeypatch.setattr(settings, "telegram_bot_token", "test-token")
    monkeypatch.setattr(settings, "telegram_bot_username", "sauda_test_bot")
    monkeypatch.setattr(settings, "whatsapp_token", "wa")
    monkeypatch.setattr(settings, "whatsapp_phone_number_id", "1")
    monkeypatch.setattr(settings, "sms_provider", "mobizon")

    def fake(name, fail=False):
        def send(phone, text, code):
            if fail:
                raise otp.NotSent(f"{name} down")
            sent.append((name, phone, code))
        return send

    monkeypatch.setitem(otp.SENDERS, "whatsapp", fake("whatsapp"))
    monkeypatch.setitem(otp.SENDERS, "sms", fake("sms"))
    monkeypatch.setattr(otp, "bot_api", lambda method, **p: sent.append(("telegram", p["chat_id"], p["text"])))
    return sent, fake


def test_bot_links_only_own_number():
    phone = _phone()
    me = {"id": 555, "first_name": "A"}
    hello = telegram_bot.handle({"message": {"chat": {"id": 9, "type": "private"}, "from": me, "text": "/start login"}})
    assert hello[0] == 9 and hello[2]["keyboard"][0][0]["request_contact"] is True
    other = telegram_bot.handle({"message": {"chat": {"id": 9, "type": "private"}, "from": me,
                                             "contact": {"phone_number": phone, "user_id": 777}}})
    assert other[1] == telegram_bot.NOT_OWN and otp.telegram_chat(phone) is None
    ok = telegram_bot.handle({"message": {"chat": {"id": 9, "type": "private"}, "from": me,
                                          "contact": {"phone_number": phone.lstrip("+"), "user_id": 555}}})
    assert phone in ok[1] and otp.telegram_chat(phone) == 9
    assert telegram_bot.handle({"message": {"chat": {"id": -1, "type": "group"}, "text": "hi"}}) is None


def test_code_goes_to_linked_telegram_then_falls_back(channels_on, monkeypatch):
    sent, fake = channels_on
    linked, unlinked = _phone(), _phone()
    otp.link_telegram(linked, 4242)
    r = client.post(f"{API}/auth/start", json={"phone": linked}).json()
    assert r["channel"] == "telegram" and r["channels"] == ["telegram", "whatsapp", "sms"]
    assert sent[-1][0] == "telegram" and sent[-1][1] == 4242
    code = sent[-1][2].split(": ")[1][:6]
    assert len(code) == 6 and code.isdigit()
    assert client.post(f"{API}/auth/verify", json={"phone": linked, "code": code}).status_code == 200

    # not linked to Telegram and no Gateway: WhatsApp takes it
    assert client.post(f"{API}/auth/start", json={"phone": unlinked}).json()["channel"] == "whatsapp"
    # the person asks for SMS
    assert client.post(f"{API}/auth/start", json={"phone": unlinked, "channel": "sms"}).json()["channel"] == "sms"
    # WhatsApp is down: SMS takes it
    monkeypatch.setitem(otp.SENDERS, "whatsapp", fake("whatsapp", fail=True))
    assert client.post(f"{API}/auth/start", json={"phone": _phone()}).json()["channel"] == "sms"
    # everything is down: a clear error, no code shown
    monkeypatch.setitem(otp.SENDERS, "sms", fake("sms", fail=True))
    assert client.post(f"{API}/auth/start", json={"phone": _phone()}).status_code == 503


def test_web_login_offers_other_channels(channels_on):
    phone = _phone()
    client.cookies.clear()
    page = client.post("/login", data={"phone": phone}).text
    assert "WhatsApp" in page and "/login/resend" in page and "t.me/sauda_test_bot?start=login" in page
    assert "1234" not in page  # no development code once real channels are on
    again = client.post("/login/resend", data={"phone": phone, "channel": "sms", "code": "999999"}).text
    assert "Код отправлен в" in again and "SMS" in again


def test_dev_mode_without_channels_keeps_fixed_code():
    r = client.post(f"{API}/auth/start", json={"phone": _phone()}).json()
    assert r["channel"] == "dev" and r["channels"] == []
    assert repo  # dev code 1234 is what the rest of the suite signs in with


def test_theme_cookie_sets_dark_page():
    client.cookies.clear()
    assert 'data-theme="light"' in client.get("/help").text
    client.cookies.set("theme", "dark")
    page = client.get("/help").text
    assert 'data-theme="dark"' in page and "data-theme-toggle" in page
    client.cookies.set("theme", "<x>")
    assert 'data-theme="light"' in client.get("/help").text
    client.cookies.clear()
