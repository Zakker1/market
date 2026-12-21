"""Rate limits shared through Redis (several workers). Runs when redis-server is installed, otherwise skipped."""
import shutil
import socket
import subprocess
import time

import pytest
from fastapi import HTTPException

from app.core import ratelimit
from app.core.ratelimit import RateLimiter


@pytest.fixture(scope="module")
def redis_url():
    exe = shutil.which("redis-server")
    if not exe:
        pytest.skip("redis-server is not installed")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    proc = subprocess.Popen([exe, "--port", str(port), "--save", "", "--appendonly", "no"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(50):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.1).close()
            break
        except OSError:
            time.sleep(0.1)
    yield f"redis://127.0.0.1:{port}/0"
    proc.terminate()
    proc.wait(5)


def test_two_workers_share_one_limit(redis_url):
    ratelimit.use_store(redis_url)
    try:
        a = RateLimiter(3, 60, name="test-shared-a")
        a.reset()
        a.hit("k")
        a.hit("k")
        # another worker process has its own RateLimiter object with the same name and empty memory
        b = RateLimiter.__new__(RateLimiter)
        b.__dict__.update(a.__dict__, hits={}, _item=None)
        b.hit("k")
        with pytest.raises(HTTPException) as e:
            b.hit("k")
        assert e.value.status_code == 429 and int(e.value.headers["Retry-After"]) > 0
        with pytest.raises(HTTPException):
            a.check("k")
        assert not a.hits  # nothing was counted in process memory
        a.check("other")  # other keys are untouched
    finally:
        ratelimit.use_store("")


def test_redis_down_falls_back_to_memory():
    ratelimit.use_store("redis://127.0.0.1:1/0")  # nothing listens there
    try:
        lim = RateLimiter(2, 60, name="test-fallback")
        lim.hit("k")
        lim.hit("k")
        with pytest.raises(HTTPException):
            lim.hit("k")
        assert len(lim.hits["k"]) == 2
    finally:
        ratelimit.use_store("")


def test_limiter_names_are_unique():
    with pytest.raises(ValueError):
        RateLimiter(1, 1, name="sms")
