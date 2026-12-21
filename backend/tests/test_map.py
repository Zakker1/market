"""Map search: listings grouped by district centre; the exact address never reaches the page."""
from app.core import geo
from tests.test_app import client


def test_map_page_and_points():
    page = client.get("/map?city=Алматы")
    assert page.status_code == 200 and 'id="map"' in page.text and "leaflet.js" in page.text
    csp = page.headers["content-security-policy"]
    assert "https://tile.openstreetmap.org" in csp.split("img-src")[1].split(";")[0]
    assert "tile.openstreetmap.org" not in client.get("/catalog").headers["content-security-policy"]

    data = client.get("/map/points", params={"city": "Алматы"}).json()
    assert data["total"] >= 1 and data["places"]
    known = {geo.point(p["city"], p["district"] or None) for p in data["places"]}
    for p in data["places"]:
        assert (p["lat"], p["lng"]) in known  # only city and district centres
        assert p["count"] >= len(p["items"]) and len(p["items"]) <= 6
        assert p["href"].startswith("/catalog?city=")
        assert set(p["items"][0]) == {"id", "title", "price", "thumb"}  # no phone, no address
    assert sum(p["count"] for p in data["places"]) <= data["total"]


def test_map_points_with_filters():
    everything = client.get("/map/points").json()["total"]
    narrow = client.get("/map/points", params={"q": "iphone", "direction": "sale"}).json()
    assert narrow["total"] <= everything
    assert client.get("/map/points", params={"price_min": "abc"}).status_code == 200
