"""Delivery providers for SMS, push and email.

The provider is chosen in settings. "console" writes to the log and keeps the last messages in memory,
which is what development and tests use. Real providers need keys in .env and are never called in tests.
"""
from __future__ import annotations

import json
import logging
import smtplib
import threading
import time
from email.message import EmailMessage

import httpx

from .config import settings

log = logging.getLogger("sauda.channels")


class Console:
    """Development provider: logs and remembers what would have been sent."""

    def __init__(self, name: str):
        self.name, self.sent = name, []

    def send(self, *args):
        self.sent.append(args)
        log.info("%s (dev, not sent): %s", self.name, args)
        return []


class MobizonSms:
    """Mobizon (mobizon.kz) SMS API: POST /service/message/sendSmsMessage, code 0 = sent."""

    def send(self, phone: str, text: str) -> list:
        data = {"recipient": phone.lstrip("+"), "text": text}
        if settings.mobizon_sender:
            data["from"] = settings.mobizon_sender
        r = httpx.post(f"{settings.mobizon_api_url}/service/message/sendSmsMessage",
                       params={"output": "json", "api": "v1", "apiKey": settings.mobizon_api_key},
                       data=data, timeout=10)
        r.raise_for_status()
        body = r.json()
        if str(body.get("code")) != "0":
            raise RuntimeError(f"Mobizon: {body.get('code')} {body.get('message')}")
        return []


class FcmPush:
    """Firebase Cloud Messaging HTTP v1. Returns tokens that are no longer valid, to forget them."""

    SCOPE = "https://www.googleapis.com/auth/firebase.messaging"

    def __init__(self):
        self._lock, self._creds = threading.Lock(), None

    def _token(self) -> str:
        from google.auth.transport.requests import Request
        from google.oauth2 import service_account

        with self._lock:
            if self._creds is None:
                self._creds = service_account.Credentials.from_service_account_file(
                    settings.fcm_credentials_file, scopes=[self.SCOPE])
            if not self._creds.valid:
                self._creds.refresh(Request())
            return self._creds.token

    def send(self, tokens: list[str], title: str, body: str, data: dict) -> list[str]:
        url = f"https://fcm.googleapis.com/v1/projects/{settings.fcm_project_id}/messages:send"
        headers = {"Authorization": f"Bearer {self._token()}"}
        dead = []
        for t in tokens:
            msg = {"message": {"token": t, "notification": {"title": title, "body": body[:200]},
                               "data": {k: str(v) for k, v in data.items()}}}
            r = httpx.post(url, headers=headers, content=json.dumps(msg), timeout=10)
            if r.status_code in (400, 404) and ("UNREGISTERED" in r.text or "INVALID_ARGUMENT" in r.text):
                dead.append(t)
            elif r.status_code >= 400:
                log.warning("FCM %s: %s", r.status_code, r.text[:200])
        return dead


class SmtpEmail:
    def send(self, to: str, subject: str, text: str) -> list:
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = settings.smtp_from, to, subject
        msg.set_content(text)
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
            smtp.starttls()
            if settings.smtp_user:
                smtp.login(settings.smtp_user, settings.smtp_password)
            smtp.send_message(msg)
        return []


def _pick(kind: str, name: str):
    real = {"sms": {"mobizon": MobizonSms}, "push": {"fcm": FcmPush}, "email": {"smtp": SmtpEmail}}[kind]
    return real[name]() if name in real else Console(kind)


sms = _pick("sms", settings.sms_provider)
push = _pick("push", settings.push_provider)
email = _pick("email", settings.email_provider)


def retry(fn, attempts: int = 3):
    """Network calls to providers: retry with a growing pause."""
    for i in range(attempts):
        try:
            return fn()
        except Exception:
            if i == attempts - 1:
                raise
            time.sleep(0.5 * 2 ** i)
