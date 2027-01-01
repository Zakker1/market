"""Found while pressing every button (ADR-0024): editing on the site, saved filters, messages in Kazakh."""
from __future__ import annotations

import uuid

import pytest

from app.core import i18n
from app.core.models import SearchTaskParams
from app.modules.bot import find_matches
from tests.test_app import API, _auth, _png, _post, _staff, _status, client, login_as


@pytest.fixture
def signed_in():
    def enter(token: str) -> str:
        client.cookies.set("sauda_session", token)
        return token
    yield enter
    client.cookies.clear()


def _edit(lid: str, files=None, **fields):
    form = {"title": "Стул дубовый", "description": "", "category": "other", "price": "10000", "quantity": "1",
            "condition": "used", "city": "Алматы"} | fields
    return client.post(f"/listing/{lid}/edit", data=form, files=files, follow_redirects=False)


def test_listing_is_edited_on_the_site(signed_in):
    token = signed_in(login_as("+77010000501"))
    lid = _post(token)["id"]
    url = f"{API}/listings/{lid}"
    for _ in range(2):
        r = client.post(f"{url}/photos", files={"file": ("a.png", _png(), "image/png")}, headers=_auth(token))
    first = r.json()["photos"][0]["id"]
    page = client.get(f"/listing/{lid}/edit")
    assert page.status_code == 200 and f'value="{first}"' in page.text and 'name="title"' in page.text
    r = _edit(lid, title="Стол раскладной", price="9 000", positions="Стол — 5000\nЛампа — 4000", drop_photo=str(first),
              files=[("photos", ("b.png", _png(color=(1, 2, 3)), "image/png"))])
    assert r.status_code == 303 and "edited=1" in r.headers["location"]
    x = client.get(url).json()
    assert x["title"] == "Стол раскладной" and float(x["price"]) == 9000
    assert len(x["photos"]) == 2 and first not in [p["id"] for p in x["photos"]]
    assert len(x["price_history"]) == 2 and [i["title"] for i in x["items"]] == ["Стол", "Лампа"]
    ids = [i["id"] for i in x["items"]]
    _edit(lid, title="Стол раскладной", price="9000", positions="Стол — 5500\nЛампа — 4000")
    assert [i["id"] for i in client.get(url).json()["items"]] == ids  # a renamed price is the same position


def test_edit_page_refuses_bad_input_strangers_and_archive(signed_in):
    owner = login_as("+77010000502")
    lid = _post(owner)["id"]
    assert client.get(f"/listing/{lid}/edit", follow_redirects=False).status_code == 303  # to sign-in
    signed_in(login_as("+77010000503"))
    assert client.get(f"/listing/{lid}/edit").status_code in (403, 404)
    assert _edit(lid).status_code in (403, 404)
    signed_in(owner)
    r = _edit(lid, title="я", description="набранный текст")
    assert r.status_code == 200 and "Проверьте поля" in r.text and "набранный текст" in r.text
    assert client.get(f"{API}/listings/{lid}").json()["title"] != "я"
    assert _status(owner, lid, "archived").status_code == 200
    assert "err=" in client.get(f"/listing/{lid}/edit", follow_redirects=False).headers["location"]


def test_rejected_listing_is_fixed_on_the_site(signed_in):
    token = signed_in(login_as("+77010000504"))
    bad = _post(token, description="фальшивые купюры")
    assert bad["status"] == "rejected" and f"/listing/{bad['id']}/edit" in client.get(f"/listing/{bad['id']}").text
    _edit(bad["id"], title="Открытки", description="Сувенирные открытки")
    assert client.get(f"{API}/listings/{bad['id']}").json()["status"] == "active"


def test_saved_search_keeps_every_filter(signed_in):
    signed_in(login_as("+77010000505"))
    r = client.post("/catalog/save", data={"q": "", "category": "phones", "condition": "new", "district": "",
                                           "delivery": "1", "price_min": "1 000", "attr": ["Бренд:Apple"]},
                    follow_redirects=False)
    assert r.headers["location"].startswith("/tasks/")
    page = client.get(r.headers["location"]).text
    assert "Бренд" in page and "Apple" in page


def test_robot_respects_condition_and_city():
    token = login_as("+77010000506")
    word = "самокатище" + uuid.uuid4().hex[:5]
    used = _post(token, title=f"{word} складной", condition="used", city="Астана")
    p = SearchTaskParams(text=word, keywords=[word], condition="new")
    found = [m for m in find_matches(p) if used["id"] in [x.id for x in m.listings]]
    assert found and all(m.type.value != "full" and "не новое" in m.reason for m in found)
    new = _post(token, title=f"{word} обычный", condition="new", city="Алматы")
    ids = {x.id for m in find_matches(p) for x in m.listings}
    assert new["id"] in ids and used["id"] not in ids


def test_catalog_links_keep_exact_and_nogroup():
    page = client.get("/catalog", params={"q": "стул", "exact": "1", "nogroup": "1", "category": "furniture"}).text
    assert page.count("exact=1") > 3 and page.count("nogroup=1") > 3


def test_admin_finds_account_by_id():
    who = client.get(f"{API}/profile/me", headers=_auth(login_as("+77010000507"))).json()
    admin = _staff("+77010000508", "admin")
    found = client.get(f"{API}/admin/users", params={"q": who["id"]}, headers=admin).json()
    assert who["id"] in str(found)


def test_no_heart_on_own_listing(signed_in):
    token = login_as("+77010000509")
    word = "этажерище" + uuid.uuid4().hex[:5]
    lid = _post(token, title=f"{word} резная")["id"]
    heart = f'data-fav="{lid}"'
    signed_in(login_as("+77010000510"))
    assert heart in client.get("/catalog", params={"q": word}).text
    signed_in(token)
    assert heart not in client.get("/catalog", params={"q": word}).text


def test_errors_speak_kazakh():
    headers = {"Accept-Language": "kk"}
    r = client.get(f"{API}/profile/me", headers=headers)
    assert r.status_code == 401 and r.json()["detail"] == "Алдымен кіріңіз"
    assert client.get(f"{API}/profile/me").json()["detail"] == "Требуется вход"
    i18n.set_lang("kk")
    try:
        assert i18n.message("Слишком много попыток. Повторите через 7 мин.") == "Әрекет тым көп. 7 мин. кейін қайталаңыз."
        assert i18n.message("Нет такой строки 7") == "Нет такой строки 7"
    finally:
        i18n.set_lang("ru")


def test_kazakh_page_has_kazakh_filters_and_comparison():
    token = login_as("+77010000511")
    a, b = (_post(token, category="phones", title=f"Телефон {n}")["id"] for n in "AB")
    client.cookies.set("lang", "kk")
    try:
        page = client.get("/catalog", params={"category": "cars"}).text
        assert "Бір тәулікте" in page and ">За сутки<" not in page and "Сол жақта" in page
        labels = {r["label"] for r in client.get(f"{API}/compare", params={"ids": f"{a},{b}"}).json()["rows"]}
        assert "Сатушы деңгейі" in labels and "Город" not in labels
        assert "көрсетілмеген" in client.get("/compare", params={"ids": f"{a},{b}"}).text
    finally:
        client.cookies.clear()
