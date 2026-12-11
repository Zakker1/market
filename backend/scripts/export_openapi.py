"""Write the API contract to docs/api/openapi.json. A test fails when the code and the file differ.

Run from backend/ after changing the API:  .venv\\Scripts\\python scripts\\export_openapi.py
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

os.environ.setdefault("SAUDA_TASKS_INTERVAL_SEC", "0")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.main import app  # noqa: E402

TARGET = Path(__file__).resolve().parents[2] / "docs" / "api" / "openapi.json"


def contract() -> str:
    return json.dumps(app.openapi(), ensure_ascii=False, indent=2, sort_keys=True) + "\n"


if __name__ == "__main__":
    TARGET.write_text(contract(), encoding="utf-8")
    print(f"written {TARGET}")
