"""Fill a test database with many varied listings, so every filter of every category has something to find.

Run from backend/ with the same SAUDA_DATABASE_URL as the site under test (never a real database):
    SAUDA_DATABASE_URL=sqlite:////tmp/s1/a.db python ../tools/e2e/fill_listings.py [per_category]
"""
from __future__ import annotations

import random
import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from sqlalchemy import select  # noqa: E402

from app.core import geo, repo  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.core.db import AccountRow, ListingRow, PhotoRow, PriceHistoryRow, SessionLocal, utcnow  # noqa: E402
from app.core.taxonomy import CAR_MODELS, NUMERIC  # noqa: E402

if settings.environment != "development":
    sys.exit("Only for a development database")
PER = int(sys.argv[1]) if len(sys.argv) > 1 else 12
rnd = random.Random(7)
NUMS = {"Год": (1995, 2026), "Пробег, км": (0, 300000), "Площадь, м²": (18, 400), "Этаж": (1, 20),
        "Участок, соток": (2, 50), "Этажность": (1, 25), "Объём двигателя, л": (1, 6), "Спальных мест": (1, 10)}
WORDS = ["берёза", "гранит", "комета", "маяк", "сокол", "тополь", "янтарь", "океан", "рубин", "парус", "вулкан", "кедр"]

with SessionLocal() as s:
    owners = [a.id for a in s.scalars(select(AccountRow).where(AccountRow.phone.like("+7700000000%")))] or [None]
    photo = s.scalars(select(PhotoRow)).first()
    n = 0
    for cat in repo.categories():
        attrs_all = {}
        for c in repo.category_path(cat.slug):
            attrs_all.update({a: c.options.get(a) for a in c.attributes})
        for i in range(PER):
            attrs = {}
            for name, options in attrs_all.items():
                if rnd.random() < .12:
                    continue  # some sellers leave a characteristic empty
                if options:
                    attrs[name] = rnd.choice(options)
                elif name in NUMERIC:
                    attrs[name] = str(rnd.randint(*NUMS[name]))
                elif name == "Модель" and attrs.get("Марка") in CAR_MODELS:
                    attrs[name] = rnd.choice(CAR_MODELS[attrs["Марка"]])
                elif name != "VIN":
                    attrs[name] = rnd.choice(["Белый", "Чёрный", "Синий"])
            city = rnd.choice(repo.CITIES[:4])
            districts = list(geo.DISTRICTS.get(city, {}))
            created = utcnow() - timedelta(hours=rnd.choice([3, 30, 100, 300, 900]) + rnd.random())
            price = 0 if cat.slug == "free" else rnd.randint(1, 900) * 1000
            lid = f"L{rnd.getrandbits(40):010x}"
            direction = rnd.choice(["sale"] * 4 + ["buy", "exchange"])
            s.add(ListingRow(
                id=lid, direction=direction, title=f"{cat.name} {rnd.choice(WORDS)} {rnd.choice(WORDS)} №{n}"[:120],
                description="Проверочное объявление.", category=cat.slug, price=price, quantity=1,
                condition=rnd.choice(["new", "used"]), city=city,
                district=rnd.choice(districts) if districts and rnd.random() < .8 else None, seller_name="Проверка",
                owner_id=rnd.choice(owners), seller_type=rnd.choice(["private", "business"]),
                delivery=rnd.random() < .4, status="active", attributes=attrs, hue=rnd.randint(0, 359),
                created_at=created, confirmed_at=created,
                expires_at=None if direction == "sale" else utcnow() + timedelta(days=3),
            ))
            s.flush()
            s.add(PriceHistoryRow(listing_id=lid, price=price, changed_at=created))
            if photo and rnd.random() < .5:
                s.add(PhotoRow(listing_id=lid, key=photo.key, thumb_key=photo.thumb_key, position=0))
            n += 1
    s.commit()
    print(f"{n} listings in {len(repo.categories())} categories")
