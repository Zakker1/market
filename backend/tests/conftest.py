"""Every test run gets a fresh database with the demo data.

SQLite in a temp folder by default. Set SAUDA_TEST_DATABASE_URL to a PostgreSQL database to run the same
tests there (CI does): its public schema is dropped and rebuilt by the migrations, so use a database
made only for tests.
"""
import os
import tempfile
from pathlib import Path

_db = Path(tempfile.mkdtemp(prefix="sauda-test-")) / "test.db"
_pg = os.environ.get("SAUDA_TEST_DATABASE_URL", "")
os.environ["SAUDA_DATABASE_URL"] = _pg or f"sqlite:///{_db.as_posix()}"
os.environ["SAUDA_SEED_DEMO_DATA"] = "true"
os.environ["SAUDA_MEDIA_BACKEND"] = "local"
os.environ["SAUDA_MEDIA_DIR"] = str(_db.parent / "media")
os.environ["SAUDA_NOTIFY_ASYNC"] = "false"
os.environ["SAUDA_TASKS_INTERVAL_SEC"] = "0"
os.environ["SAUDA_POW_AFTER"] = "0"  # proof of work on sign-in has its own test
os.environ["SAUDA_DAILY_PUBLICATIONS"] = "1000"  # the suite posts many listings per user; the limit has its own test
os.environ["SAUDA_PRICE_CLOSE"] = "0"  # older tests archive freely; the closing fee has its own tests
os.environ["SAUDA_PRICE_CLOSE_MULTI"] = "0"
if os.environ.get("SAUDA_TEST_OPENSEARCH_URL"):  # run the suite with the OpenSearch backend (separate index)
    os.environ["SAUDA_SEARCH_BACKEND"] = "opensearch"
    os.environ["SAUDA_OPENSEARCH_URL"] = os.environ["SAUDA_TEST_OPENSEARCH_URL"]
    os.environ["SAUDA_OPENSEARCH_INDEX"] = "listings_test"

from app.core import repo

if _pg:
    from sqlalchemy import text

    with repo.engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
repo.init_db(with_demo=True)

from app.core import search_index

if search_index.index is not None:  # the demo rows above were written before the index existed
    search_index.index.recreate()
    for _id in repo.all_listing_ids():
        search_index.index.upsert(repo.listing_by_id(_id))
    search_index.index.refresh()


import pytest

from app.core.ratelimit import ip_limiter, sms_limiter
from app.modules.chat import message_limiter
from app.modules.orders import code_limiter


@pytest.fixture(autouse=True)
def _fresh_rate_limits():
    """Tests sign in many times from one address; each test starts with clean counters."""
    sms_limiter.reset()
    ip_limiter.reset()
    message_limiter.reset()
    code_limiter.reset()
    yield
