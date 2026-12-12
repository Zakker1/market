"""Compute perceptual hashes for photos uploaded before they existed (copied-photo check and search by photo).

Run from backend/ once after the migration:  .venv\\Scripts\\python scripts\\backfill_photo_hashes.py
Reads the files through their public URLs for S3, or from the media folder for local storage.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx
from sqlalchemy import select

from app.core import media, photohash
from app.core.db import PhotoRow, SessionLocal


def read(key: str) -> bytes | None:
    if isinstance(media.storage, media.LocalStorage):
        path = media.storage._path(key)
        return path.read_bytes() if path.exists() else None
    r = httpx.get(media.storage.url(key), timeout=20)
    return r.content if r.status_code == 200 else None


def main() -> None:
    done = 0
    with SessionLocal.begin() as s:
        for p in s.scalars(select(PhotoRow).where(PhotoRow.phash.is_(None))):
            data = read(p.key)
            if data:
                p.phash = photohash.dhash(data)
                done += 1
    print(f"hashed {done} photos")


if __name__ == "__main__":
    main()
