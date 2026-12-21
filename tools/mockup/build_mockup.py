"""Static design mock-up of the site and its mobile version, to show without a server.

Usage from the project folder (the site does not need to be running):
    backend\\.venv\\Scripts\\python tools\\mockup\\build_mockup.py dist\\mockup

Result: <out>/index.html (cover), <out>/mobile.html (phone frames), <out>/site/*.html (44 pages with demo
data, signed in as a demo user with listings, favourites and a chat). Links lead between the exported pages,
forms are not sent, API calls get a stub answer (demo-shim.js). The 3D hero needs http, not file://:
run «Открыть макет.bat» in the result, it starts a small local server.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
import urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parents[1] / "backend"
sys.path.insert(0, str(BACKEND))
_tmp = Path(tempfile.mkdtemp(prefix="sauda-mockup-"))
DB = _tmp / "mockup.db"
os.environ["SAUDA_DATABASE_URL"] = f"sqlite:///{DB.as_posix()}"
os.environ["SAUDA_MEDIA_DIR"] = str(_tmp / "media")
os.environ["SAUDA_MEDIA_BACKEND"] = "local"

import sqlite3

from app.core import repo
from app.main import app
from fastapi.testclient import TestClient

ME, OTHER = "+77011234567", "+77019876543"


def login(phone: str, name: str) -> TestClient:
    c = TestClient(app)
    c.post("/login", data={"phone": phone, "next": "/profile"})
    c.post("/login", data={"phone": phone, "code": "1234", "accept": "on", "next": "/profile"})
    c.post("/profile", data={"name": name, "city": "Алматы", "seller_type": "private"})
    return c


def render_pages() -> tuple[dict[str, str], list[str]]:
    """Seed a demo user (own listings, favourites, history, a chat) and render every page as that user."""
    repo.init_db(with_demo=True)
    me, other = login(ME, "Айдар"), login(OTHER, "Марат")
    db = sqlite3.connect(DB)
    aid = db.execute("select id from accounts where phone=?", (ME,)).fetchone()[0]
    bid = db.execute("select id from accounts where phone=?", (OTHER,)).fetchone()[0]
    db.execute("update listings set owner_id=?, seller_name='Айдар' where seller_name in ('Айдар','Асель','Дана')", (aid,))
    db.execute("update listings set owner_id=? where seller_name in ('Марат','Самат')", (bid,))
    db.commit()
    sofa = db.execute("select id from listings where owner_id=? and direction='sale' order by id", (bid,)).fetchone()[0]
    db.close()
    r = me.post(f"/listing/{sofa}/chat", data={"text": "Здравствуйте! Ещё актуально? Могу посмотреть сегодня вечером."})
    conv = r.url.path.rsplit("/", 1)[-1]
    for who, text in ((other, "Добрый день! Да, актуально. Подъезжайте к 19:00, ТРЦ Mega."),
                      (me, "Отлично, буду. Торг возможен?"), (other, "Немного уступлю при встрече 🙂")):
        who.post(f"/chats/{conv}", data={"text": text})
    ids = list(dict.fromkeys(re.findall(r'href="/listing/([A-Za-z0-9]+)', me.get("/catalog").text)))
    for i in ids[1:6]:
        me.post(f"/favorites/{i}", data={"what": "fav"})
    for i in ids[:8]:
        me.get(f"/listing/{i}")
    urls = {"index": "/", "catalog": "/catalog", "post": "/post", "profile": "/profile", "chats": "/chats",
            "chat": f"/chats/{conv}", "favorites": "/favorites", "notifications": "/notifications",
            "history": "/history", "compare": "/compare?ids=" + ",".join(ids[:3]), "access": "/access",
            "tasks": "/tasks", "help": "/help", "security": "/security", "photo-search": "/photo-search",
            "feedback": "/feedback", "bot": "/bot?q=" + urllib.parse.quote("Куплю 15 ноутбуков Lenovo ThinkPad до 2,7 млн в Алматы")}
    urls |= {f"listing-{i}": f"/listing/{i}" for i in ids}
    urls |= {f"legal-{d}": f"/legal/{d}" for d in ("privacy", "rules", "terms")}
    pages = {}
    for name, url in urls.items():
        resp = me.get(url)
        resp.raise_for_status()
        pages[name] = resp.text
    for uid in set(re.findall(r'href="/user/([0-9a-f-]+)"', "".join(pages.values()))):
        pages[f"user-{uid}"] = me.get(f"/user/{uid}").text
    pages["login"] = TestClient(app).get("/login").text
    return pages, ids


SIMPLE = {"catalog", "post", "profile", "bot", "favorites", "notifications", "help", "feedback", "history", "tasks",
          "security", "access", "photo-search", "compare", "login"}


def make_target(pages: dict[str, str], ids: list[str]):
    def target(url: str) -> str:
        path = url.split("#")[0].split("?")[0]
        if path in ("", "/"):
            return "index.html"
        if path.startswith("/static/"):
            return url[1:]
        m = re.match(r"^/listing/([A-Za-z0-9]+)", path)
        if m:
            return f"listing-{m.group(1)}.html" if f"listing-{m.group(1)}" in pages else f"listing-{ids[0]}.html"
        if path.startswith("/chats/"):
            return "chat.html"
        if path == "/chats":
            return "chats.html"
        m = re.match(r"^/(legal|user)/([\w-]+)", path)
        if m and f"{m.group(1)}-{m.group(2)}" in pages:
            return f"{m.group(1)}-{m.group(2)}.html"
        seg = path.strip("/").split("/")[0]
        return f"{seg}.html" if seg in SIMPLE else "#"
    return target


def replace(p: Path, pairs) -> None:
    t = p.read_text(encoding="utf-8")
    for a, b in pairs:
        if a not in t:
            raise SystemExit(f"{p.name}: не найдено {a!r}, обновите build_mockup.py")
        t = t.replace(a, b)
    p.write_text(t, encoding="utf-8")


def copy_static(site: Path) -> None:
    s = site / "static"
    shutil.copytree(BACKEND / "app" / "static", s, ignore=shutil.ignore_patterns("sw.js"))
    svg = (s / "img" / "ornament.svg").read_text(encoding="utf-8")
    data = "url(\"data:image/svg+xml," + urllib.parse.quote(svg, safe=" =:/'") + "\")"
    replace(s / "css" / "app.css", [("url(/static/img/ornament.svg)", data)])
    replace(s / "fonts" / "fonts.css", [("url(/static/fonts/", "url(")])
    replace(s / "js" / "app.js", [('import("/static/js/hero3d.js?v=18")', 'import("./hero3d.js?v=18")'),
                                  ('"/compare?ids="', '"compare.html?ids="'),
                                  ('location.href = "/";', 'location.href = "index.html";'),
                                  ('navigator.serviceWorker.register("/sw.js")', "Promise.reject()")])
    replace(s / "js" / "hero3d.js", [
        ('"/static/vendor/three/three.module.min.js"', '"../vendor/three/three.module.min.js"'),
        ('"/static/vendor/three/addons/loaders/GLTFLoader.js"', '"../vendor/three/addons/loaders/GLTFLoader.js"'),
        ("`/static/models/hero/${id}.glb?v=1`", "new URL(`../models/hero/${id}.glb`, import.meta.url).href")])


def main(out: Path) -> None:
    pages, ids = render_pages()
    if out.exists():
        shutil.rmtree(out)
    site = out / "site"
    site.mkdir(parents=True)
    copy_static(site)
    target = make_target(pages, ids)
    shim = (HERE / "demo-shim.js").read_text(encoding="utf-8").replace("__FAVS__", json.dumps(ids[1:6]))

    def link(m: re.Match) -> str:
        t = target(m.group(2))
        return f'{m.group(1)}="#" data-demo-off' if t == "#" else f'{m.group(1)}="{t}"'

    for name, html in pages.items():
        html = re.sub(r'<link rel="(manifest|canonical|alternate|preload)"[^>]*>\s*', "", html)
        html = re.sub(r'(href|src|action|data-href)="(/[^"]*)"', link, html)
        html = html.replace("<head>", "<head>\n<script>" + shim + "</script>", 1)
        (site / f"{name}.html").write_text(html, encoding="utf-8")
    phone = next((n for n, h in pages.items() if n.startswith("listing-") and "<title>iPhone 15 Pro 256" in h), f"listing-{ids[0]}")
    shutil.copy(site / f"{phone}.html", site / "listing.html")  # a stable name for the cover and the phone frames
    shutil.copy(HERE / "cover.html", out / "index.html")
    shutil.copy(HERE / "mobile.html", out / "mobile.html")
    shutil.copytree(HERE / "img", out / "img")
    (out / "Открыть макет.bat").write_text(
        "@echo off\r\ncd /d \"%~dp0\"\r\necho Макет: http://localhost:8765  (закройте это окно, чтобы остановить)\r\n"
        "start \"\" http://localhost:8765/\r\npython -m http.server 8765 2>nul || py -m http.server 8765\r\n",
        encoding="cp866")
    print(f"{len(pages)} страниц сайта в {out}")


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else HERE.parents[1] / "dist" / "mockup").resolve())
