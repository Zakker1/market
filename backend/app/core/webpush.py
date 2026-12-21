"""Browser notifications (Web Push with VAPID keys): works without Firebase and without a third-party script.

The browser subscribes through the service worker with our public key; the subscription (endpoint and keys)
is stored for the account. A message is encrypted for that browser and sent to its push service.
Keys: SAUDA_VAPID_PRIVATE_KEY (PEM). In development a key is made once in backend/secrets/ (not in git).
Web Push needs HTTPS (or localhost), so on the pilot without a domain it works on localhost only.
"""
from __future__ import annotations

import base64
import json
import logging
from pathlib import Path
from threading import Lock

from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from sqlalchemy import select

from .config import settings
from .db import SessionLocal, WebPushRow

log = logging.getLogger("sauda.webpush")
DEV_KEY = Path(__file__).resolve().parents[2] / "secrets" / "vapid-dev.pem"
_lock = Lock()
_key = None


def _vapid():
    global _key
    from py_vapid import Vapid02

    with _lock:
        if _key is None:
            if settings.vapid_private_key:
                _key = Vapid02.from_pem(settings.vapid_private_key.replace("\\n", "\n").encode())
            elif settings.environment == "development":
                if not DEV_KEY.exists():
                    DEV_KEY.parent.mkdir(parents=True, exist_ok=True)
                    v = Vapid02()
                    v.generate_keys()
                    DEV_KEY.write_bytes(v.private_pem())
                _key = Vapid02.from_pem(DEV_KEY.read_bytes())
        return _key


def public_key() -> str | None:
    v = _vapid()
    if v is None:
        return None
    raw = v.public_key.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


# The server later sends a POST to the subscription's address, so it must be a real browser push service:
# any other address would let a signed-in person make our server call hosts inside the network (SSRF).
PUSH_HOSTS = ("fcm.googleapis.com", "android.googleapis.com", ".push.services.mozilla.com", ".notify.windows.com",
              ".push.apple.com")


def allowed_endpoint(endpoint: str) -> bool:
    from urllib.parse import urlsplit

    try:
        u = urlsplit(endpoint)
        host, port = (u.hostname or "").lower(), u.port
    except ValueError:
        return False
    if u.scheme != "https" or u.username or u.password or port not in (None, 443) or len(endpoint) > 500:
        return False
    return any(host == h or (h.startswith(".") and host.endswith(h)) for h in PUSH_HOSTS)


def subscribe(account_id: str, endpoint: str, p256dh: str, auth: str) -> None:
    if not allowed_endpoint(endpoint):
        raise ValueError("not a browser push service")
    with SessionLocal.begin() as s:
        row = s.get(WebPushRow, endpoint)
        if row is None:
            s.add(WebPushRow(endpoint=endpoint, p256dh=p256dh, auth=auth, account_id=account_id))
        else:
            row.p256dh, row.auth, row.account_id = p256dh, auth, account_id


def unsubscribe(endpoint: str, account_id: str | None = None) -> None:
    q = WebPushRow.__table__.delete().where(WebPushRow.endpoint == endpoint)
    if account_id:
        q = q.where(WebPushRow.account_id == account_id)
    with SessionLocal.begin() as s:
        s.execute(q)


def has_subscription(account_id: str) -> bool:
    with SessionLocal() as s:
        return s.scalar(select(WebPushRow.endpoint).where(WebPushRow.account_id == account_id).limit(1)) is not None


def send(account_id: str, title: str, body: str, link: str) -> int:
    """Returns how many browsers got it; subscriptions the push service says are gone are removed."""
    v = _vapid()
    if v is None:
        return 0
    from pywebpush import WebPushException, webpush

    with SessionLocal() as s:
        subs = s.scalars(select(WebPushRow).where(WebPushRow.account_id == account_id)).all()
        subs = [(x.endpoint, x.p256dh, x.auth) for x in subs]
    sent = 0
    payload = json.dumps({"title": title, "body": body[:200], "link": link or "/notifications"}, ensure_ascii=False)
    for endpoint, p256dh, auth in subs:
        if not allowed_endpoint(endpoint):  # saved before the check existed
            unsubscribe(endpoint)
            continue
        try:
            webpush({"endpoint": endpoint, "keys": {"p256dh": p256dh, "auth": auth}}, payload, vapid_private_key=v,
                    vapid_claims={"sub": settings.vapid_subject}, ttl=24 * 3600, timeout=10)
            sent += 1
        except WebPushException as exc:
            status = getattr(exc.response, "status_code", None)
            if status in (404, 410):
                unsubscribe(endpoint)
            else:
                log.warning("web push failed: %s", status)
    return sent
