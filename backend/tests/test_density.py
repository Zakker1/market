"""Denser home and catalogue, «Предложить цену», seller reply time, «Сохранить поиск», grid/list (18.12.2026)."""
from tests.test_app import API, _post, client, login_as


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_home_listings_come_right_after_categories():
    page = client.get("/").text
    assert 'class="catstrip"' in page and 'class="stats"' not in page
    fresh, dirs = page.index("Свежие объявления"), page.index("Продать, купить или обменять")
    assert page.index('class="catstrip"') < fresh < dirs
    assert "fc--lead" not in page  # all cards the same size


def test_catalog_strip_view_toggle_and_save_button():
    page = client.get("/catalog").text
    assert 'class="catgroups"' not in page and "catstrip__row--one" in page
    assert 'data-view="list"' in page and "is-list" not in page
    assert 'action="/catalog/save"' not in page  # nothing to save without a query or a category
    client.cookies.set("view", "list")
    try:
        page = client.get("/catalog", params={"category": "phones"}).text
        assert "grid--catalog is-list" in page and 'action="/catalog/save"' in page
    finally:
        client.cookies.clear()


def test_offer_price_rules_and_chat_message():
    seller, buyer = login_as("+77010000501"), login_as("+77010000502")
    listing = _post(seller, price=100000)
    url = f"{API}/chats/offer"
    assert client.post(url, json={"listing_id": listing["id"], "price": 90000}, headers=_auth(seller)).status_code == 409
    assert client.post(url, json={"listing_id": listing["id"], "price": 100000}, headers=_auth(buyer)).status_code == 422
    assert client.post(url, json={"listing_id": listing["id"], "price": 20000}, headers=_auth(buyer)).status_code == 422
    r = client.post(url, json={"listing_id": listing["id"], "price": 85000, "text": "Заберу сегодня"}, headers=_auth(buyer))
    assert r.status_code == 201, r.text
    msgs = client.get(f"{API}/chats/{r.json()['id']}", headers=_auth(seller)).json()["messages"]
    assert msgs[-1]["body"].startswith("Предлагаю цену: 85\u00a0000\u00a0₸") and "Заберу сегодня" in msgs[-1]["body"]
    wanted = _post(seller, direction="buy", price=50000)
    assert client.post(url, json={"listing_id": wanted["id"], "price": 40000}, headers=_auth(buyer)).status_code == 409


def test_offer_from_listing_page():
    seller, buyer = login_as("+77010000503"), login_as("+77010000504")
    listing = _post(seller, price=200000)
    client.cookies.set("sauda_session", buyer)
    try:
        assert "Предложить цену" in client.get(f"/listing/{listing['id']}").text
        bad = client.post(f"/listing/{listing['id']}/offer", data={"price": "300 000"}, follow_redirects=False)
        assert bad.status_code == 303 and "err=" in bad.headers["location"]
        ok = client.post(f"/listing/{listing['id']}/offer", data={"price": "180 000"}, follow_redirects=False)
        assert ok.status_code == 303 and ok.headers["location"].startswith("/chats/")
        assert "msg--offer" in client.get(ok.headers["location"].split("#")[0]).text
    finally:
        client.cookies.clear()


def test_seller_reply_time_needs_three_dialogs():
    from app.modules import reputation as rep

    seller = login_as("+77010000505")
    listing = _post(seller)
    me = listing["owner_id"]
    assert rep.reply_time(me) is None
    for i, phone in enumerate(("+77010000506", "+77010000507", "+77010000508")):
        conv = client.post(f"{API}/chats", json={"listing_id": listing["id"], "text": "Добрый день"},
                           headers=_auth(login_as(phone))).json()
        if i < 2:
            client.post(f"{API}/chats/{conv['id']}/messages", json={"text": "Да, продаётся"}, headers=_auth(seller))
    assert rep.reply_time(me) == "Обычно отвечает за 15 минут"
    assert client.get(f"{API}/users/{me}").json()["reply_time"] == "Обычно отвечает за 15 минут"


def test_save_search_from_catalog():
    r = client.post("/catalog/save", data={"q": "iPhone 15"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/login")
    client.cookies.set("sauda_session", login_as("+77010000509"))
    try:
        r = client.post("/catalog/save", data={"q": "iPhone 15", "category": "phones", "price_max": "500000"},
                        follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"].startswith("/tasks/")
        assert "iPhone 15" in client.get(r.headers["location"]).text
    finally:
        client.cookies.clear()


def test_catalog_pages_and_fetch_part(monkeypatch):
    from app.web.pages import catalog

    monkeypatch.setattr(catalog, "PAGE", 3)
    page = client.get("/catalog").text
    assert page.count('class="card reveal"') == 3 and "data-more" in page
    part = client.get("/catalog", params={"page": 2}, headers={"x-requested-with": "fetch"}).text
    assert part.count('class="card reveal"') == 3 and "<html" not in part and "data-more-next" in part
    assert client.get("/catalog", params={"page": 2}).text.count('class="card reveal"') == 3  # its own part, for a search engine


def test_listing_page_quick_questions_tips_and_seen():
    seller, buyer = login_as("+77010000510"), login_as("+77010000511")
    listing = _post(seller)
    page = client.get(f"/listing/{listing['id']}").text
    assert "Ещё актуально?" in page and "Как купить безопасно" in page and "grid--five" in page
    client.cookies.set("sauda_session", buyer)
    try:
        r = client.post(f"/listing/{listing['id']}/chat", data={"text": "Здравствуйте! Ещё актуально?"}, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"].startswith("/chats/")
    finally:
        client.cookies.clear()
    assert client.get(f"{API}/users/{listing['owner_id']}").json()["seen"] == "Был в сети сегодня"
