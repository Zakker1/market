"""Honest ranking: a re-post or a copy does not get a fresh date; every result says why it is there."""
from __future__ import annotations

import secrets
import uuid
from datetime import timedelta

from app.core.db import ListingRow, SessionLocal, utcnow
from app.modules import ranking
from app.modules.search import search_listings
from tests.test_app import API, _post, client, login_as


def _phone() -> str:
    return "+7701" + str(secrets.randbelow(10**7)).zfill(7)


def _age(listing_id: str, days: int) -> None:
    with SessionLocal.begin() as s:
        row = s.get(ListingRow, listing_id)
        row.created_at = row.created_at - timedelta(days=days)


def test_repost_keeps_first_publication_date():
    token = login_as(_phone())
    title = f"Велосипед Stels {uuid.uuid4().hex[:5]}"
    first = _post(token, title=title, category="bikes")
    _age(first["id"], 10)
    with SessionLocal.begin() as s:  # the seller archived it and posts the same item again
        s.get(ListingRow, first["id"]).status = "archived"
    again = _post(token, title=title.upper() + " ", category="bikes", description="снова продаю")
    honest = _post(login_as(_phone()), title=f"Самокат {uuid.uuid4().hex[:5]}", category="bikes")
    _age(honest["id"], 2)

    fresh = ranking.fresh_dates(search_listings(category="bikes"))
    assert fresh[again["id"]] < fresh[honest["id"]]  # the re-post is not «newer» than an honest 2-day-old listing
    order = [x.id for x in search_listings(category="bikes")]
    assert order.index(honest["id"]) < order.index(again["id"])

    page = client.get("/catalog?category=bikes").text
    assert "Почему здесь" in page and "Как устроена выдача" in page and "повторная публикация не поднимает" in page


def test_similar_listings_are_grouped_and_can_be_ungrouped():
    tag = uuid.uuid4().hex[:4]
    a = _post(login_as(_phone()), title=f"Чайник Bosch {tag} стеклянный", category="other", price=12000)
    b = _post(login_as(_phone()), title=f"Чайник Bosch {tag} стеклянный новый", category="other", price=12500)
    client.cookies.clear()
    page = client.get(f"/catalog?q={tag}").text
    assert "похожих" in page and page.count('class="card ') == 1
    one = client.get(f"/catalog?q={tag}&group={b['id'] if b['id'] in page else a['id']}").text
    assert "сходство" in one and "Ошибка группировки" in one
    assert client.get(f"/catalog?q={tag}&nogroup=1").text.count('class="card ') == 2
    r = client.post("/catalog/ungroup", data={"ids": f"{a['id']},{b['id']}", "back": f"/catalog?q={tag}"}, follow_redirects=False)
    assert r.status_code == 303
    client.cookies.set("ungroup", r.cookies.get("ungroup"))
    assert client.get(f"/catalog?q={tag}").text.count('class="card ') == 2
    client.cookies.clear()


def test_price_strip_of_similar_listings():
    tag = uuid.uuid4().hex[:4]
    ids = [_post(login_as(_phone()), title=f"Пылесос Dyson V{tag}", category="other", price=p)["id"] for p in (90000, 100000, 110000, 150000)]
    page = client.get(f"/listing/{ids[-1]}").text
    assert "Цены на похожие товары" in page and "Дешевле этого" in page and "100%" in page


def test_sign_in_asks_for_proof_of_work_after_many_requests(monkeypatch):
    from app.core import pow
    from app.core.config import settings

    monkeypatch.setattr(settings, "pow_after", 1)
    pow.reset()
    phone = _phone()
    assert client.post(f"{API}/auth/start", json={"phone": phone}).status_code == 200
    r = client.post(f"{API}/auth/start", json={"phone": phone})
    assert r.status_code == 428
    c = r.json()["detail"]["challenge"]
    token = f"{c['salt']}.{c['bits']}.{c['exp']}.{c['sig']}.{pow.solve(c)}"
    assert client.post(f"{API}/auth/start", json={"phone": phone, "pow": token[:-1] + "x"}).status_code == 428
    assert client.post(f"{API}/auth/start", json={"phone": phone, "pow": token}).status_code == 200
    assert client.post(f"{API}/auth/start", json={"phone": phone, "pow": token}).status_code == 428  # used once
    page = client.post("/login", data={"phone": phone}).text
    assert "data-pow=" in page
    pow.reset()


def test_chat_warns_about_links_and_other_messengers():
    from app.core.models import ChatMessage
    from app.modules import chat

    def w(text):
        m = ChatMessage(id=1, conversation_id=1, sender_id="x", body=text, created_at=utcnow(), mine=False)
        return chat.flag(m).warning_text or ""

    assert "предоплат" in w("Нужна предоплата 50%")
    assert "ссылка" in w("Оплатите доставку тут: kaspi-dostavka.site/pay")
    assert "мессенджере" in w("напишите мне в ватсап, тут неудобно")
    assert "мессенджере" in w("мой номер +7 701 123 45 67")
    assert w("Добрый день, ещё продаёте?") == ""


def _png(seed: int) -> bytes:
    import io

    from PIL import Image, ImageDraw

    img = Image.new("RGB", (240, 180), (seed * 40 % 255, 120, 200))
    d = ImageDraw.Draw(img)
    for i in range(6):
        d.rectangle([20 + i * 30 + seed, 20 + (i * 17 + seed * 5) % 100, 40 + i * 30, 160], fill=((i * 50 + seed * 20) % 255, 30, 90))
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


def test_copied_photo_goes_to_moderator_and_photo_search_finds_it():
    from app.core import repo

    owner, thief = login_as(_phone()), login_as(_phone())
    a = _post(owner, title=f"Кресло мягкое {uuid.uuid4().hex[:4]}", price=100000)
    b = _post(thief, title=f"Кресло как новое {uuid.uuid4().hex[:4]}", price=100000)
    pic = _png(3)
    for lid, tok in ((a["id"], owner), (b["id"], thief)):
        r = client.post(f"{API}/listings/{lid}/photos", files={"file": ("p.png", pic, "image/png")},
                        headers={"Authorization": f"Bearer {tok}"})
        assert r.status_code == 201, r.text
    cases = [c for c in repo.cases(listing_id=b["id"], kind="auto", status="open") if "чужом" in c.reasons[0]]
    assert cases and a["id"] in cases[0].text
    assert not [c for c in repo.cases(listing_id=a["id"], kind="auto", status="open") if "чужом" in c.reasons[0]]

    found = client.post(f"{API}/search/photo", files={"file": ("q.png", pic, "image/png")}).json()
    assert {a["id"], b["id"]} <= {x["id"] for x in found}
    page = client.post("/photo-search", files={"photo": ("q.png", pic, "image/png")}).text
    assert "сходство" in page


def test_near_me_sorts_by_district_and_search_quality_is_counted():
    from app.core import analytics
    from app.core.db import utcnow as now

    tag = uuid.uuid4().hex[:5]
    tok = login_as(_phone())
    far = _post(tok, title=f"Гитара {tag} акустика", city="Алматы", district="Наурызбайский", price=55000)
    close = _post(tok, title=f"Гитара {tag} классика", city="Алматы", district="Турксибский", price=56000)
    r = client.post(f"{API}/listings", json={"direction": "sale", "title": "Тест района", "category": "other",
                                            "price": 1000, "city": "Астана", "district": "Медеуский"},
                    headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 422
    ids = [x["id"] for x in client.get(f"{API}/search", params={"q": tag, "sort": "near", "near": "43.33,76.96"}).json()]
    assert ids.index(close["id"]) < ids.index(far["id"])
    client.cookies.set("near", "43.33,76.96")
    page = client.get(f"/catalog?q={tag}&sort=near&nogroup=1").text
    assert "км от вас" in page and "по району" in page
    client.cookies.clear()

    since = now()
    client.get(f"/catalog?q=nothing{tag}zz")
    client.get(f"/catalog?q={tag}")
    q = analytics.search_quality(since - timedelta(seconds=5))
    assert q["searches"] >= 2 and q["zero_share"] > 0 and any(tag in s for s, _ in q["top_empty"])


def test_notifications_go_to_telegram_and_browser_and_weekly_digest(monkeypatch):
    from app.core import notify, otp, webpush
    from app.core.config import settings
    from app.modules import tasks

    phone = _phone()
    tok = login_as(phone)
    seller = login_as(_phone())
    item = _post(seller, title=f"Самокат {uuid.uuid4().hex[:4]}", price=80000)
    from app.core import repo

    me = repo.account_by_phone(phone).id
    sent_tg, sent_web = [], []
    monkeypatch.setattr(settings, "telegram_bot_token", "test")
    monkeypatch.setattr(otp, "bot_api", lambda method, **kw: sent_tg.append(kw))
    otp.link_telegram(phone, 555)
    monkeypatch.setattr(webpush, "send", lambda acc, title, body, link: sent_web.append((acc, title)) or 1)
    notify.notify(me, "price", "Цена снизилась", "Велосипед: 90 000 ₸", "/listing/x")
    assert sent_tg and sent_tg[0]["chat_id"] == 555 and "Цена снизилась" in sent_tg[0]["text"]
    assert sent_web == [(me, "Цена снизилась")]

    h = {"Authorization": f"Bearer {tok}"}
    assert client.put(f"{API}/favorites/{item['id']}", headers=h, json={}).status_code in (200, 201)
    assert client.patch(f"{API}/listings/{item['id']}/price", json={"price": 60000},
                        headers={"Authorization": f"Bearer {seller}"}).status_code == 200
    assert tasks.weekly_digest(force=True) >= 1
    assert tasks.weekly_digest(force=True) == 0  # once a week
    assert any("Подешевело" in n.title for n in notify.list_for(me))

    r = client.post("/push/subscribe", json={"endpoint": "http://evil", "keys": {"p256dh": "a", "auth": "b"}},
                    cookies={"sauda_session": tok})
    assert r.status_code in (401, 422)


def test_shop_page_follow_and_subscription_do_not_touch_ranking(monkeypatch):
    from app.core import notify, repo
    from app.core.config import settings
    from app.modules import payments, shops

    sp, bp = _phone(), _phone()
    shop_tok, buyer_tok = login_as(sp), login_as(bp)
    hs, hb = {"Authorization": f"Bearer {shop_tok}"}, {"Authorization": f"Bearer {buyer_tok}"}
    shop_id, buyer_id = repo.account_by_phone(sp).id, repo.account_by_phone(bp).id
    assert client.put(f"{API}/shops/me", headers=hs, json={"name": "Техно"}).status_code == 409  # private seller
    assert client.patch(f"{API}/profile/me", headers=hs, json={"seller_type": "business"}).status_code == 200
    r = client.put(f"{API}/shops/me", headers=hs, json={"name": "ТехноМир", "about": "Ноутбуки с гарантией", "hours": "10–19"})
    assert r.status_code == 200 and r.json()["name"] == "ТехноМир"
    assert client.put(f"{API}/shops/{shop_id}/follow", headers=hb).json() == {"following": True}
    item = _post(shop_tok, title=f"Ноутбук Lenovo {uuid.uuid4().hex[:4]}", price=250000)
    assert any("ТехноМир" in n.title for n in notify.list_for(buyer_id))
    page = client.get(f"/user/{shop_id}").text
    assert "ТехноМир" in page and "Ноутбуки с гарантией" in page and "Подписчиков" in page

    assert client.get(f"{API}/shops/me/stats.csv", headers=hs).status_code == 402
    monkeypatch.setattr(settings, "price_shop_month", 5000)
    pay = client.post(f"{API}/payments", headers=hs, json={"plan": "shop_month", "idempotency_key": uuid.uuid4().hex})
    assert pay.status_code == 201
    payments.confirm(pay.json()["id"], True, source="test")
    assert shops.subscribed(shop_id) and shops.daily_limit(shop_id) == settings.shop_daily_publications
    csv_text = client.get(f"{API}/shops/me/stats.csv", headers=hs).text
    assert item["id"] in csv_text

    import inspect

    from app.modules import ranking, search
    assert "shop" not in inspect.getsource(search) and "shop" not in inspect.getsource(ranking)


def test_multi_listing_positions_have_their_own_status():
    tok = login_as(_phone())
    h = {"Authorization": f"Bearer {tok}"}
    x = _post(tok, title=f"Распродажа телефонов {uuid.uuid4().hex[:4]}", price=100000,
              items=[{"title": "iPhone 12", "price": 180000}, {"title": "iPhone 13"}, {"title": "Galaxy S21"}])
    assert [i["status"] for i in x["items"]] == ["available"] * 3
    ids = [i["id"] for i in x["items"]]
    r = client.patch(f"{API}/listings/{x['id']}/items/{ids[0]}", headers=h, json={"status": "sold"})
    assert r.status_code == 200 and r.json()["items"][0]["status"] == "sold"
    r = client.post(f"{API}/listings/{x['id']}/items/status", headers=h, json={"ids": ids[1:], "status": "reserved"})
    assert [i["status"] for i in r.json()["items"]] == ["sold", "reserved", "reserved"]
    assert r.json()["status"] == "active"  # the listing is closed separately
    other = login_as(_phone())
    assert client.patch(f"{API}/listings/{x['id']}/items/{ids[0]}", headers={"Authorization": f"Bearer {other}"},
                        json={"status": "available"}).status_code == 403
    page = client.get(f"/listing/{x['id']}").text
    assert "0 из 3" in page and "Зарезервировано" in page

    from app.web.pages.post import parse_positions
    assert parse_positions("Кресло — 25 000 ₸\n- Стол\n") == [{"title": "Кресло", "price": 25000}, {"title": "Стол", "price": None}]


def test_identity_check_and_call_signals_without_numbers(monkeypatch):
    from app.core import repo
    from app.modules import identity

    sp, bp = _phone(), _phone()
    seller, buyer = login_as(sp), login_as(bp)
    hs, hb = {"Authorization": f"Bearer {seller}"}, {"Authorization": f"Bearer {buyer}"}
    from app.core.config import settings

    monkeypatch.setattr(settings, "egov_provider", "off")  # no contracted eGov provider
    assert client.post(f"{API}/identity", headers=hs, json={"method": "egov"}).status_code == 503
    monkeypatch.undo()
    c = client.post(f"{API}/identity", headers=hs, json={"method": "test"}).json()
    assert c["status"] == "pending" and c["url"]
    identity.decide(c["id"], True, "ok", "provider:test")
    sid = repo.account_by_phone(sp).id
    assert identity.verified_at(sid) and client.get(f"{API}/users/{sid}").json()["identity_verified"] is True

    item = _post(seller, title=f"Стол {uuid.uuid4().hex[:4]}", price=20000)
    conv = client.post(f"{API}/chats", headers=hb, json={"listing_id": item["id"], "text": "Здравствуйте"}).json()
    url = f"/chats/{conv['id']}/call"
    r = client.post(url, json={"kind": "offer", "data": {"type": "offer", "sdp": "v=0"}}, cookies={"sauda_session": buyer})
    assert r.status_code == 200
    got = client.get(url, cookies={"sauda_session": seller}).json()
    assert got["signals"][0]["kind"] == "offer" and "iceServers" in got["ice"]
    assert client.get(url, cookies={"sauda_session": buyer}).json()["signals"] == []  # not your own
    stranger = login_as(_phone())
    assert client.get(url, cookies={"sauda_session": stranger}).status_code in (403, 404)
    assert sp not in str(got) and bp not in str(got)
    client.cookies.clear()


def test_listing_translation_is_cached_and_marked(monkeypatch):
    from app.core import translate
    from app.core.config import settings

    calls = []
    monkeypatch.setattr(settings, "translate_url", "http://translate.test")
    monkeypatch.setattr(translate, "_call", lambda text, s, t: calls.append((s, t)) or f"[{t}] {text}")
    x = _post(login_as(_phone()), title=f"Детская коляска {uuid.uuid4().hex[:4]}", description="Почти новая", price=30000)
    r = client.get(f"{API}/listings/{x['id']}/translation", params={"lang": "kk"})
    assert r.status_code == 200 and r.json()["title"].startswith("[kk]") and r.json()["automatic"]
    client.get(f"{API}/listings/{x['id']}/translation", params={"lang": "kk"})
    assert len(calls) == 2  # title and description once; the second request came from the cache
    assert translate.language_of("Балалар арбасы, жаңадай, қолданылған") == "kk"
    client.cookies.set("lang", "kk")
    assert "data-translate=" in client.get(f"/listing/{x['id']}").text
    client.cookies.clear()
    monkeypatch.setattr(settings, "translate_url", "")
    assert client.get(f"{API}/listings/{x['id']}/translation", params={"lang": "kk"}).status_code == 503


def test_seo_languages_sitemap_and_markup():
    x = _post(login_as(_phone()), title=f"Велосипед {uuid.uuid4().hex[:4]}", price=60000)
    page = client.get(f"/listing/{x['id']}?hl=kk").text
    assert 'hreflang="kk"' in page and 'hreflang="x-default"' in page and "BreadcrumbList" in page
    assert 'lang="kk"' in page or "Қазақ" in page
    client.cookies.clear()  # a /kk/ page keeps the visitor in Kazakh
    assert "/sitemap-listings-1.xml</loc>" in client.get("/sitemap.xml").text
    sm = client.get("/sitemap-listings-1.xml").text
    assert f"8010/listing/{x['id']}</loc>" in sm and f"8010/kk/listing/{x['id']}</loc>" in sm


def test_erase_removes_identity_check_and_kazakh_pages_have_no_russian_labels():
    from app.core import privacy, repo
    from app.modules import identity

    phone = _phone()
    token = login_as(phone)
    c = client.post(f"{API}/identity", headers={"Authorization": f"Bearer {token}"}, json={"method": "test"}).json()
    identity.decide(c["id"], True, "ok", "provider:test")
    acc = repo.account_by_phone(phone).id
    assert identity.verified_at(acc)
    _post(token, title=f"Самокат {uuid.uuid4().hex[:4]}", price=0)
    privacy.erase(acc)
    assert identity.verified_at(acc) is None
    assert "identity_checks" in privacy.export(acc) and privacy.export(acc)["identity_checks"] == []

    page = client.get("/catalog?hl=kk").text
    assert "Тегін" in page and "Бесплатно" not in page  # a free item, in Kazakh
    assert "назад<" not in page and "Продажа" not in page
    assert 'id="js-i18n"' in page and "js-i18n" not in client.get("/catalog?hl=ru").text
    assert client.get("/favicon.ico").headers["content-type"] == "image/png"
    client.cookies.clear()
