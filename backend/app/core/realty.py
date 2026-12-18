"""Real estate depth: deal type, mortgage calculator, daily rental calendar (ADR-0013).

- «Тип сделки» of a flat or house: sale, rent by the month, rent by the night. A listing without it is a sale,
  as all listings were before. The price of a rental is per month or per night, cards and the listing say so.
- Mortgage: a plain annuity. The presets are the programmes people in Kazakhstan ask about; the numbers are
  editable in the calculator and are only a starting point, the bank decides.
- Daily rental: the owner marks taken nights in a calendar; a guest picks dates, sees the total and sends a booking
  request to the chat. No payment and no automatic booking: the owner answers and marks the nights.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import and_, delete, select

from .db import RentalBusyRow, SessionLocal
from .models import Listing
from .taxonomy import DEAL, DEAL_DAILY, DEAL_MONTH, DEAL_SALE

REALTY = {"apartments", "houses", "commercial", "garages", "land"}
DAILY_CATEGORIES = {"apartments", "houses"}
MAX_NIGHTS = 60  # a longer stay is a monthly rental
CALENDAR_DAYS = 365  # nights can be marked up to a year ahead

# Checked 18.12.2026 (krisha.kz, egov.kz, finance.kz). Rates and terms change: the calculator lets people edit them.
MORTGAGE_PRESETS = [
    {"key": "7-20-25", "name": "«7-20-25»", "rate": 7.0, "down": 20, "years": 25,
     "note": "Государственная программа: первичное жильё в новостройке, у семьи нет другого жилья"},
    {"key": "nauryz", "name": "«Наурыз», Отбасы банк", "rate": 9.0, "down": 10, "years": 19,
     "note": "Для работающих казахстанцев без жилья; для отдельных категорий ставка ниже"},
    {"key": "market", "name": "Рыночная ипотека банка", "rate": 19.0, "down": 20, "years": 20,
     "note": "Примерная ставка банков второго уровня, точную назовёт банк"},
]
INCOME_SHARE = Decimal("0.5")  # banks usually want the payment to be at most half of the income


def deal(x: Listing) -> str:
    """Sale, rent by the month or by the night; real estate without the field and everything else is a sale."""
    value = (x.attributes or {}).get(DEAL, "")
    return value if value in (DEAL_MONTH, DEAL_DAILY) and x.category in REALTY else DEAL_SALE


def is_daily(x: Listing) -> bool:
    return x.category in DAILY_CATEGORIES and deal(x) == DEAL_DAILY


def price_unit(x: Listing) -> str:
    """What the price is for, shown after it: «за сутки», «в месяц» or nothing for a sale."""
    return {DEAL_DAILY: "за сутки", DEAL_MONTH: "в месяц"}.get(deal(x), "")


def mortgage_ok(x: Listing) -> bool:
    """The calculator is shown on real estate for sale that has a price."""
    return x.category in REALTY and deal(x) == DEAL_SALE and x.direction.value == "sale" and x.price > 0


def payment(price: Decimal, down: Decimal, rate: Decimal, years: int) -> dict:
    """Monthly annuity payment, overpayment and the income a bank will likely ask for. Raises ValueError."""
    if price <= 0 or not 0 <= down < price or not 0 <= rate <= 60 or not 1 <= years <= 35:
        raise ValueError("Проверьте цену, взнос (меньше цены), ставку до 60% и срок 1–35 лет")
    loan, n = price - down, years * 12
    r = rate / Decimal(1200)
    monthly = loan / n if r == 0 else loan * r / (1 - (1 + r) ** -n)
    monthly = monthly.quantize(Decimal(1), ROUND_HALF_UP)
    return {"loan": int(loan), "monthly": int(monthly), "months": n,
            "overpay": int(max(Decimal(0), monthly * n - loan)), "income": int(monthly / INCOME_SHARE)}


# ---------- daily rental calendar ----------

def busy_days(listing_id: str, start: date | None = None, days: int = CALENDAR_DAYS) -> list[date]:
    start = start or date.today()
    with SessionLocal() as s:
        return list(s.scalars(select(RentalBusyRow.day).where(
            RentalBusyRow.listing_id == listing_id, RentalBusyRow.day >= start,
            RentalBusyRow.day < start + timedelta(days=days)).order_by(RentalBusyRow.day)))


def set_busy(listing_id: str, days: list[date]) -> list[date]:
    """Replace the taken nights from today on with `days` (past nights stay as they were)."""
    today = date.today()
    keep = sorted({d for d in days if today <= d < today + timedelta(days=CALENDAR_DAYS)})
    with SessionLocal.begin() as s:
        s.execute(delete(RentalBusyRow).where(RentalBusyRow.listing_id == listing_id, RentalBusyRow.day >= today))
        s.add_all(RentalBusyRow(listing_id=listing_id, day=d) for d in keep)
    return keep


def nights(check_in: date, check_out: date) -> list[date]:
    return [check_in + timedelta(days=i) for i in range((check_out - check_in).days)]


def check_stay(check_in: date | None, check_out: date | None) -> list[date]:
    """The nights of a stay, or ValueError with a reason a person can read."""
    if not check_in or not check_out:
        raise ValueError("Укажите даты заезда и выезда")
    if check_in < date.today():
        raise ValueError("Дата заезда уже прошла")
    if check_out <= check_in:
        raise ValueError("Выезд должен быть позже заезда")
    if (check_out - check_in).days > MAX_NIGHTS:
        raise ValueError(f"Посуточно можно снять до {MAX_NIGHTS} ночей, дольше: аренда помесячно")
    return nights(check_in, check_out)


def taken_between(listing_ids: list[str], check_in: date, check_out: date) -> set[str]:
    """Listings that have at least one taken night in [check_in, check_out)."""
    if not listing_ids:
        return set()
    with SessionLocal() as s:
        return set(s.scalars(select(RentalBusyRow.listing_id).where(and_(
            RentalBusyRow.listing_id.in_(listing_ids), RentalBusyRow.day >= check_in,
            RentalBusyRow.day < check_out)).distinct()))


def booking_text(x: Listing, check_in: date, check_out: date, guests: int) -> str:
    n = (check_out - check_in).days
    total = int(x.price) * n
    word = "ночь" if n % 10 == 1 and n % 100 != 11 else "ночи" if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14) else "ночей"
    money = lambda v: f"{v:,}".replace(",", "\u00a0") + "\u00a0₸"
    return (f"Хочу снять посуточно: {check_in:%d.%m.%Y}–{check_out:%d.%m.%Y}, {n} {word}, гостей: {guests}. "
            f"По цене объявления выходит {money(total)} ({money(int(x.price))} за сутки). Даты свободны?")


def parse_day(text: str | None) -> date | None:
    try:
        return date.fromisoformat((text or "").strip()[:10])
    except ValueError:
        return None
