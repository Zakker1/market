"""Launch prep (ADR-0014): production start-up check, error reports with masked personal data, store review login."""
import pytest

from app.core import errors, prodcheck
from app.core.config import settings
from tests.test_app import API, client


@pytest.fixture
def prod(monkeypatch):
    good = {"environment": "production", "database_url": "postgresql+psycopg://u:p@db/sauda", "seed_demo_data": False,
            "public_url": "https://sauda.kz", "payment_webhook_secret": "9f2c7a1be4d85036a7c19e02bd4f6a88", "review_phone": "",
            "review_code": "", "metrics_token": "4be1c07d9a2f6e35", "sentry_dsn": "https://k@errors.sauda.kz/1"}
    for key, value in good.items():
        monkeypatch.setattr(settings, key, value)
    return monkeypatch


def test_development_needs_nothing():
    assert prodcheck.problems() == ([], [])


def test_good_production_settings_pass(prod):
    prodcheck.check()


@pytest.mark.parametrize("key,value", [("database_url", "sqlite:///x.db"), ("seed_demo_data", True),
                                       ("public_url", "http://127.0.0.1:8010"),
                                       ("payment_webhook_secret", "dev-webhook-secret"),
                                       ("payment_webhook_secret", "change-me"), ("metrics_token", "change-me"),
                                       ("review_phone", "+77000000000")])
def test_dangerous_production_settings_stop_the_start(prod, key, value):
    prod.setattr(settings, key, value)
    with pytest.raises(prodcheck.Misconfigured):
        prodcheck.check()


def test_before_send_strips_personal_data():
    event = {"user": {"id": 1}, "request": {"cookies": "s=1", "headers": {"Authorization": "Bearer x"},
                                             "data": "{}", "query_string": "phone=77011234567"},
             "message": "нет аккаунта +7 701 123 45 67", "extra": {"token": "abc", "note": "ИИН 900101300123"}}
    out = errors.before_send(event)
    assert "user" not in out and "cookies" not in out["request"] and "headers" not in out["request"]
    assert out["request"]["query_string"] == ""
    assert "701" not in out["message"] and out["extra"]["token"] == "***" and "900101" not in out["extra"]["note"]


def test_client_error_report_is_accepted_and_validated():
    r = client.post(f"{API}/client-errors", json={"source": "android", "message": "Null check operator",
                                                  "stack": "#0 main", "page": "/listing/5?x=1"})
    assert r.status_code == 202
    assert client.post(f"{API}/client-errors", json={"source": "evil", "message": "x"}).status_code == 422
    assert client.post(f"{API}/client-errors", json={"source": "web", "message": "x" * 2000}).status_code == 422


def test_store_review_number_gets_the_fixed_code_without_sending(monkeypatch):
    monkeypatch.setattr(settings, "review_phone", "+77000000001")
    monkeypatch.setattr(settings, "review_code", "538164")
    r = client.post(f"{API}/auth/start", json={"phone": "+7 700 000 00 01"})
    assert r.status_code == 200
    r = client.post(f"{API}/auth/verify", json={"phone": "+77000000001", "code": "538164", "accept_terms": True})
    assert r.status_code == 200 and r.json()["token"]
    # another number still gets a random code
    client.post(f"{API}/auth/start", json={"phone": "+77000000002"})
    r = client.post(f"{API}/auth/verify", json={"phone": "+77000000002", "code": "538164", "accept_terms": True})
    assert r.status_code != 200


def test_account_deletion_page_is_public():
    r = client.get("/account-deletion")
    assert r.status_code == 200 and "30" in r.text
    assert client.get("/account-deletion", cookies={"sauda_lang": "kk"}).status_code == 200
