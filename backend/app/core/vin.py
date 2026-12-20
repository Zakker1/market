"""VIN of a car (ISO 3779): check the format, read the maker and the model year, warn when they disagree with the
listing. Works offline, nothing is sent anywhere. The full history (owners, pledges, accidents) is not public in
Kazakhstan: the buyer checks it in eGov Mobile by plate and registration certificate, or orders a paid report.

Rules used: 17 characters without I, O, Q; positions 1-3 = maker (WMI); position 10 = model year, which makers
from Asia and North America fill in reliably (European ones often do not); position 9 = check digit, mandatory
for North America and China only, so a wrong one is a warning there and ignored elsewhere.
"""
from __future__ import annotations

import re
from datetime import date

VALID = re.compile(r"^[A-HJ-NPR-Z0-9]{17}$")

# Makers in the listing form (taxonomy «Марка»); 3-character WMI first, then 2-character prefixes.
WMI3 = {
    "JTH": "Lexus", "JTJ": "Lexus", "2T2": "Lexus",
    "KMH": "Hyundai", "KM8": "Hyundai", "5NP": "Hyundai", "5NM": "Hyundai",
    "KNA": "Kia", "KNB": "Kia", "KND": "Kia", "KNE": "Kia", "U5Y": "Kia",
    "XWB": "Chevrolet", "KL1": "Chevrolet", "KLA": "Chevrolet", "KL7": "Chevrolet", "1G1": "Chevrolet",
    "1GN": "Chevrolet", "3GN": "Chevrolet", "XUU": "Chevrolet",
    "XTA": "Lada", "XTT": "Lada",
    "WVW": "Volkswagen", "WVG": "Volkswagen", "WV1": "Volkswagen", "WV2": "Volkswagen",
    "JN1": "Nissan", "JN8": "Nissan", "SJN": "Nissan", "1N4": "Nissan", "5N1": "Nissan", "Z8N": "Nissan",
    "WDB": "Mercedes-Benz", "WDD": "Mercedes-Benz", "WDC": "Mercedes-Benz", "W1K": "Mercedes-Benz",
    "W1N": "Mercedes-Benz", "W1V": "Mercedes-Benz", "4JG": "Mercedes-Benz",
    "WBA": "BMW", "WBS": "BMW", "WBX": "BMW", "WBY": "BMW", "5UX": "BMW", "X4X": "BMW",
    "WAU": "Audi", "WA1": "Audi", "TRU": "Audi",
    "JA3": "Mitsubishi", "JA4": "Mitsubishi", "JMB": "Mitsubishi", "JMY": "Mitsubishi", "Z8T": "Mitsubishi",
    "JHM": "Honda", "JHL": "Honda", "SHH": "Honda", "1HG": "Honda", "2HG": "Honda", "5J6": "Honda",
    "JM1": "Mazda", "JM3": "Mazda", "JMZ": "Mazda",
    "JF1": "Subaru", "JF2": "Subaru", "4S3": "Subaru", "4S4": "Subaru",
    "TMB": "Skoda",
    "LGW": "Haval", "LVV": "Chery", "LVT": "Chery", "L6T": "Geely", "LB3": "Geely",
}
WMI2 = {"JT": "Toyota", "4T": "Toyota", "5T": "Toyota", "2T": "Toyota", "SB": "Toyota", "NM": "Toyota"}
WMI3["XW8"] = "Volkswagen"  # VW Group Russia builds both VW and Skoda; the maker cannot be told apart by WMI

YEAR_CODES = "ABCDEFGHJKLMNPRSTVWXY123456789"  # 30-year cycle from 1980 (A) / 2010 (A)
WEIGHTS = (8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2)
LETTERS = {**{c: i + 1 for i, c in enumerate("ABCDEFGH")}, **{c: i + 1 for i, c in enumerate("JKLMN")},
           "P": 7, "R": 9, **{c: i + 2 for i, c in enumerate("STUVWXYZ")}}


def normalize(raw: str | None) -> str:
    return re.sub(r"[\s\-]", "", raw or "").upper()


def is_valid(vin: str) -> bool:
    return bool(VALID.match(vin))


def maker(vin: str) -> str | None:
    return WMI3.get(vin[:3]) or WMI2.get(vin[:2])


def _year_reliable(vin: str) -> bool:
    return vin[0] in "JKL12345"  # Japan, Korea, China, North America


def check_digit_ok(vin: str) -> bool:
    total = sum((int(c) if c.isdigit() else LETTERS[c]) * w for c, w in zip(vin, WEIGHTS, strict=True))
    digit = total % 11
    return vin[8] == ("X" if digit == 10 else str(digit))


def model_year(vin: str, today: date | None = None) -> int | None:
    if not _year_reliable(vin) or vin[9] not in YEAR_CODES:
        return None
    limit = (today or date.today()).year + 1
    i = YEAR_CODES.index(vin[9])
    years = [y for y in (1980 + i, 2010 + i, 2040 + i) if y <= limit]
    return max(years) if years else None


def decode(raw: str | None, attrs: dict[str, str] | None = None) -> dict | None:
    """What the VIN says and where it disagrees with the listing; None for no VIN or a malformed one."""
    vin = normalize(raw)
    if not is_valid(vin):
        return None
    attrs = attrs or {}
    out = {"vin": vin, "maker": maker(vin), "year": model_year(vin), "warnings": []}
    stated_make = attrs.get("Марка", "")
    if out["maker"] and stated_make and stated_make != "Другая" and stated_make != out["maker"]:
        out["warnings"].append({"kind": "make", "vin": out["maker"], "listing": stated_make})
    try:
        stated_year = int(re.sub(r"\D", "", attrs.get("Год", ""))[:4])
    except ValueError:
        stated_year = None
    if out["year"] and stated_year and abs(out["year"] - stated_year) > 1:
        out["warnings"].append({"kind": "year", "vin": out["year"], "listing": stated_year})
    if vin[0] in "12345L" and not check_digit_ok(vin):
        out["warnings"].append({"kind": "check"})
    return out
