"""Per-field accuracy of the bot parser on the labeled set (tests/data/nlp_cases.jsonl).

Run from backend/:  .venv\\Scripts\\python scripts\\nlp_eval.py [-v]
"""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.core import nlp

CASES = Path(__file__).resolve().parents[1] / "tests" / "data" / "nlp_cases.jsonl"
FIELDS = ("category", "quantity", "budget", "city", "condition", "model", "lang")


def evaluate(verbose: bool = False) -> dict[str, dict[str, float]]:
    hits: dict[str, dict[str, list[bool]]] = defaultdict(lambda: defaultdict(list))
    for line in CASES.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        case = json.loads(line)
        p = nlp.parse(case["text"])
        got = {"category": p.category, "quantity": p.quantity, "city": p.city, "condition": p.condition,
               "budget": None if p.budget_max is None else int(p.budget_max), "model": p.model, "lang": p.language}
        for f in FIELDS:
            if f not in case and f in ("model", "condition"):
                expected = None if f == "condition" else got[f]  # model checked only where labeled
            else:
                expected = case.get(f)
            if isinstance(expected, int | float | Decimal) and f == "budget":
                expected = int(expected)
            ok = got[f] == expected
            for group in ("all", case["lang"]):
                hits[group][f].append(ok)
            if verbose and not ok:
                print(f"  {f}: {got[f]!r} != {expected!r}  | {case['text']}")
    return {g: {f: sum(v) / len(v) for f, v in fs.items()} for g, fs in hits.items()}


if __name__ == "__main__":
    result = evaluate("-v" in sys.argv)
    for group, fields in result.items():
        print(f"{group:6} " + "  ".join(f"{f}={v:.0%}" for f, v in fields.items()))
