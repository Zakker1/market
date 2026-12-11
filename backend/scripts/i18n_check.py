"""List template strings without a Kazakh translation.

Run from backend/:  .venv\\Scripts\\python scripts\\i18n_check.py
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "app"


def keys() -> set[str]:
    out: set[str] = set()
    for f in (ROOT / "templates").rglob("*.html"):
        out |= set(re.findall(r'_\("((?:[^"\\]|\\.)*)"\)', f.read_text(encoding="utf-8")))
        out |= set(re.findall(r"_\('([^']*)'\)", f.read_text(encoding="utf-8")))
    return {json.loads(f'"{k}"') for k in out}


def missing(lang: str = "kk") -> list[str]:
    catalog = json.loads((ROOT / "i18n" / f"{lang}.json").read_text(encoding="utf-8"))
    return sorted(k for k in keys() if k not in catalog)


if __name__ == "__main__":
    gaps = missing()
    sys.stdout.reconfigure(encoding="utf-8")
    print("\n".join(gaps) or "all strings translated")
    sys.exit(1 if gaps else 0)
