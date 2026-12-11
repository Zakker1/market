"""Rebuild the OpenSearch index from the listings table.

Run from backend/ with SAUDA_SEARCH_BACKEND=opensearch:  .venv\\Scripts\\python scripts\\reindex.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core import repo, search_index

if search_index.index is None:
    sys.exit("Set SAUDA_SEARCH_BACKEND=opensearch first")
search_index.index.recreate()
ids = repo.all_listing_ids()
for lid in ids:
    x = repo.listing_by_id(lid)
    if x:
        search_index.index.upsert(x)
search_index.index.refresh()
print(f"indexed {len(ids)} listings")
