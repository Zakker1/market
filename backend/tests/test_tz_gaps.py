"""Requirements closed after the ТЗ v0.1 review (Roadmap H): sessions, email and phone change, publication
limit and drafts, chat edit/mute/close, legal documents and consents, help."""
from __future__ import annotations

import secrets
from datetime import timedelta

from app.core import channels, legal, repo
from app.core.config import settings
from app.core.db import ConsentRow, MessageRow, SessionLocal, SessionRow, utcnow
from tests.test_app import API, _post, client, login_as


def _phone() -> str:
    """A fresh number: the test database is shared by the whole suite."""
    return "+7701" + str(secrets.randbelow(10**7)).zfill(7)


def _h(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_sessions_devices_and_idle_expiry():
    phone = _phone()
    first = login_as(phone)
    client.post(f"{API}/auth/start", json={"phone": phone})
    r = client.post(f"{API}/auth/verify", json={"phone": phone, "code": "1234"},
                    headers={"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0) Safari/604.1"})
    second = r.json()["token"]
    sessions = client.get(f"{API}/account/sessions", headers=_h(first)).json()
    assert len(sessions) == 2 and sum(s["current"] for s in sessions) == 1
    assert {"Safari, iPhone"} <= {s["device"] for s in sessions}
    assert all(len(s["id"]) == 16 for s in sessions)  # a public handle, never the token

    other = next(s for s in sessions if not s["current"])
    assert client.delete(f"{API}/account/sessions/{other['id']}", headers=_h(first)).status_code == 204
    assert client.get(f"{API}/profile/me", headers=_h(second)).status_code == 401

    # a session unused for 90 days ends by itself
    with SessionLocal.begin() as s:
        for row in s.query(SessionRow).filter(SessionRow.account_id == repo.account_by_phone(phone).id):
            row.last_seen = utcnow() - timedelta(days=91)
    assert client.get(f"{API}/profile/me", headers=_h(first)).status_code == 401


def test_change_email_then_phone_with_codes():
    phone, new_phone = _phone(), _phone()
    token = login_as(phone)
    sent = channels.email.sent
    before = len(sent)
    assert client.post(f"{API}/account/phone/start", headers=_h(token), json={"phone": new_phone}).status_code == 409

    r = client.post(f"{API}/account/email/start", headers=_h(token), json={"email": f"me{phone[-7:]}@example.com"})
    assert r.status_code == 200 and r.json()["old_code_needed"] is False and len(sent) == before + 1
    assert client.post(f"{API}/account/email/confirm", headers=_h(token), json={"code_new": "0000"}).status_code == 400
    me = client.post(f"{API}/account/email/confirm", headers=_h(token), json={"code_new": "1234"}).json()
    assert me["email"] == f"me{phone[-7:]}@example.com" and me["email_verified"] is True

    # a confirmed address changes only with codes from both addresses
    r = client.post(f"{API}/account/email/start", headers=_h(token), json={"email": f"new{phone[-7:]}@example.com"})
    assert r.json()["old_code_needed"] is True
    bad = client.post(f"{API}/account/email/confirm", headers=_h(token), json={"code_new": "1234", "code_old": "9"})
    assert bad.status_code == 400
    ok = client.post(f"{API}/account/email/confirm", headers=_h(token), json={"code_new": "1234", "code_old": "1234"})
    assert ok.json()["email"] == f"new{phone[-7:]}@example.com"

    taken = client.post(f"{API}/account/phone/start", headers=_h(token), json={"phone": "+77010000002"})
    assert taken.status_code in (200, 409)
    assert client.post(f"{API}/account/phone/start", headers=_h(token), json={"phone": new_phone}).status_code == 200
    r = client.post(f"{API}/account/phone/confirm", headers=_h(token), json={"email_code": "1234", "sms_code": "1234"})
    assert r.status_code == 200 and r.json()["phone"] == new_phone
    assert repo.account_by_phone(phone) is None


def test_publication_limit_and_drafts(monkeypatch):
    monkeypatch.setattr(settings, "daily_publications", 2)
    token = login_as(_phone())
    _post(token)
    _post(token)
    over = client.post(f"{API}/listings", headers=_h(token), json={
        "title": "Третий товар", "category": "other", "price": 1, "city": "Алматы"})
    assert over.status_code == 429
    draft = _post(token, title="Черновик стула", draft=True)  # drafts do not count
    assert draft["status"] == "draft"
    assert draft["id"] not in {x["id"] for x in client.get(f"{API}/search").json()}
    r = client.patch(f"{API}/listings/{draft['id']}/status", headers=_h(token), json={"status": "active"})
    assert r.status_code == 429  # publishing the draft counts


def test_chat_edit_delete_mute_close():
    seller = login_as(_phone())
    buyer = login_as(_phone())
    listing = _post(seller)
    conv = client.post(f"{API}/chats", headers=_h(buyer), json={"listing_id": listing["id"], "text": "Здравствуйте"}).json()
    cid = conv["id"]
    msg = client.get(f"{API}/chats/{cid}", headers=_h(buyer)).json()["messages"][0]
    assert msg["editable"] is True and msg["read_at"] is None
    r = client.patch(f"{API}/chats/{cid}/messages/{msg['id']}", headers=_h(buyer), json={"text": "Добрый день"})
    assert r.json()["body"] == "Добрый день" and r.json()["edited"] is True
    assert client.patch(f"{API}/chats/{cid}/messages/{msg['id']}", headers=_h(seller),
                        json={"text": "чужое"}).status_code == 409
    with SessionLocal.begin() as s:  # after 15 minutes the message is final
        s.get(MessageRow, msg["id"]).created_at = utcnow() - timedelta(minutes=16)
    assert client.delete(f"{API}/chats/{cid}/messages/{msg['id']}", headers=_h(buyer)).status_code == 409

    second = client.post(f"{API}/chats/{cid}/messages", headers=_h(buyer), json={"text": "Ещё вопрос"}).json()
    gone = client.delete(f"{API}/chats/{cid}/messages/{second['id']}", headers=_h(buyer)).json()
    assert gone["deleted"] is True and gone["body"] == ""

    muted = client.post(f"{API}/chats/{cid}/mute", headers=_h(seller), json={"hours": 8}).json()
    assert muted["muted_until"]
    assert client.post(f"{API}/chats/{cid}/mute", headers=_h(seller), json={"hours": 5}).status_code == 422
    unread = client.get(f"{API}/notifications/unread", headers=_h(seller)).json()
    client.post(f"{API}/chats/{cid}/messages", headers=_h(buyer), json={"text": "Вы тут?"})
    assert client.get(f"{API}/notifications/unread", headers=_h(seller)).json() == unread  # muted: no new notice

    closed = client.post(f"{API}/chats/{cid}/close", headers=_h(seller)).json()
    assert closed["closed"] is True
    assert client.post(f"{API}/chats/{cid}/messages", headers=_h(buyer), json={"text": "Ау"}).status_code == 403
    assert client.post(f"{API}/chats/{cid}/reopen", headers=_h(buyer)).status_code == 403  # only the closer
    assert client.post(f"{API}/chats/{cid}/reopen", headers=_h(seller)).json()["closed"] is False


def test_legal_pages_consents_and_reconsent(monkeypatch):
    for doc in legal.DOCS:
        assert client.get(f"/legal/{doc}").status_code == 200
    assert client.get("/legal/unknown").status_code == 404
    assert "Справка" in client.get("/help").text

    phone = _phone()
    client.post(f"{API}/auth/start", json={"phone": phone})
    token = client.post(f"{API}/auth/verify", json={"phone": phone, "code": "1234", "accept_terms": True}).json()["token"]
    c = client.get(f"{API}/profile/me/consents", headers=_h(token)).json()
    assert c["missing"] == [] and len(c["history"]) == len(legal.DOCS)

    # a new version of the rules: publishing waits for the new consent
    monkeypatch.setitem(legal.DOCS, "rules", (legal.DOCS["rules"][0], "2099-01-01"))
    r = client.post(f"{API}/listings", headers=_h(token), json={
        "title": "Новый товар", "category": "other", "price": 1, "city": "Алматы"})
    assert r.status_code == 409
    client.post(f"{API}/profile/me/consents", headers=_h(token))
    assert _post(token)["status"] == "active"
    with SessionLocal() as s:
        assert s.query(ConsentRow).filter(ConsentRow.version == "2099-01-01").count() == 1


def test_web_security_and_export_zip():
    import io
    import zipfile

    phone = _phone()
    client.cookies.clear()
    client.post("/login", data={"phone": phone})
    client.post("/login", data={"phone": phone, "code": "1234", "accept": "on"})
    page = client.get("/security")
    assert page.status_code == 200 and "Устройства и сеансы" in page.text
    z = zipfile.ZipFile(io.BytesIO(client.get("/profile/export").content))
    assert {"data.json", "Мои данные.html"} <= set(z.namelist())
    assert client.post("/profile/deactivate", follow_redirects=False).status_code == 303
    assert repo.account_by_phone(phone).deactivated is True
    client.post("/login", data={"phone": phone})
    r = client.post("/login", data={"phone": phone, "code": "1234"}, follow_redirects=False)
    assert r.headers["location"] == "/profile?restored=1"
    client.cookies.clear()
