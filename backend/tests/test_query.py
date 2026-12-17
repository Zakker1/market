"""Search reads a query the way a person writes it (core/query.py, ADR-0010)."""
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.core.query import understand
from app.main import app
from app.modules.search import search_listings

client = TestClient(app)


@pytest.mark.parametrize("q, terms, city, lo, hi, cond", [
    ("продам срочно хороший айфон 13 недорого Алматы", ["айфон", "13"], "Алматы", None, None, None),
    ("арзан ноутбук lenovo алматыда 200 мыңға дейін", ["ноутбук", "lenovo"], "Алматы", None, 200000, None),
    ("куплю PS5 б/у до 250к", ["ps5"], None, None, 250000, "used"),
    ("сатамын жақсы күйде samsung galaxy s23 астанада", ["samsung", "galaxy", "s23"], "Астана", None, None, None),
    ("диван от 50 до 120 тыс", ["диван"], None, 50000, 120000, None),
    ("100 мыңнан бастап 300 мыңға дейін телефон", ["телефон"], None, 100000, 300000, None),
    ("от 100000 тг ноутбук", ["ноутбук"], None, 100000, None, None),
    ("телевизор samsung 55 дюймов новый", ["телевизор", "samsung", "55"], None, None, None, "new"),
    ("велосипед 50000 тенгеге дейін шымкент", ["велосипед"], "Шымкент", None, 50000, None),
    ("iPhone 15 Pro 256 гб оригинал", ["iphone", "15", "pro", "256"], None, None, None, None),
])
def test_understand(q, terms, city, lo, hi, cond):
    u = understand(q)
    assert (u.terms, u.city, u.condition) == (terms, city, cond)
    assert u.price_min == (Decimal(lo) if lo else None) and u.price_max == (Decimal(hi) if hi else None)


def test_cheap_is_not_a_price():
    u = understand("недорого айфон")
    assert u.price_max is None and "недорого" in u.dropped


def test_describing_words_only_order_results():
    u = understand("iphone 15 оригинал")
    assert "оригинал" in u.soft and "оригинал" not in u.terms


def test_filler_does_not_empty_the_results():
    plain = search_listings("iphone 15")
    assert plain
    wordy = search_listings("продам срочно хороший айфон 15 недорого Алматы")
    assert wordy and all(x.city == "Алматы" for x in wordy)
    assert {x.id for x in wordy} <= {x.id for x in plain}


def test_relaxed_match_keeps_the_item():
    # «zzqq» is in no listing; the item word still has to be there
    found = search_listings("айфон zzqq 15")
    assert found and all("iphone" in (x.title + x.description).lower() for x in found)
    assert search_listings("zzqq wwxx") == []


def test_field_wins_over_text_and_exact_mode():
    in_text = search_listings("айфон Алматы", city="Астана")
    assert all(x.city == "Астана" for x in in_text)
    assert search_listings("продам срочно айфон", exact=True) == []  # every word, as typed


def test_number_is_a_whole_number():
    from app.core.search_index import _has

    assert _has("iphone 13 pro", "13") and not _has("цена 130 000", "13")


def test_understand_api_and_catalog_chips():
    r = client.get("/api/v1/search/understand", params={"q": "продам айфон 13 Алматы до 300 тыс"})
    assert r.status_code == 200
    body = r.json()
    assert body["terms"] == ["айфон", "13"] and body["city"] == "Алматы" and "продам" in body["dropped"]
    page = client.get("/catalog", params={"q": "продам срочно айфон 15 Алматы"}).text
    assert "Поняли так" in page and "Искать дословно" in page
    assert client.get("/api/v1/search", params={"q": "продам айфон 15", "sort": "relevant"}).json()


@pytest.mark.parametrize("q", ["toyota camry до 2015", "iphone 13 за 2020 год", "грузовик до 3 т", "кабель hdmi до 5 м",
                               "кровать 160 по 200", "камри пробег 150 тыс км"])
def test_years_sizes_mileage_are_not_prices(q):
    u = understand(q)
    assert u.price_max is None and u.price_min is None


@pytest.mark.parametrize("q, terms, hi", [
    ("iphone 13 350 000 тг", ["iphone", "13"], 350000),
    ("ps5 250000тг", ["ps5"], 250000),
    ("ps5 2 200 000 тг", ["ps5"], 2200000),
    ("айфон 13 за 250 000", ["айфон", "13"], 250000),
])
def test_model_number_and_price_apart(q, terms, hi):
    u = understand(q)
    assert u.terms == terms and u.price_max == Decimal(hi)


def test_names_are_not_city_or_condition():
    assert understand("семейная палатка").city is None
    assert understand("телефон в Семее").city == "Семей"
    assert understand("new balance 42").condition is None
    assert understand("елка на новый год").condition is None


def test_chips_show_applied_filters_and_partial_note():
    page = client.get("/catalog", params={"q": "айфон Алматы", "city": "Астана"}).text
    assert "chip chip--soft\">Алматы" not in page
    page = client.get("/catalog", params={"q": "айфон zzqq 15"}).text
    assert "Точных совпадений нет" in page
