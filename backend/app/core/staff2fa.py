"""Second factor for staff (ADR-0017): a six-digit code from an authenticator app (TOTP, RFC 6238).

Library: pyotp. The secret is stored encrypted (Fernet) with a key that is not in the database, so a copy of the
database alone does not give the codes. A code works once (the used time step is kept), wrong codes are limited
per account, and ten one-time backup codes cover a lost phone; a forgotten phone is reset by `app.cli reset-2fa`.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time

import pyotp
from cryptography.fernet import Fernet, InvalidToken

from . import repo
from .config import settings
from .ratelimit import RateLimiter

attempts = RateLimiter(limit=5, window_seconds=15 * 60, name="staff-otp")
ISSUER = "Sauda"


def _fernet() -> Fernet:
    raw = settings.staff_otp_key or f"totp:{settings.payment_webhook_secret}"
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(raw.encode()).digest()))


def _hash_backup(code: str) -> str:
    key = (settings.staff_otp_key or settings.payment_webhook_secret).encode()
    return hmac.new(key, f"backup:{code}".encode(), hashlib.sha256).hexdigest()


def _secret(state: dict) -> str | None:
    try:
        return _fernet().decrypt(state["secret"].encode()).decode() if state["secret"] else None
    except InvalidToken:
        return None


def enrolment(account) -> dict:
    """Secret and otpauth link for the QR; made once and kept until the first right code turns it on."""
    state = repo.totp_state(account.id)
    secret = _secret(state)
    if state["on"] and secret:
        return {"on": True}
    if not secret:
        secret = pyotp.random_base32()
        repo.save_totp(account.id, secret=_fernet().encrypt(secret.encode()).decode(), on=False, step=0)
    uri = pyotp.TOTP(secret).provisioning_uri(name=account.phone, issuer_name=ISSUER)
    return {"on": False, "secret": secret, "uri": uri}


def verify(account, code: str) -> list[str] | None:
    """Right code: [] (or the new backup codes after the first right code). Wrong code: None."""
    attempts.check(account.id)
    code = "".join(ch for ch in (code or "") if ch.isalnum())[:12]
    state = repo.totp_state(account.id)
    secret = _secret(state)
    if not secret or not code:
        attempts.hit(account.id)
        return None
    if len(code) == 6 and code.isdigit():
        totp = pyotp.TOTP(secret)
        now = time.time()
        for drift in (0, -1, 1):  # the phone clock may be up to 30 seconds off
            step = int(now // totp.interval) + drift
            if step > state["step"] and hmac.compare_digest(totp.at(step * totp.interval), code):
                fresh = not state["on"]
                backup = [secrets.token_hex(4) for _ in range(10)] if fresh else []
                fields = {"step": step, "on": True}
                if fresh:
                    fields["backup"] = [_hash_backup(b) for b in backup]
                repo.save_totp(account.id, **fields)
                return backup
    elif state["on"]:
        h = _hash_backup(code.lower())
        if h in state["backup"]:
            repo.save_totp(account.id, backup=[b for b in state["backup"] if b != h])
            return []
    attempts.hit(account.id)
    return None
