"""What a search query is really asking for (ADR-0010).

People type a whole sentence into the search box: «продам срочно хороший айфон 13 недорого Алматы»,
«арзан ноутбук lenovo алматыда 200 мыңға дейін», «куплю PS5 б/у до 250к». Only part of it names the thing.
`understand` splits the query into:

- terms: the words the listing has to contain (the item, brand, model, numbers like «13» or «256»);
- soft: describing words that only order results («оригинал», «чёрный», «полный комплект»);
- filters: city, price from/to and condition, taken out of the text so they filter instead of being matched;
- dropped: filler that says nothing about the item («продам», «срочно», «хороший», «недорого», «сатамын», «арзан»).

Rule-based like the bot parser (core/nlp.py) and sharing its dictionaries, so it works the same way in Russian,
Kazakh and mixed speech and every decision can be shown to the person. «Недорого» never becomes a price:
nobody said how much, and the ranking must not guess.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal

from . import nlp

# Words that tell how the person feels about the deal, not what the item is. Russian, Kazakh, transliterated.
FILLER = {
    # selling / buying / looking
    "продам", "продаю", "продается", "продаётся", "продаются", "продажа", "продаем", "продаём", "отдам", "куплю",
    "покупка", "купить", "ищу", "ищем", "нужен", "нужна", "нужно", "нужны", "хочу", "срочно", "срочная",
    "срочный", "сатамын", "сатам", "сатылады", "сатып", "сату", "аламын", "алам", "керек", "іздеймін", "издеймин",
    "сатамыз", "жедел", "шұғыл", "шугыл", "тез", "prodam", "kuplu", "srochno",
    # praise and price feelings
    "хороший", "хорошая", "хорошее", "хорошие", "хорошем", "хорошей", "отличный", "отличная", "отличное",
    "отличном", "идеальный", "идеальная", "идеальное", "идеальном", "идеал", "супер", "класс",
    "классный", "шикарный", "красивый", "недорого", "недорогой", "недорогая", "недорогие", "дешево", "дешёво",
    "дешевый", "дешёвый", "дешевле", "выгодно", "выгодная", "торг", "уместен", "обмен", "возможен",
    "жақсы", "жаксы", "керемет", "тамаша", "әдемі", "арзан", "арзанға", "арзанга", "арзандау", "бағасы",
    # state / misc
    "состояние", "состоянии", "состоянием", "рабочий", "рабочая", "рабочее", "полностью", "очень", "почти",
    "как", "цена", "ценой", "звоните", "пишите", "сегодня", "город", "городе", "г", "жағдайы", "жағдайда",
    "күйде", "күйі", "күйінде", "өте", "қаласы", "қаласында", "қала", "бар", "ма", "ме", "па", "пе", "бе",
    "мне", "есть", "кто", "продаст", "продает", "продаёт", "можно", "только", "тек", "пожалуйста", "please",
    "из", "у", "и", "в", "во", "на", "с", "со", "для", "по", "за", "от", "до", "или", "не", "же",
    "мен", "және", "үшін", "немесе", "бірге",
}
# Describe the item, but a listing without them is still a fit: they only lift the better match.
SOFT = {"оригинал", "оригинальный", "original", "полный", "комплект", "комплекте", "коробка", "коробке",
        "гарантия", "гарантии", "кепілдік", "документы", "чек", "черный", "чёрный", "белый", "синий", "красный",
        "серый", "золотой", "қара", "ақ", "көк", "қызыл"}
UNITS = {"гб", "gb", "тб", "tb", "мп", "mp", "дюйм", "дюймов", "inch", "мм", "см", "тг", "тенге", "теңге", "kzt",
         "шт", "штук", "штуки", "дана", "км", "km", "кг", "kg", "размер", "размера", "размеры", "р", "өлшем", "өлшемі"}
CONDITION_WORDS = {"бу", "б", "новый", "новая", "новое", "новые", "новую", "нового", "жаңа", "қолданылған",
                   "подержанный", "used", "new", "запечатан", "запечатанный", "упаковке"}
_TOKEN = re.compile(r"[a-zа-яәғқңөұүһі0-9]+(?:[-/][a-zа-яәғқңөұүһі0-9]+)*")
_FROM = re.compile(rf"(?<![а-яәғқңөұүһі])от\s*{nlp.NUM}{nlp.MULT_RE}{nlp.CURRENCY}")
_FROM_KK = re.compile(rf"{nlp.NUM}{nlp.MULT_RE}{nlp.CURRENCY}\s*(?:-?(?:нан|нен|дан|ден|тан|тен))?\s*бастап")


@dataclass
class Understood:
    text: str
    terms: list[str] = field(default_factory=list)
    soft: list[str] = field(default_factory=list)
    anchors: list[str] = field(default_factory=list)  # the item itself: a brand or a product noun
    city: str | None = None
    price_min: Decimal | None = None
    price_max: Decimal | None = None
    condition: str | None = None  # new | used
    category: str | None = None
    dropped: list[str] = field(default_factory=list)
    language: str = "ru"

    @property
    def query(self) -> str:
        """The words to look for, as a plain string (for OpenSearch and for the «искать только…» link)."""
        return " ".join(self.terms)

    @property
    def changed(self) -> bool:
        """True when the query said more than the item: there is something to show the person."""
        return bool(self.dropped or self.city or self.price_min or self.price_max or self.condition or self.soft)


NOT_CITY = ("семейн",)  # «семейная палатка» is not the city of Семей
_BRAND_NUM = "|".join(re.escape(b) for b in nlp.BRANDS if " " not in b and not b[-1].isdigit())
SEMEY = {"семее", "семея", "семею", "семеем"}  # the stem «семей» misses these forms


def _city_of(token: str) -> str | None:
    if token.startswith(NOT_CITY):
        return None
    if token in SEMEY:
        return "Семей"
    return next((name for stem, name in nlp.CITIES.items() if token.startswith(stem)), None)


def _is_city(token: str) -> bool:
    return _city_of(token) is not None


def _city(low: str) -> str | None:
    if any(w in low for w in nlp.WHOLE_COUNTRY):
        return None
    return next((c for tok in _TOKEN.findall(low) if (c := _city_of(tok))), None)


def _condition(low: str) -> str | None:
    """Like the bot's, but «New Balance», «New Era» and «новый год» are names, not the state of the item."""
    return nlp.condition(re.sub(r"\bnew (?:balance|era|york)\b|\bнов(?:ый|ого|ому|ым) год\w*", " ", low))


def _is_price(low: str, value, a: int, b: int) -> bool:
    """Throws out numbers that look like a budget but are a year, mileage, size or weight."""
    span = low[a:b]
    money = re.search(r"₸|тг|тнг|тенге|теңге|kzt|млн|миллион|тыс|мың|\d\s*[кk]\b", span)
    after, before = low[b:b + 8], low[max(0, a - 14):a]
    if re.match(r"\s*(?:год|г\b|г\.|жыл|км|km|см|мм|кг|л\b|дюйм|гб|gb)", after) or "пробег" in before:
        return False
    if re.search(r"\d\s*[тм]\.?\s*$", span.strip()) and not re.search(r"млн|тыс", span):
        return False  # «до 3 т», «до 5 м»: tonnes and metres, not thousands and millions
    if money:
        return True
    if 1950 <= value <= 2035 and value == int(value):
        return False  # «camry до 2015»: a year
    return value >= 1000 or not re.match(r"\s*(?:по|за)\b", span)  # «кровать 160 по 200» is a size


def _cut(low: str, spans: list[tuple[int, int]]) -> str:
    for a, b in sorted(spans, reverse=True):
        low = low[:a] + " " + low[b:]
    return low


def understand(q: str) -> Understood:
    low = nlp.normalize(q or "")[:300]
    low = re.sub(r"(\d)(₸|тг|тнг|тенге|теңге|kzt)", r"\1 \2", low)  # «250000тг»
    # «iphone 13 350 000 тг»: the model number is not the first group of the price
    low = re.sub(rf"(?<![a-zа-я])((?:{_BRAND_NUM}|pro|max|plus|ultra|s)\s?\d{{1,3}})\s(?=\d{{3}}(?:\s\d{{3}})*\b)",
                 r"\1 , ", low)
    u = Understood(text=low, language=nlp.language(low), city=_city(low), condition=_condition(low),
                   category=nlp.category(low))
    spans: list[tuple[int, int]] = []
    low_from = next((m for rx in (_FROM, _FROM_KK) if (m := rx.search(low))), None)
    blank = low if low_from is None else low[:low_from.start()] + " " * (low_from.end() - low_from.start()) + low[low_from.end():]
    found = None
    for _ in range(4):  # «от 100 000 тг» is a lower bound, «до 2015» a year: blank them and look again
        found = nlp.budget_span(blank)
        if not found or _is_price(blank, *found):
            break
        blank = blank[:found[1]] + " " * (found[2] - found[1]) + blank[found[2]:]
        found = None
    if found:
        u.price_max, a, b = found
        spans.append((a, b))
    m = low_from
    if m and (m.group(2) or u.price_max or re.search(r"₸|тг|тенге|теңге", m.group())) and \
            not re.match(r"\s*(?:год|г\b|жыл|км|km)", low[m.end():m.end() + 6]):
        mult = m.group(2)
        if mult is None and found:  # «от 50 до 120 тыс»: the unit after the second number counts for both
            unit = re.search(r"(млн|миллион|тыс|мың|к|k|м|т)\.?\S*\s*$", low[found[1]:found[2]].strip())
            mult = unit.group(1) if unit else None
        value = nlp._amount(m.group(1), mult)
        if value is not None and (u.price_max is None or value <= u.price_max):
            u.price_min = value
            spans.append(m.span())
    rest = _cut(low, spans)
    rest = re.sub(r"\bб/у\b", " ", rest)
    for phrase in nlp.WHOLE_COUNTRY:
        rest = rest.replace(phrase, " ")
    anchors_words = {w for words in nlp.CATEGORY_WORDS.values() for w in words} | set(nlp.BRANDS)
    for tok in _TOKEN.findall(rest):
        if tok in FILLER or tok in nlp.STOP_WORDS and not tok.isdigit():
            u.dropped.append(tok)
        elif tok in CONDITION_WORDS or tok in UNITS or tok in nlp.MULT:
            continue  # turned into a filter, or a unit that belongs to the number next to it
        elif _is_city(tok):
            continue
        elif tok in SOFT:
            u.soft.append(tok)
        elif len(tok) < 2 or (len(tok) == 2 and not re.search(r"[a-z0-9]", tok)):
            u.dropped.append(tok)  # «в», «на», «г.»: Latin pairs like «s9» or «se» are models and stay
        elif tok not in u.terms:
            u.terms.append(tok)
            if any(tok.startswith(w) or w.startswith(tok) and len(tok) >= 4 for w in anchors_words if " " not in w):
                u.anchors.append(tok)
    if not u.terms and u.soft:  # «оригинал чёрный»: nothing else to look for, so those are the item
        u.terms, u.soft = u.soft, []
    u.terms, u.soft, u.dropped = u.terms[:8], u.soft[:6], u.dropped[:12]
    return u


def summary(u: Understood, lang: str = "ru") -> list[str]:
    """Chips for «поняли так»: what is looked for and which filters came out of the words."""
    kk = lang == "kk"
    out = []
    if u.terms:
        out.append(" ".join(u.terms))
    if u.city:
        out.append(u.city)
    if u.price_min is not None:
        out.append(f"{'бастап' if kk else 'от'} {int(u.price_min):,} ₸".replace(",", " "))
    if u.price_max is not None:
        out.append(f"{'дейін' if kk else 'до'} {int(u.price_max):,} ₸".replace(",", " "))
    if u.condition:
        out.append({"new": "жаңа" if kk else "новое", "used": "қолданылған" if kk else "б/у"}[u.condition])
    return out
