"""Checks store texts against Google Play and App Store limits: python mobile/store/check.py"""
import pathlib
import sys

LIMITS = {"title.txt": 30, "short_description.txt": 80, "full_description.txt": 4000, "name.txt": 30,
          "subtitle.txt": 30, "keywords.txt": 100, "promotional_text.txt": 170, "description.txt": 4000,
          "release_notes.txt": 4000}
root = pathlib.Path(__file__).parent
bad = 0
for path in sorted(root.rglob("*")):
    limit = 500 if path.parent.name == "whatsnew" else LIMITS.get(path.name)
    if path.is_file() and limit:
        n = len(path.read_text(encoding="utf-8").strip())
        ok = n <= limit
        bad += not ok
        print(f"{'ok ' if ok else 'TOO LONG'} {n:>4}/{limit:<4} {path.relative_to(root)}")
sys.exit(1 if bad else 0)
