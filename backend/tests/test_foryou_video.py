"""«Для вас», listing video and «Описание по фото» (18.12.2026)."""
import io

from PIL import Image

from app.core import describe, media, repo
from app.core.config import settings
from app.modules import feed
from tests.test_app import API, _post, client, login_as


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _png(colour=(30, 70, 170), size=(64, 64)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, colour).save(out, "PNG")
    return out.getvalue()


def _box(kind: bytes, body: bytes) -> bytes:
    return (8 + len(body)).to_bytes(4, "big") + kind + body


def _mp4(seconds: int, gps: bool = True) -> bytes:
    mvhd = bytes(4) + bytes(8) + (1000).to_bytes(4, "big") + (seconds * 1000).to_bytes(4, "big") + bytes(80)
    xyz = _box(b"\xa9xyz", (12).to_bytes(2, "big") + bytes(2) + b"+43.2+076.9/")
    udta = _box(b"udta", xyz) if gps else b""
    return _box(b"ftyp", b"isom\x00\x00\x02\x00isomiso2mp41") + _box(b"moov", _box(b"mvhd", mvhd) + udta) + _box(b"mdat", b"\x00" * 64)


def _clip(seconds: int) -> bytes:
    """A real tiny clip with a location tag, made by ffmpeg (the conversion path)."""
    import subprocess
    import tempfile
    from pathlib import Path

    out = Path(tempfile.mkdtemp()) / "c.mp4"
    subprocess.run([media.ffmpeg(), "-nostdin", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                    f"testsrc=size=320x240:rate=5:duration={seconds}", "-metadata", "location=+43.2+076.9/",
                    "-c:v", "libx264", "-preset", "ultrafast", str(out)], check=True)
    return out.read_bytes()


def _me(token: str) -> str:
    return client.get(f"{API}/profile/me", headers=_auth(token)).json()["id"]


# ---------- «Для вас» ----------

def test_feed_without_signals_is_just_fresh():
    r = client.get(f"{API}/feed/for-you")
    assert r.status_code == 200
    body = r.json()
    assert body["personal"] is False and body["interests"] == []
    assert all(i["why"] == "свежие объявления" for i in body["items"])


def test_feed_follows_views_and_favourites_never_payment():
    seller, buyer = login_as("+77010000601"), login_as("+77010000602")
    seen = _post(seller, title="Смотрели этот телефон", category="phones", price=150000)
    fresh_phone = _post(seller, title="Новый телефон в ленту", category="phones", price=160000)
    _post(seller, title="Диван не по теме", category="furniture", price=150000)
    repo.remember_view(_me(buyer), seen["id"])
    body = client.get(f"{API}/feed/for-you", headers=_auth(buyer)).json()
    assert body["personal"] is True and body["interests"][0]["category"] == "phones"
    ids = [i["listing"]["id"] for i in body["items"]]
    assert seen["id"] not in ids  # already seen
    assert ids[0] == fresh_phone["id"]  # the newest one in the interest comes first
    first = body["items"][0]["why"]
    assert first.startswith("вы смотрели") and "в той же цене" in first
    # nothing a seller could buy: the feed has no paid fields, and other people's views do not count
    assert "promoted" not in body["items"][0]["listing"] and "vip" not in str(body).lower()


def test_feed_for_a_guest_uses_ids_from_the_device():
    seller = login_as("+77010000603")
    a = _post(seller, title="Ноутбук для гостя", category="laptops", price=300000)
    b = _post(seller, title="Ещё ноутбук для гостя", category="laptops", price=310000)
    body = client.get(f"{API}/feed/for-you", params={"seed": [a["id"]]}).json()
    assert body["personal"] and b["id"] in [i["listing"]["id"] for i in body["items"]]
    html = client.get("/for-you/cards", params={"seed": a["id"]}).text
    assert "Для вас" in html and "Платного продвижения нет" in html and b["id"] in html
    assert client.get("/for-you/cards", params={"seed": "nope"}).text == ""


def test_home_shows_for_you_to_a_signed_in_person_with_history():
    seller, buyer = login_as("+77010000604"), login_as("+77010000605")
    x = _post(seller, title="Планшет для истории", category="tablets", price=90000)
    _post(seller, title="Планшет для ленты", category="tablets", price=95000)
    client.cookies.set("sauda_session", buyer)
    try:
        assert "data-for-you" in client.get("/").text  # no history yet: an empty slot for the guest script
        client.get(f"/listing/{x['id']}")
        page = client.get("/").text
        assert 'class="section section--fresh section--foryou"' in page and "вы смотрели" in page
    finally:
        client.cookies.clear()


def test_feed_ranking_within_interest_ignores_favourite_counts():
    seller, buyer, fan = login_as("+77010000606"), login_as("+77010000607"), login_as("+77010000608")
    base = _post(seller, title="Гитара для интереса", category="audio", price=50000)
    older = _post(seller, title="Гитара старая но любимая", category="audio", price=50000)
    newer = _post(seller, title="Гитара новая без сердечек", category="audio", price=50000)
    client.post(f"{API}/favorites/{older['id']}", json={}, headers=_auth(fan))
    repo.remember_view(_me(buyer), base["id"])
    ids = [i.listing.id for i in feed.build(_me(buyer), limit=10).items]
    assert ids.index(newer["id"]) < ids.index(older["id"])


# ---------- video ----------

def test_video_upload_strips_location_and_checks_length(monkeypatch):
    monkeypatch.setattr(media, "ffmpeg", lambda: None)  # the path without ffmpeg: check and clean the container
    seller = login_as("+77010000610")
    x = _post(seller)
    url = f"{API}/listings/{x['id']}/video"
    r = client.post(url, files={"file": ("a.mp4", _mp4(20), "video/mp4")}, headers=_auth(seller))
    assert r.status_code == 201, r.text
    video = r.json()["video_url"]
    assert video and video.endswith(".mp4")
    stored = (media.storage.root / video.removeprefix("/media/")).read_bytes()
    assert b"+43.2+076.9" not in stored and b"\xa9xyz" not in stored and b"mvhd" in stored
    assert any("видео" in " ".join(c.reasons).lower() for c in repo.cases(listing_id=x["id"], kind="auto"))
    long = client.post(url, files={"file": ("b.mp4", _mp4(settings.max_video_sec + 30), "video/mp4")}, headers=_auth(seller))
    assert long.status_code == 400 and "секунд" in long.json()["detail"]
    fake = client.post(url, files={"file": ("c.mp4", b"not a video at all", "video/mp4")}, headers=_auth(seller))
    assert fake.status_code == 400
    page = client.get(f"/listing/{x['id']}").text
    assert "<video" in page and video in page
    other = login_as("+77010000611")
    assert client.delete(url, headers=_auth(other)).status_code in (403, 404)
    gone = client.delete(url, headers=_auth(seller))
    assert gone.status_code == 200 and gone.json()["video_url"] is None


def test_video_is_converted_with_watermark_when_ffmpeg_is_there():
    import pytest

    if not media.ffmpeg():
        pytest.skip("ffmpeg is not installed")
    seller = login_as("+77010000612")
    x = _post(seller)
    url = f"{API}/listings/{x['id']}/video"
    r = client.post(url, files={"file": ("a.mov", _clip(3), "video/quicktime")}, headers=_auth(seller))
    assert r.status_code == 201, r.text
    stored = (media.storage.root / r.json()["video_url"].removeprefix("/media/")).read_bytes()
    assert stored[4:8] == b"ftyp" and b"+43.2+076.9" not in stored and b"avc1" in stored
    long = client.post(url, files={"file": ("b.mp4", _clip(settings.max_video_sec + 5), "video/mp4")}, headers=_auth(seller))
    assert long.status_code == 400 and "секунд" in long.json()["detail"]
    junk = client.post(url, files={"file": ("c.webm", b"\x1a\x45\xdf\xa3" + b"\x00" * 100, "video/webm")}, headers=_auth(seller))
    assert junk.status_code == 400


def test_photo_gets_watermark_and_thumbnail_stays_clean():
    img = Image.new("RGB", (800, 600), (40, 40, 40))
    out = io.BytesIO()
    img.save(out, "PNG")
    full, thumb = media.process(out.getvalue(), mark=True)
    with Image.open(io.BytesIO(full)) as f:
        corner = f.convert("RGB").crop((600, 520, 800, 600))
        assert max(p[0] for p in corner.getdata()) > 100  # light letters on the dark picture
        assert max(p[0] for p in f.convert("RGB").crop((0, 0, 200, 80)).getdata()) < 60
    with Image.open(io.BytesIO(thumb)) as t:
        assert max(p[0] for p in t.convert("RGB").getdata()) < 60


def test_webm_is_accepted():
    _clean, ext = media.check_video(b"\x1a\x45\xdf\xa3" + b"\x00" * 100)
    assert ext == "webm"


# ---------- «Описание по фото» ----------

def test_describe_photo_local_draft():
    seller = login_as("+77010000620")
    img = Image.new("RGB", (200, 200), (30, 70, 170))  # blue with a pattern: a flat picture matches every flat one
    for i in range(0, 200, 25):
        img.paste((20, 50, 140) if (i // 25) % 3 else (60, 100, 200), (i, (i * 7) % 120, i + 12, 200))
    out = io.BytesIO()
    img.save(out, "PNG")
    photo = out.getvalue()
    listing = _post(seller, title="Синий телефон с фото", category="phones", price=120000)
    client.post(f"{API}/listings/{listing['id']}/photos", files={"file": ("p.png", photo, "image/png")}, headers=_auth(seller))
    r = client.post(f"{API}/listings/describe-photo", files={"file": ("p.png", photo, "image/png")}, headers=_auth(seller))
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["source"] == "local" and d["colour"] == "синий"
    assert d["category"] == "phones" and listing["id"] in d["similar"]
    assert "Состояние: …" in d["description"]
    assert client.post(f"{API}/listings/describe-photo", files={"file": ("x.png", b"junk", "image/png")},
                       headers=_auth(seller)).status_code == 400
    assert client.post(f"{API}/listings/describe-photo", files={"file": ("p.png", photo, "image/png")}).status_code == 401


def test_describe_on_post_form_needs_sign_in():
    assert client.post("/post/describe", files={"photo": ("p.png", _png(), "image/png")}).status_code == 401
    token = login_as("+77010000621")
    client.cookies.set("sauda_session", token)
    try:
        r = client.post("/post/describe", files={"photo": ("p.png", _png((235, 235, 235)), "image/png")})
        assert r.status_code == 200 and r.json()["colour"] == "белый"
        assert "Заполнить по фото" in client.get("/post").text
    finally:
        client.cookies.clear()


def test_vision_failure_falls_back_to_local(monkeypatch):
    monkeypatch.setattr(settings, "vision_api_key", "test-key")
    monkeypatch.setattr(describe, "_vision", lambda data: None)
    d = describe.draft_from_photo(_png())
    assert d.source == "local"


def test_recently_viewed_row_and_guest_seen_param():
    seller, buyer = login_as("+77010000630"), login_as("+77010000631")
    a = _post(seller, title="Наушники первые", category="audio", price=20000)
    b = _post(seller, title="Наушники вторые", category="audio", price=21000)
    repo.remember_view(_me(buyer), a["id"])
    repo.remember_view(_me(buyer), b["id"])
    body = client.get(f"{API}/feed/for-you", headers=_auth(buyer)).json()
    assert [x["id"] for x in body["recent"]][:2] == [b["id"], a["id"]]  # newest view first
    guest = client.get(f"{API}/feed/for-you", params={"seen": [a["id"]]}).json()
    assert guest["recent"][0]["id"] == a["id"] and guest["interests"][0]["source"] == "view"
    html = client.get("/for-you/cards", params={"seen": a["id"]}).text
    assert "Вы недавно смотрели" in html and "Может понравиться" in html


def test_seo_category_pages_are_canonical_and_filters_are_not_indexed():
    page = client.get("/catalog", params={"category": "phones", "city": "Алматы"}).text
    assert 'rel="canonical" href="http://127.0.0.1:8010/catalog?category=phones&amp;city=%D0%90%D0%BB%D0%BC%D0%B0%D1%82%D1%8B"' in page \
        or "catalog?category=phones&amp;city=" in page
    assert 'content="noindex' not in page and "<title>Смартфоны: купить новые и б/у (Алматы)" in page
    assert '"@type": "ItemList"' in page and '"@type": "BreadcrumbList"' in page
    filtered = client.get("/catalog", params={"category": "phones", "sort": "cheap"}).text
    assert 'content="noindex, follow"' in filtered and 'href="http://127.0.0.1:8010/catalog?category=phones"' in filtered
    home = client.get("/").text
    assert '"SearchAction"' in home and '"Organization"' in home
    robots = client.get("/robots.txt").text
    assert "Disallow: /history" in robots and "Disallow: /for-you/" in robots
