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

from app.core import places, repo
from app.main import app
from fastapi.testclient import TestClient

# The mock-up shows invented listings: it opens by its link and stays out of search engines
NOINDEX = '<meta name="robots" content="noindex">'
CATALOG = r"/(?:catalog|" + "|".join(places.SLUGS) + r")(?=[/?\"]|$)"  # /catalog?… and /almaty/phones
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
            "feedback": "/feedback", "map": "/map", "orders": "/orders", "bot": "/bot?q=" + urllib.parse.quote("Куплю 15 ноутбуков Lenovo ThinkPad до 2,7 млн в Алматы")}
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
    # Catalog links carry the category and direction in the query; a static host ignores the query, so each
    # combination the pages link to gets its own exported page (catalog-appliances.html, catalog-sale.html...).
    seen: set[str] = set()
    for _ in range(3):  # categories link to their subcategories: follow a few levels
        todo = {}
        for html in list(pages.values()):
            for href in re.findall(rf'href="({CATALOG}[^"]*)"', html):
                name = catalog_name(href.replace("&amp;", "&"))
                if name != "catalog" and name not in pages and name not in seen:
                    todo[name] = href.replace("&amp;", "&")
        if not todo:
            break
        for name, href in todo.items():
            seen.add(name)
            q = catalog_query(href)
            resp = me.get("/catalog?" + urllib.parse.urlencode(q))
            resp.raise_for_status()
            pages[name] = resp.text
            urls[name] = "/catalog?" + urllib.parse.urlencode(q)
    # The same pages in Kazakh: the language switch in the footer leads to them (index--kk.html...)
    me.get("/lang/kk")
    for name, url in urls.items():
        pages[f"{name}--kk"] = me.get(url).text
    for uid in [n[5:] for n in pages if n.startswith("user-") and not n.endswith("--kk")]:
        pages[f"user-{uid}--kk"] = me.get(f"/user/{uid}").text
    guest = TestClient(app)
    guest.get("/lang/kk")
    pages["login--kk"] = guest.get("/login").text
    me.get("/lang/ru")
    pages["__points__"] = me.get("/map/points?direction=sale").text
    return pages, ids


def catalog_query(url: str) -> dict[str, str]:
    parts = urllib.parse.urlsplit(url)
    qs = urllib.parse.parse_qs(parts.query)
    seg = parts.path.strip("/").split("/")
    if seg[0] in places.SLUGS:  # /almaty/phones/apple: the mock-up keeps one page per category
        qs = {"category": [seg[1]]} if len(seg) > 1 else {}
    q = {k: qs[k][0] for k in ("category", "direction") if qs.get(k) and qs[k][0]}
    if "category" in q:  # one page per category (all directions), not every category x direction pair
        q.pop("direction", None)
    return q


def catalog_name(url: str) -> str:
    q = catalog_query(url)
    parts = [q[k] for k in ("category", "direction") if k in q]
    return "-".join(["catalog", *parts])


SIMPLE = {"map", "orders", "catalog", "post", "profile", "bot", "favorites", "notifications", "help", "feedback", "history", "tasks",
          "security", "access", "photo-search", "compare", "login"}


def make_target(pages: dict[str, str], ids: list[str]):
    def target(url: str, kk: bool = False) -> str:
        path = url.split("#")[0].split("?")[0]
        m = re.match(r"^/lang/(ru|kk)$", path)
        if m:  # language switch: the same page in the other language
            nxt = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).get("next", ["/"])[0]
            return target(nxt, m.group(1) == "kk")
        name = base_target(url, path)
        if kk and name.endswith(".html") and f"{name[:-5]}--kk" in pages:
            return f"{name[:-5]}--kk.html"
        return name

    def base_target(url: str, path: str) -> str:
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
        if re.match(CATALOG, path):
            name = catalog_name(url)
            return f"{name}.html" if name in pages else "catalog.html"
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
    replace(s / "js" / "app.js", [("`/static/video/${name}?v=2`", "`static/video/${name}`"),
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
    points = pages.pop("__points__")
    cats = sorted(n[len("catalog-"):] for n in pages if n.startswith("catalog-") and not n.endswith("--kk"))
    shim = ((HERE / "demo-shim.js").read_text(encoding="utf-8").replace("__FAVS__", json.dumps(ids[1:6]))
            .replace("__POINTS__", points).replace("__CATS__", json.dumps(cats)))

    for name, html in pages.items():
        kk = name.endswith("--kk")

        def link(m: re.Match, kk: bool = kk) -> str:
            t = target(m.group(2).replace("&amp;", "&"), kk)
            return f'{m.group(1)}="#" data-demo-off' if t == "#" else f'{m.group(1)}="{t}"'

        html = re.sub(r'<link rel="(manifest|canonical|alternate|preload)"[^>]*>\s*', "", html)
        html = re.sub(r'(href|src|action|data-href)="(/[^"]*)"', link, html)
        html = re.sub(r'<meta name="robots"[^>]*>', "", html)
        html = html.replace("<head>", "<head>\n" + NOINDEX + "\n<script>" + shim + "</script>", 1)
        (site / f"{name}.html").write_text(html, encoding="utf-8")
    phone = next((n for n, h in pages.items() if n.startswith("listing-") and "<title>iPhone 15 Pro 256" in h), f"listing-{ids[0]}")
    shutil.copy(site / f"{phone}.html", site / "listing.html")  # a stable name for the cover and the phone frames
    shutil.copy(HERE / "cover.html", out / "index.html")
    shutil.copy(HERE / "mobile.html", out / "mobile.html")
    for page in ("index.html", "mobile.html"):
        replace(out / page, [("<head>", "<head>\n" + NOINDEX)])
    (out / "vercel.json").write_text(json.dumps({"headers": [{"source": "/(.*)", "headers": [
        {"key": "X-Robots-Tag", "value": "noindex"}]}]}), encoding="utf-8")
    shutil.copytree(HERE / "img", out / "img")
    (out / "Открыть макет.bat").write_text(
        "@echo off\r\ncd /d \"%~dp0\"\r\necho Макет: http://localhost:8765  (закройте это окно, чтобы остановить)\r\n"
        "start \"\" http://localhost:8765/\r\npython -m http.server 8765 2>nul || py -m http.server 8765\r\n",
        encoding="cp866")
    print(f"{len(pages)} страниц сайта в {out}")


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else HERE.parents[1] / "dist" / "mockup").resolve())
