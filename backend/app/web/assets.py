"""Addresses of our CSS and JS files with a version made from their content (ADR-0023).

A file that changed gets a new address, so nobody sees an old copy from a cache; nobody has to raise a number by
hand. Templates keep writing `/static/css/app.css?v=1`: whatever number stands there is replaced on the way out.
"""
from __future__ import annotations

import hashlib
import re
from functools import lru_cache
from pathlib import Path

from jinja2.ext import Extension

APP = Path(__file__).resolve().parents[1]
STATIC = APP / "static"
VERSIONED = re.compile(r'(/static/(?!vendor/)[\w./-]+\.(?:css|js))\?v=[\w.-]+')


@lru_cache(maxsize=256)
def _digest(path: Path, _mtime: int, _size: int) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def version(url_path: str) -> str:
    """Version of a file under /static; empty when there is no such file."""
    path = (STATIC / url_path.removeprefix("/static/")).resolve()
    if not path.is_relative_to(STATIC) or not path.is_file():
        return ""
    stat = path.stat()
    return _digest(path, stat.st_mtime_ns, stat.st_size)


def asset(url_path: str) -> str:
    return f"{url_path}?v={version(url_path)}"


class AssetVersions(Extension):
    """Turns `/static/x.css?v=…` in a template into a call, so an edited file gets its version without a restart."""

    def __init__(self, environment):
        super().__init__(environment)
        environment.globals["asset"] = asset

    def preprocess(self, source, name, filename=None):
        return VERSIONED.sub(r"{{ asset('\1') }}", source)


@lru_cache(maxsize=1)
def release() -> str:
    """One version for everything in /static: when any file changes, phones drop the whole saved copy of the site."""
    total = hashlib.sha256()
    for path in sorted(p for p in STATIC.rglob("*") if p.is_file()):
        total.update(path.relative_to(STATIC).as_posix().encode() + b"\0" + path.read_bytes())
    return total.hexdigest()[:12]


def service_worker() -> str:
    """static/sw.js with the list of files every page needs and the version of the saved copy filled in."""
    import json

    base = (APP / "templates" / "base.html").read_text(encoding="utf-8")
    files = sorted({m.group(1) for m in VERSIONED.finditer(base)})
    body = (STATIC / "sw.js").read_text(encoding="utf-8")
    return body.replace("/*ASSETS*/", json.dumps([asset(f) for f in files])[1:-1]).replace("/*RELEASE*/", release())
