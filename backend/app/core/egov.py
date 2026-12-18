"""eGov identity adapter for the «Проверенный продавец» badge (ID-001, ID-002, ADR-0013).

The person confirms who they are in eGov Mobile (or a bank app with eGov ID). The provider returns the IIN from
the signed certificate; Sauda checks it and keeps only the result and an HMAC of the IIN, so one IIN can verify
only one account. The IIN, the full name and the address are never stored.

Real access to eGov (or an aggregator that signs with eGov Mobile QR) needs a contract. Until then:
- `stub`: a built-in page that stands in for eGov Mobile, in development only;
- no provider: «через eGov» answers 503 and the person can ask for a manual check.
A real provider implements `Provider.start_url` and sends the result to /identity/webhook/<name> (HMAC-signed).
"""
from __future__ import annotations

import hashlib
import hmac
from datetime import date

from .config import settings


class Provider:
    name = "base"

    def start_url(self, check_id: str) -> str:  # where the person goes to confirm in eGov
        raise NotImplementedError


class StubProvider(Provider):
    """Development stand-in for eGov Mobile: the person types a test IIN and presses «Подписать»."""

    name = "stub"

    def start_url(self, check_id: str) -> str:
        return f"/identity/egov/{check_id}"


def provider() -> Provider | None:
    name = settings.egov_provider or ("stub" if settings.environment == "development" else "")
    if name == "stub" and settings.environment == "development":
        return StubProvider()
    return None  # a contracted provider is added here


WEIGHTS_1 = list(range(1, 12))
WEIGHTS_2 = [3, 4, 5, 6, 7, 8, 9, 10, 11, 1, 2]


def birth_date(iin: str) -> date | None:
    """The birth date coded in an IIN (YYMMDD + century digit), or None if the IIN is not valid."""
    if len(iin) != 12 or not iin.isdigit():
        return None
    d = [int(c) for c in iin]
    check = sum(a * b for a, b in zip(d, WEIGHTS_1)) % 11
    if check == 10:
        check = sum(a * b for a, b in zip(d, WEIGHTS_2)) % 11
        if check == 10:
            return None
    if check != d[11]:
        return None
    century = {1: 1800, 2: 1800, 3: 1900, 4: 1900, 5: 2000, 6: 2000}.get(d[6])
    if century is None:
        return None
    try:
        return date(century + int(iin[:2]), int(iin[2:4]), int(iin[4:6]))
    except ValueError:
        return None


def age(born: date, today: date | None = None) -> int:
    today = today or date.today()
    return today.year - born.year - ((today.month, today.day) < (born.month, born.day))


def subject_hash(iin: str) -> str:
    key = (settings.identity_webhook_secret or settings.payment_webhook_secret).encode()
    return hmac.new(key, f"iin:{iin}".encode(), hashlib.sha256).hexdigest()
