"""eGov identity adapter for the «Проверенный продавец» badge (ID-001, ID-002, ADR-0016).

The person confirms who they are in eGov Mobile (or a bank app with eGov ID). The provider returns the IIN from
the signed certificate; Sauda checks it and keeps only the result and an HMAC of the IIN, so one IIN can verify
only one account. The IIN, the full name and the address are never stored.

Providers (SAUDA_EGOV_PROVIDER):
- `sigex`: the person signs a one-time text in eGov Mobile by QR (or by a link on the phone). SIGEX passes the
  signature from the phone to us; our own NCANode service checks it against the National Certification Centre and
  reads the IIN from the certificate, so SIGEX's word alone is never enough. Switch on after agreeing with SIGEX;
- `stub`: a built-in page that stands in for eGov Mobile, in development only;
- empty: «через eGov» answers 503 and the person can ask for a manual check.
Another aggregator can send its result to /identity/webhook/<name> (HMAC-signed).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import re
import time
from dataclasses import dataclass
from datetime import date
from urllib.parse import urlsplit

import httpx

from .config import settings

log = logging.getLogger("sauda.egov")
SIGN_TIME = 5 * 60  # how long the QR waits for the phone


class Provider:
    name = "base"

    def start_url(self, check_id: str) -> str:  # where the person goes to confirm in eGov
        raise NotImplementedError


class StubProvider(Provider):
    """Development stand-in for eGov Mobile: the person types a test IIN and presses «Подписать»."""

    name = "stub"

    def start_url(self, check_id: str) -> str:
        return f"/identity/egov/{check_id}"


class EgovError(RuntimeError):
    """The services did not answer as expected; the check stays open and can be repeated."""


@dataclass(frozen=True)
class Signing:
    """One QR on the screen."""

    qr: str  # picture, base64
    link: str  # opens eGov Mobile on the same phone
    data_url: str
    sign_url: str
    text: bytes  # what the person signs; has the check id, so a signature made elsewhere does not fit


class SigexProvider(Provider):
    """https://sigex.kz/support/developers (/api/egovQr) + NCANode (/cms/verify)."""

    name = "sigex"

    def __init__(self, http: httpx.Client | None = None):
        self._http = http or httpx.Client(timeout=40)

    def start_url(self, check_id: str) -> str:
        return f"/identity/egov/{check_id}"

    def _json(self, method: str, url: str, **kw) -> dict:
        r = self._http.request(method, url, **kw)
        r.raise_for_status()
        body = r.json()
        if not isinstance(body, dict):
            raise EgovError("unexpected answer")
        if body.get("message"):
            raise EgovError(str(body["message"])[:200])
        return body

    def _own(self, url: str) -> str:
        """The addresses for the next steps come in the answer: only the same https host is followed."""
        if urlsplit(url).scheme != "https" or urlsplit(url).netloc != urlsplit(settings.sigex_url).netloc:
            raise EgovError("foreign address in the answer")
        return url

    def open(self, check_id: str) -> Signing:
        try:
            body = self._json("POST", f"{settings.sigex_url}/api/egovQr",
                              json={"description": f"{settings.app_name}: подтверждение личности"})
            qr = re.sub(r"\s", "", str(body["qrCode"]))
            base64.b64decode(qr, validate=True)
            link = str(body.get("eGovMobileLaunchLink") or "")
            return Signing(qr=qr, link=link if link.startswith("https://") else "", data_url=self._own(body["dataURL"]),
                           sign_url=self._own(body["signURL"]),
                           text=f"{settings.app_name}: подтверждаю свою личность. Проверка {check_id}".encode())
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            raise EgovError(f"sigex: {exc}") from exc

    def _patient(self, until: float, method: str, url: str, **kw) -> dict:
        """SIGEX holds the request until the phone acts; a cut connection is asked again."""
        while True:
            try:
                return self._json(method, url, **kw)
            except httpx.TransportError as exc:
                if time.monotonic() > until:
                    raise EgovError("the phone did not answer") from exc
                time.sleep(1)

    def wait(self, sg: Signing) -> str | None:
        """Blocks until the person signs. The IIN, or None if they refused."""
        until = time.monotonic() + SIGN_TIME
        data = base64.b64encode(sg.text).decode()
        name = f"{settings.app_name}: подтверждение личности"
        try:
            self._patient(until, "POST", sg.data_url, json={
                "signMethod": "CMS_SIGN_ONLY", "version": 1,
                "documentsToSign": [{"id": 1, "nameRu": name, "nameKz": name, "nameEn": name, "meta": [],
                                     "document": {"file": {"mime": "", "data": data}}}]})
            body = self._patient(until, "GET", sg.sign_url)
            if body.get("status") == "CANCELED":
                return None
            return self.read(str(body["documentsToSign"][0]["document"]["file"]["data"]), data)
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
            raise EgovError(f"sigex: {exc}") from exc

    def read(self, cms: str, data: str) -> str:
        """Our own check of the signature over our own text; the IIN from the signer's certificate."""
        r = self._http.post(f"{settings.ncanode_url}/cms/verify",
                            json={"cms": re.sub(r"\s", "", cms), "data": data, "revocationCheck": ["OCSP"]})
        r.raise_for_status()
        body = r.json()
        signers = body.get("signers") or []
        if body.get("valid") is not True or len(signers) != 1:
            raise EgovError("the signature is not valid")
        cert = signers[0]["certificates"][0]
        if cert.get("valid") is not True:
            raise EgovError("the certificate is not valid")
        return str(cert["subject"]["iin"])


def provider() -> Provider | None:
    name = settings.egov_provider or ("stub" if settings.environment == "development" else "")
    if name == "stub" and settings.environment == "development":
        return StubProvider()
    if name == "sigex":
        return SigexProvider()
    return None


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
