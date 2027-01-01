"""Delivery by a courier company to a pickup point (ADR-0025). One company now: CDEK, API v2.

The parcel goes from a CDEK office in the seller's city to an office the buyer chose, so neither side learns the
other's address. The buyer pays CDEK for the delivery when taking the parcel; the price of the goods stays in the
safe deal. Needs a contract: without SAUDA_CDEK_ACCOUNT and SAUDA_CDEK_SECRET there is no provider and the seller
types a track number by hand, as before. In development a built-in stand-in answers instead of CDEK.
"""
from __future__ import annotations

import logging
import math
import time
from dataclasses import dataclass
from threading import Lock

import httpx

from .config import settings

log = logging.getLogger("sauda.delivery")
POINTS_TTL = 6 * 60 * 60  # offices change rarely


class DeliveryError(RuntimeError):
    """The company refused or did not answer; the text is for people."""


@dataclass(frozen=True)
class Point:
    code: str
    address: str
    hours: str = ""
    takes_parcels: bool = True  # the seller can hand a parcel in here
    gives_parcels: bool = True  # the buyer can collect a parcel here


@dataclass(frozen=True)
class Quote:
    cost: int  # tenge, paid by the buyer on receipt
    days_min: int
    days_max: int


@dataclass(frozen=True)
class Parcel:
    order_id: str
    listing_id: str
    title: str
    price: int  # declared value: the money itself is already in the safe deal
    weight_g: int
    cost: int
    from_point: str
    to_point: str
    sender_name: str
    sender_phone: str
    recipient_name: str
    recipient_phone: str


@dataclass(frozen=True)
class State:
    code: str  # a CDEK status code, or REFUSED when the request was not accepted
    name: str = ""
    number: str = ""  # the track number, appears some seconds after the request


REFUSED = "REFUSED"
WAITING = {"", "ACCEPTED", "CREATED"}  # the seller has not handed the parcel in yet
DEAD = {REFUSED, "INVALID", "REMOVED"}
AT_POINT = "ACCEPTED_AT_PICK_UP_POINT"
DELIVERED, NOT_DELIVERED = "DELIVERED", "NOT_DELIVERED"


class Provider:
    name = ""

    def points(self, city: str) -> list[Point]:
        raise NotImplementedError

    def quote(self, from_city: str, to_city: str, weight_g: int) -> Quote:
        raise NotImplementedError

    def create(self, p: Parcel) -> str:
        """Returns the company's id of the request."""
        raise NotImplementedError

    def state(self, uid: str) -> State:
        raise NotImplementedError

    def drop(self, uid: str) -> None:
        raise NotImplementedError


class Stub(Provider):
    """Development stand-in: the same steps without a contract. Nothing leaves the computer."""

    name = "СДЭК (тест)"

    def points(self, city: str) -> list[Point]:
        return [Point("TEST1", f"{city}, тестовый пункт № 1", "Пн-Вс 09:00-20:00"),
                Point("TEST2", f"{city}, тестовый пункт № 2", "Пн-Пт 10:00-19:00")]

    def quote(self, from_city: str, to_city: str, weight_g: int) -> Quote:
        far = 0 if from_city == to_city else 900
        return Quote(1100 + far + 200 * math.ceil(weight_g / 1000), 1, 2 if not far else 5)

    def create(self, p: Parcel) -> str:
        return f"stub-{p.order_id}"

    def state(self, uid: str) -> State:
        return State("CREATED", "Создан", "TEST" + uid[-6:].upper())

    def drop(self, uid: str) -> None:
        pass


class Cdek(Provider):
    """https://api-docs.cdek.ru (v2): OAuth client credentials, then JSON."""

    name = "СДЭК"

    def __init__(self, http: httpx.Client | None = None):
        self._http = http or httpx.Client(timeout=15)
        self._lock = Lock()
        self._token, self._until = "", 0.0
        self._cities: dict[str, int] = {}
        self._points: dict[str, tuple[float, list[Point]]] = {}

    def _auth(self) -> str:
        with self._lock:
            if time.monotonic() < self._until:
                return self._token
            r = self._http.post(f"{settings.cdek_api_url}/oauth/token", data={
                "grant_type": "client_credentials", "client_id": settings.cdek_account,
                "client_secret": settings.cdek_secret})
            r.raise_for_status()
            body = r.json()
            self._token = body["access_token"]
            self._until = time.monotonic() + int(body.get("expires_in", 3600)) - 60
            return self._token

    def _call(self, method: str, path: str, **kw):
        try:
            r = self._http.request(method, f"{settings.cdek_api_url}/{path}",
                                   headers={"Authorization": f"Bearer {self._auth()}"}, **kw)
            body = r.json()
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            log.warning("cdek %s %s: %s", method, path.split("/")[0], exc)
            raise DeliveryError("СДЭК не отвечает, попробуйте позже") from exc
        error = _error(body)
        if r.status_code >= 400 or error:
            log.warning("cdek %s %s: %s %s", method, path.split("/")[0], r.status_code, error)
            raise DeliveryError(f"СДЭК не принял запрос: {error}" if error else "СДЭК не отвечает, попробуйте позже")
        return body

    def _city(self, city: str) -> int:
        if city not in self._cities:
            found = self._call("GET", "location/cities", params={"country_codes": "KZ", "city": city, "size": 5})
            if not found:
                raise DeliveryError("СДЭК не работает в этом городе")
            self._cities[city] = int(found[0]["code"])
        return self._cities[city]

    def points(self, city: str) -> list[Point]:
        saved = self._points.get(city)
        if saved and time.monotonic() - saved[0] < POINTS_TTL:
            return saved[1]
        rows = self._call("GET", "deliverypoints", params={"city_code": self._city(city), "country_code": "KZ",
                                                           "type": "PVZ", "lang": "rus"})
        out = [Point(code=x["code"], address=(x.get("location") or {}).get("address") or x["code"],
                     hours=x.get("work_time") or "", takes_parcels=x.get("is_reception", True) is not False,
                     gives_parcels=x.get("is_handout", True) is not False) for x in rows]
        out.sort(key=lambda p: p.address)
        self._points[city] = (time.monotonic(), out)
        return out

    def quote(self, from_city: str, to_city: str, weight_g: int) -> Quote:
        body = self._call("POST", "calculator/tariff", json={
            "type": 1, "currency": 2, "tariff_code": settings.cdek_tariff,  # currency 2 = tenge
            "from_location": {"code": self._city(from_city)}, "to_location": {"code": self._city(to_city)},
            "packages": [{"weight": weight_g}]})
        return Quote(math.ceil(float(body.get("total_sum") or body.get("delivery_sum") or 0)),
                     int(body.get("period_min") or 0), int(body.get("period_max") or 0))

    def create(self, p: Parcel) -> str:
        body = self._call("POST", "orders", json={
            "type": 1, "number": p.order_id, "tariff_code": settings.cdek_tariff,
            "shipment_point": p.from_point, "delivery_point": p.to_point,
            "delivery_recipient_cost": {"value": p.cost},
            "sender": {"name": p.sender_name, "phones": [{"number": p.sender_phone}]},
            "recipient": {"name": p.recipient_name, "phones": [{"number": p.recipient_phone}]},
            "packages": [{"number": "1", "weight": p.weight_g, "items": [{
                "name": p.title[:255], "ware_key": p.listing_id, "payment": {"value": 0}, "cost": p.price,
                "weight": p.weight_g, "amount": 1}]}]})
        uid = (body.get("entity") or {}).get("uuid")
        if not uid:
            raise DeliveryError("СДЭК не принял запрос")
        return str(uid)

    def state(self, uid: str) -> State:
        body = self._call_state(uid)
        entity = body.get("entity") or {}
        number = str(entity.get("cdek_number") or "")
        refused = next((r for r in body.get("requests") or []
                        if r.get("type") == "CREATE" and r.get("state") == "INVALID"), None)
        if refused and not number:
            return State(REFUSED, _first(refused.get("errors")))
        steps = [s for s in entity.get("statuses") or [] if not s.get("deleted")]
        last = max(steps, key=lambda s: str(s.get("date_time") or ""), default={})
        return State(str(last.get("code") or ""), str(last.get("name") or ""), number)

    def _call_state(self, uid: str) -> dict:
        """A refused request is a normal answer here, not an error of the call."""
        try:
            r = self._http.get(f"{settings.cdek_api_url}/orders/{uid}",
                               headers={"Authorization": f"Bearer {self._auth()}"})
            body = r.json()
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            raise DeliveryError("СДЭК не отвечает, попробуйте позже") from exc
        if not isinstance(body, dict) or not ("entity" in body or "requests" in body):
            raise DeliveryError("СДЭК не отвечает, попробуйте позже")
        return body

    def drop(self, uid: str) -> None:
        self._call("DELETE", f"orders/{uid}")


def _first(errors) -> str:
    return str((errors or [{}])[0].get("message") or "")[:200]


def _error(body) -> str:
    """The first error text wherever CDEK puts it: at the top or inside the request it answers about."""
    if not isinstance(body, dict):
        return ""
    if body.get("errors"):
        return _first(body["errors"]) or "ошибка"
    for r in body.get("requests") or []:
        if r.get("state") == "INVALID":
            return _first(r.get("errors")) or "ошибка"
    return ""


_cdek: Cdek | None = None


def provider() -> Provider | None:
    """None = no company is connected: the seller sends the parcel himself and types the number."""
    global _cdek
    if settings.delivery_provider == "cdek" and settings.cdek_account and settings.cdek_secret:
        _cdek = _cdek or Cdek()
        return _cdek
    if settings.environment == "development" and settings.delivery_provider == "stub":
        return Stub()
    return None
