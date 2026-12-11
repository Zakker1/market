"""Export the website as static HTML files with demo data, to open without the server.

Usage from the backend folder:
    .venv\\Scripts\\python scripts\\export_static.py ..\\dist\\site

Forms (search, login, posting) need the server; in the static copy they lead to the matching page.
"""
from __future__ import annotations

import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
_tmp = Path(tempfile.mkdtemp(prefix="sauda-export-"))
os.environ["SAUDA_DATABASE_URL"] = f"sqlite:///{(_tmp / 'export.db').as_posix()}"
os.environ["SAUDA_MEDIA_DIR"] = str(_tmp / "media")
os.environ["SAUDA_MEDIA_BACKEND"] = "local"

from fastapi.testclient import TestClient  # noqa: E402

from app.core import repo  # noqa: E402
from app.main import app  # noqa: E402


def target(url: str) -> str:
    """Map a site URL to a file name in the export."""
    path = url.split("#")[0]
    if path in ("", "/"):
        return "index.html"
    m = re.match(r"^/listing/([A-Za-z0-9]+)", path)
    if m:
        return f"listing-{m.group(1)}.html"
    for prefix, name in (("/catalog", "catalog.html"), ("/bot", "bot.html"), ("/login", "login.html"),
                         ("/post", "login.html"), ("/profile", "login.html")):
        if path.startswith(prefix):
            return name
    return url


def rewrite(html: str) -> str:
    html = re.sub(r'(href|src)="/static/', r'\1="static/', html)

    def fix(m: re.Match) -> str:
        attr, url = m.group(1), m.group(2)
        return f'{attr}="{target(url)}"'

    html = re.sub(r'(href|action)="(/[^"]*)"', fix, html)
    return html.replace('href="/docs"', 'href="index.html"')


def main(out: Path) -> None:
    repo.init_db(with_demo=True)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    shutil.copytree(ROOT / "app" / "static", out / "static")
    client = TestClient(app)
    pages = {"index.html": "/", "catalog.html": "/catalog", "login.html": "/login",
             "bot.html": "/bot?q=Куплю 15 ноутбуков Lenovo ThinkPad до 2,7 млн в Алматы"}
    for x in repo.find_listings():
        pages[f"listing-{x.id}.html"] = f"/listing/{x.id}"
    for name, url in pages.items():
        r = client.get(url)
        r.raise_for_status()
        (out / name).write_text(rewrite(r.text), encoding="utf-8")
    print(f"{len(pages)} страниц в {out}")


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else ROOT.parent / "dist" / "site").resolve())
