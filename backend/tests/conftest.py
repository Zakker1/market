"""Every test run gets its own fresh SQLite database with the demo data."""
import os
import tempfile
from pathlib import Path

_db = Path(tempfile.mkdtemp(prefix="sauda-test-")) / "test.db"
os.environ["SAUDA_DATABASE_URL"] = f"sqlite:///{_db.as_posix()}"
os.environ["SAUDA_SEED_DEMO_DATA"] = "true"
os.environ["SAUDA_MEDIA_BACKEND"] = "local"
os.environ["SAUDA_MEDIA_DIR"] = str(_db.parent / "media")

from app.core import repo

repo.init_db(with_demo=True)


import pytest

from app.core.ratelimit import sms_limiter


@pytest.fixture(autouse=True)
def _fresh_rate_limits():
    """Tests sign in many times from one address; each test starts with clean counters."""
    sms_limiter.reset()
    yield
