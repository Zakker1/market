"""USER-001 guest favorites that join the account after sign-in."""
from __future__ import annotations

from tests.test_app import API, _post, client, login_as
from tests.test_tz_gaps import _h, _phone


def test_guest_favorites_merge_without_duplicates():
    seller = login_as(_phone())
    a, b, own = _post(seller), _post(seller), None
    fan_phone = _phone()
    fan = login_as(fan_phone)
    own = _post(fan)
    client.put(f"{API}/favorites/{a['id']}", json={}, headers=_h(fan))  # already saved on another device

    ids = [a["id"], b["id"], b["id"], own["id"], "missing-id", ""]
    r = client.post(f"{API}/favorites/merge", json={"listing_ids": ids}, headers=_h(fan))
    assert r.status_code == 200 and r.json()["added"] == 1
    assert set(r.json()["ids"]) == {a["id"], b["id"]}
    assert len(client.get(f"{API}/favorites", headers=_h(fan)).json()) == 2
    assert client.post(f"{API}/favorites/merge", json={"listing_ids": ["x"] * 201}, headers=_h(fan)).status_code == 422
    assert client.post(f"{API}/favorites/merge", json={"listing_ids": []}).status_code == 401


def test_web_guest_favorites_page_and_merge():
    seller = login_as(_phone())
    listing = _post(seller)
    page = client.get("/favorites")
    assert page.status_code == 200 and "data-guest-favs" in page.text  # guests see the page, filled by app.js
    cards = client.get(f"/favorites/cards?ids={listing['id']},nope").text
    assert listing["title"] in cards and cards.count("data-fav-item") == 1
    assert client.post("/favorites/merge", data={"ids": listing["id"]}).status_code == 401

    client.cookies.set("sauda_session", login_as(_phone()))
    try:
        r = client.post("/favorites/merge", data={"ids": f"{listing['id']},{listing['id']}"},
                        headers={"x-requested-with": "fetch"})
        assert r.json()["added"] == 1 and listing["id"] in r.json()["ids"]
        assert "data-signed-in" in client.get("/favorites").text
        assert listing["title"] in client.get("/favorites").text
    finally:
        client.cookies.clear()
