"""VIN of a car: format, maker, model year and disagreements with the listing (offline)."""
from datetime import date

from app.core import vin
from tests.test_app import _post, client, login_as
from tests.test_tz_gaps import _phone


def test_decode_reads_maker_and_year():
    d = vin.decode("jtnb11hk0 k3000001", {"Марка": "Toyota", "Год": "2019"})
    assert d["vin"] == "JTNB11HK0K3000001" and d["maker"] == "Toyota" and d["year"] == 2019
    assert d["warnings"] == []
    assert vin.maker("JTHBA30G455000001") == "Lexus"  # Lexus before the Toyota prefix
    assert vin.model_year("KMHD841CBMU000001", date(2026, 12, 20)) == 2021  # M
    assert vin.model_year("WVWZZZ1KZ9W000001") is None  # Europe: position 10 is not reliable


def test_decode_warns_about_mismatch_and_check_digit():
    d = vin.decode("JTNB11HK0K3000001", {"Марка": "Kia", "Год": "2012"})
    kinds = {w["kind"] for w in d["warnings"]}
    assert kinds == {"make", "year"}
    assert vin.check_digit_ok("1M8GDM9AXKP042788")
    assert {"kind": "check"} in vin.decode("1M8GDM9A1KP042788")["warnings"]
    assert vin.decode("JTNB11HK0K300000") is None  # 16 characters
    assert vin.decode("JTNB11HK0K30000O1") is None  # letter O is not allowed


def test_listing_shows_vin_check_and_form_refuses_bad_vin():
    token = login_as(_phone())
    attrs = {"Марка": "Hyundai", "Год": "2019", "VIN": "jtnb11hk0k3000001"}
    x = _post(token, category="cars", title="Hyundai Tucson 2019, 2.0 бензин", price=11500000, attributes=attrs,
              description="Один хозяин, обслуживание у дилера, без ДТП.")
    assert x["status"] == "active", x["status"]
    assert x["attributes"]["VIN"] == "JTNB11HK0K3000001"
    page = client.get(f"/listing/{x['id']}?hl=ru").text
    assert "Проверка по VIN" in page and "Toyota" in page and "Hyundai" in page and "eGov Mobile" in page
    bad = client.post("/api/v1/listings", headers={"Authorization": f"Bearer {token}"},
                      json={"direction": "sale", "title": "Авто", "description": "", "category": "cars",
                            "price": 1000000, "city": "Алматы", "attributes": {"VIN": "123"}})
    assert bad.status_code == 422 and "VIN" in bad.text
    from app.modules.search import filter_spec

    vin_attr = next(a for a in filter_spec("cars")["attributes"] if a["name"] == "VIN")
    assert vin_attr["filter"] is False  # entered in the form (site and app), not a catalog filter
    assert 'name="t.VIN"' not in client.get("/catalog?category=cars").text
