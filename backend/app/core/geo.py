"""Approximate places for «Ближе ко мне»: city centres and districts of the three largest cities.

The exact address is never stored or shown (concept: safety). A listing has a city and, optionally, a district;
the distance is counted between their centres, so it is approximate by design. The visitor's position, if they
allow it, is rounded to about a kilometre in the browser and kept only in their own cookie.
"""
from __future__ import annotations

from math import asin, cos, radians, sin, sqrt

CITIES: dict[str, tuple[float, float]] = {
    "Алматы": (43.238, 76.946), "Астана": (51.169, 71.449), "Шымкент": (42.341, 69.590),
    "Караганда": (49.806, 73.085), "Актобе": (50.283, 57.167), "Атырау": (47.094, 51.924),
    "Павлодар": (52.287, 76.967), "Усть-Каменогорск": (49.948, 82.628), "Костанай": (53.214, 63.625),
    "Тараз": (42.900, 71.367), "Актау": (43.651, 51.198), "Уральск": (51.233, 51.367),
    "Семей": (50.411, 80.227), "Кызылорда": (44.853, 65.509), "Петропавловск": (54.875, 69.162),
    "Туркестан": (43.297, 68.252), "Талдыкорган": (45.017, 78.373), "Кокшетау": (53.283, 69.383),
    "Экибастуз": (51.723, 75.323), "Жезказган": (47.783, 67.767),
}

DISTRICTS: dict[str, dict[str, tuple[float, float]]] = {
    "Алматы": {
        "Алатауский": (43.270, 76.840), "Алмалинский": (43.250, 76.910), "Ауэзовский": (43.220, 76.850),
        "Бостандыкский": (43.210, 76.920), "Жетысуский": (43.290, 76.940), "Медеуский": (43.240, 76.980),
        "Наурызбайский": (43.190, 76.800), "Турксибский": (43.330, 76.960),
    },
    "Астана": {
        "Алматы": (51.150, 71.500), "Байконур": (51.180, 71.430), "Есиль": (51.110, 71.420),
        "Сарыарка": (51.190, 71.400), "Нура": (51.080, 71.380),
    },
    "Шымкент": {
        "Абайский": (42.340, 69.550), "Аль-Фарабийский": (42.320, 69.600), "Енбекшинский": (42.350, 69.630),
        "Каратауский": (42.380, 69.580), "Туран": (42.300, 69.660),
    },
}


def km(a: tuple[float, float], b: tuple[float, float]) -> float:
    (la1, lo1), (la2, lo2) = (tuple(map(radians, a)), tuple(map(radians, b)))
    h = sin((la2 - la1) / 2) ** 2 + cos(la1) * cos(la2) * sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371 * asin(sqrt(h))


def point(city: str, district: str | None = None) -> tuple[float, float] | None:
    if district and district in DISTRICTS.get(city, {}):
        return DISTRICTS[city][district]
    return CITIES.get(city)


def parse(raw: str | None) -> tuple[float, float] | None:
    """`lat,lon` from the cookie; only Kazakhstan's box is accepted, rounded to 0.01°."""
    try:
        lat, lon = (round(float(x), 2) for x in (raw or "").split(",")[:2])
    except ValueError:
        return None
    return (lat, lon) if 40 <= lat <= 56 and 46 <= lon <= 88 else None
