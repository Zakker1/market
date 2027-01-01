"""Catalog addresses in words, makes and models, the Kazakh version under /kk/ (ADR-0026)."""
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core import geo, places, repo
from app.main import app
from app.web import landing
from tests.test_app import _post, login_as
from tests.test_fair import _phone

client = TestClient(app)


@pytest.fixture(autouse=True)
def _fresh():
    client.cookies.clear()
    landing.forget()
    yield
    landing.forget()
    client.cookies.clear()


def _phones(model: str, n: int, city: str = "Кызылорда") -> list[dict]:
    token = login_as(_phone())
    return [_post(token, title=f"{model} {uuid.uuid4().hex[:5]}", price=100000 + i, category="phones", city=city,
                  attributes={"Бренд": "Apple", "Модель": model}) for i in range(n)]


def _word() -> str:
    """Random letters: digits in a row look like a phone number to moderation."""
    return uuid.uuid4().hex.translate(str.maketrans("0123456789", "ghijklmnop"))[:14]


def test_every_city_has_an_address_and_no_page_is_taken_for_a_city():
    assert set(places.CITIES) == set(repo.CITIES) == set(geo.CITIES)
    assert len(places.BY_SLUG) == len(places.CITIES)
    taken = {r.path.strip("/").split("/")[0] for r in app.routes if hasattr(r, "path")}
    assert not taken & set(places.SLUGS)
    assert client.get("/help").status_code == 200 and client.get("/nowhere/phones").status_code == 404
    assert client.get("/almaty/nothing").status_code == 404 and client.get("/almaty/phones/nobrand").status_code == 404


def test_old_addresses_lead_to_the_new_ones_and_filters_stay_on_the_form():
    def to(url):
        r = client.get(url, follow_redirects=False)
        return r.status_code, r.headers.get("location")

    assert to("/catalog?category=phones&city=Алматы&direction=&sort=new") == (301, "/almaty/phones")
    assert to("/catalog?category=phones") == (301, "/kz/phones")
    assert to("/catalog?city=Астана&utm_source=x") == (301, "/astana?utm_source=x")
    assert to("/kz") == (301, "/catalog")
    assert to("/catalog?category=phones&price_max=100000")[0] == 200
    assert to("/almaty/phones?sort=cheap")[1].startswith("/catalog?category=phones&city=")
    assert to("/catalog?category=phones&hl=kk") == (301, "/kk/catalog?category=phones")
    assert to("/kk/catalog?category=phones") == (301, "/kk/kz/phones")
    assert to("/api/v1/health?hl=kk")[0] == 200
    assert to("/kk") == (301, "/kk/") and to("/kk/api/v1/health")[0] == 404 and to("/kk//evil.example")[0] == 404


def test_model_page_holds_only_that_model_and_opens_to_search_from_three():
    model = f"iPhone {uuid.uuid4().int % 9000 + 100}"
    url = f"/kyzylorda/phones/apple/{places.slug(model)}"
    made = _phones(model, 2)
    page = client.get(url).text
    assert f"<title>Apple {model} в Кызылорде: купить новые и б/у, цены" in page and 'content="noindex' in page
    pro = _phones(f"{model} Pro", 1)[0]
    made += _phones(model.lower(), 1)
    landing.forget()
    page = client.get(url).text
    assert 'content="noindex' not in page and f'rel="canonical" href="http://127.0.0.1:8010{url}"' in page
    assert f"/listing/{pro['id']}" not in page and "3 объявления" in page
    brand = client.get("/kyzylorda/phones/apple").text
    assert "<h1>Смартфоны Apple в Кызылорде</h1>" in brand and f'href="{url}"' in brand
    sm = client.get("/sitemap-pages.xml").text
    assert f"8010{url}</loc>" in sm and f"8010/kk{url}</loc>" in sm and "iphone-pro</loc>" not in sm
    gone = client.get("/kyzylorda/phones/apple/no-such-model", follow_redirects=False)
    assert gone.status_code == 302 and gone.headers["location"] == "/kyzylorda/phones/apple"


def test_next_page_has_its_own_address_and_its_own_part():
    model = f"Redmi {uuid.uuid4().int % 9000 + 100}"
    token = login_as(_phone())
    for i in range(26):  # different enough not to be grouped as the same listing
        _post(token, title=_word() + " " + _word(), price=100000 + 40000 * i, category="phones",
              city="Жезказган", attributes={"Бренд": "Xiaomi", "Модель": model})
    url = f"/zhezkazgan/phones/xiaomi/{places.slug(model)}"
    first, second = client.get(f"{url}?nogroup=1").text, client.get(f"{url}?nogroup=1&page=2").text
    assert first.count('class="card ') == 24 and second.count('class="card ') == 2
    second = client.get(f"{url}?page=2").text
    assert f'rel="canonical" href="http://127.0.0.1:8010{url}?page=2"' in second and 'content="noindex' not in second
    assert client.get(f"{url}?page=9", follow_redirects=False).status_code == 302


def test_kazakh_pages_live_under_kk_and_lead_to_each_other():
    x = _phones("iPhone 11", 1)[0]
    page = client.get("/kk/kz/phones").text
    assert 'lang="kk"' in page and "Қазақстанда" in page
    assert 'rel="canonical" href="http://127.0.0.1:8010/kk/kz/phones"' in page
    assert 'hreflang="ru" href="http://127.0.0.1:8010/kz/phones"' in page
    assert f'href="/kk/listing/{x["id"]}"' in page and 'href="/kk/"' in page and 'href="/kk/login"' not in page
    client.cookies.clear()
    assert 'lang="ru"' in client.get("/kz/phones").text
    assert "Disallow: /kk/chats" in client.get("/robots.txt").text


def test_titles_say_what_is_offered():
    t = lambda u: client.get(u).text.split("<title>")[1].split("</title>")[0]
    assert t("/almaty/realty").startswith("Недвижимость в Алматы: купить и снять")
    assert t("/kz/services").startswith("Услуги в Казахстане: цены мастеров")
    assert t("/almaty/cars").startswith("Легковые автомобили в Алматы: купить новые и с пробегом")
    x = _phones("iPhone 12", 1)[0]
    page = client.get(f"/listing/{x['id']}").text
    assert ": купить за 100 000 ₸ в Кызылорде · Sauda</title>" in page.replace("\u00a0", " ").replace("\u202f", " ")
    assert 'href="/kyzylorda/phones"' in page
