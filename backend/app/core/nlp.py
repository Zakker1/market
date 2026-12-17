"""Request parser for the bot: Russian, Kazakh and mixed speech (concept 5.1, BOT-001).

Rule-based and deterministic, so every answer can be explained and checked against the labeled set
in tests/data/nlp_cases.jsonl (run scripts/nlp_eval.py for per-field accuracy). An ML model can replace
`parse` later behind the same output, measured on the same set.

What it extracts: category, brand/model, quantity, budget (a price per item is turned into a batch budget),
city (Russian and Kazakh forms), condition, keywords, the language and which fields stayed unclear.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

KK_LETTERS = set("әғқңөұүһі")
KK_WORDS = {"сатып", "аламын", "керек", "іздеймін", "дейін", "жаңа", "мың", "теңге", "дана", "бар", "ма", "бірі",
            "данасы", "қолданылған", "арзан", "қаласы", "қаласында", "бүкіл", "қазақстан", "үшін", "және", "немесе",
            "бөлшек", "жақсы", "күйде", "шейін", "алғым", "келеді", "ұялы"}
RU_WORDS = {"куплю", "ищу", "нужен", "нужна", "нужно", "нужны", "до", "в", "за", "штук", "тысяч", "новый", "новая",
            "хочу", "купить", "бюджет", "недорого", "тенге", "городе", "или", "не", "дороже", "шт", "состоянии"}

CATEGORY_WORDS = {
    "phones": ["iphone", "айфон", "смартфон", "телефон", "galaxy", "samsung", "xiaomi", "redmi", "poco", "pixel",
               "ұялы", "смартфондар"],
    "laptops": ["ноутбук", "macbook", "макбук", "thinkpad", "laptop", "ультрабук", "lenovo", "asus", "acer",
                "zenbook", "vivobook", "ideapad"],
    "tv": ["телевизор", "теледидар", "oled", "qled", "smart tv"],
    "gaming": ["ps5", "ps4", "playstation", "плейстейшн", "приставк", "xbox", "nintendo", "switch", "геймпад"],
    "audio": ["наушник", "airpods", "колонк", "құлаққап", "jbl", "саундбар"],
    "appliances": ["микроволнов", "мультиварк", "кофемашин"],
    "furniture": ["диван", "шкаф", "стол", "кресл", "жиһаз", "кровать", "кереует", "үстел"],
    "kids": ["детск", "балалар"],
    "autoparts": ["запчаст", "аккумулятор"],
    "clothes": ["куртк", "пальто", "платье", "киім"],
    "pets": ["щен", "котен", "күшік", "мысық", "аквариум"],
    "tablets": ["планшет", "ipad", "айпад", "электронн книг", "kindle"],
    "wearables": ["смарт-час", "умные часы", "apple watch", "фитнес-браслет", "ақылды сағат"],
    "monitors": ["монитор", "клавиатур", "мышк", "принтер", "роутер"],
    "photo": ["фотоаппарат", "объектив", "gopro", "дрон", "квадрокоптер"],
    "fridges": ["холодильник", "тоңазытқыш", "морозильник"],
    "washers": ["стиральн", "посудомоечн", "кір жуғыш"],
    "vacuums": ["пылесос", "шаңсорғыш"],
    "climate": ["кондиционер", "обогреватель", "увлажнител"],
    "cars": ["автомобил", "toyota", "camry", "камри", "hyundai", "lada", "лада", "седан", "кроссовер", "көлік"],
    "moto": ["мотоцикл", "скутер", "мопед", "квадроцикл"],
    "tires": ["шин", "резин", "диски", "дискі", "покрышк"],
    "apartments": ["квартир", "пәтер", "однушк", "двушк"],
    "houses": ["дом ", "дача", "саяжай", "коттедж"],
    "land": ["участок", "соток", "жер учаск"],
    "tools": ["дрель", "шуруповерт", "шуруповёрт", "перфоратор", "болгарк"],
    "bikes": ["велосипед", "самокат", "велик"],
    "fitness": ["тренажер", "тренажёр", "гантел", "беговая дорожка"],
    "books": ["книг", "кітап", "учебник"],
    "music": ["гитар", "домбыр", "синтезатор", "пианино"],
    "shoes": ["кроссовк", "ботинк", "туфл", "сапог", "аяқ киім"],
    "strollers": ["коляск", "автокресл", "арба"],
    "toys": ["игрушк", "lego", "лего", "ойыншық"],
}

BRANDS = ["iphone", "samsung galaxy", "galaxy", "samsung", "xiaomi", "redmi", "poco", "pixel", "macbook",
          "thinkpad", "lenovo", "asus", "acer", "dell", "hp", "huawei", "honor", "playstation", "ps5", "ps4", "xbox",
          "nintendo switch", "airpods", "jbl", "lg", "sony", "bosch", "dyson"]
DISPLAY = {"iphone": "iPhone", "ps5": "PS5", "ps4": "PS4", "hp": "HP", "lg": "LG", "jbl": "JBL", "macbook": "MacBook",
           "thinkpad": "ThinkPad", "airpods": "AirPods", "playstation": "PlayStation"}
MODEL_TAIL = re.compile(r"^(?:\d{1,4}[a-z]{0,3}|[a-z]\d{1,3}[a-z]?|pro|max|plus|ultra|mini|air|lite|fe|se|slim|"
                        r"m\d|x\d|t\d{2,3}|e\d{2,3})$")

CITIES = {  # stem → city; Kazakh forms and the old name of the capital included
    "алмат": "Алматы", "астан": "Астана", "нур-султан": "Астана", "нұр-сұлтан": "Астана", "шымкент": "Шымкент",
    "караганд": "Караганда", "қарағанды": "Караганда", "актоб": "Актобе", "ақтөбе": "Актобе", "атырау": "Атырау",
    "павлодар": "Павлодар", "усть-кам": "Усть-Каменогорск", "өскемен": "Усть-Каменогорск",
    "оскемен": "Усть-Каменогорск", "костана": "Костанай", "қостанай": "Костанай", "тараз": "Тараз",
    "актау": "Актау", "ақтау": "Актау", "уральск": "Уральск", "семей": "Семей", "семипалат": "Семей",
    "кызылорд": "Кызылорда", "қызылорда": "Кызылорда", "петропавл": "Петропавловск", "туркестан": "Туркестан",
    "түркістан": "Туркестан", "талдыкорган": "Талдыкорган", "талдықорған": "Талдыкорган", "кокшетау": "Кокшетау",
    "көкшетау": "Кокшетау", "экибастуз": "Экибастуз", "екібастұз": "Экибастуз", "жезказган": "Жезказган",
    "жезқазған": "Жезказган",
}
WHOLE_COUNTRY = ("весь казахстан", "всему казахстану", "по казахстану", "бүкіл қазақстан", "қазақстан бойынша")

NUMBER_WORDS = {"один": 1, "одну": 1, "два": 2, "две": 2, "пару": 2, "три": 3, "четыре": 4, "пять": 5, "шесть": 6,
                "семь": 7, "восемь": 8, "девять": 9, "десять": 10, "бір": 1, "екі": 2, "үш": 3, "төрт": 4, "бес": 5,
                "алты": 6, "жеті": 7, "сегіз": 8, "тоғыз": 9, "он": 10}
UNIT_WORDS = r"(?:шт|штук|штуки|штука|дана|единиц|ед|pcs|комплект|комплекта)"
COUNT_NOUNS = r"(?:ноутбук|телефон|смартфон|айфон|iphone|телевизор|теледидар|наушник|колонк|приставк|шин|диск|кресл|" \
              r"стул|стол|монитор|планшет|macbook|макбук|thinkpad|samsung|xiaomi|ps5|playstation)"
MULT = {"млн": 1_000_000, "миллион": 1_000_000, "миллиона": 1_000_000, "миллионов": 1_000_000, "м": 1_000_000,
        "тыс": 1_000, "тысяч": 1_000, "тысячи": 1_000, "мың": 1_000, "к": 1_000, "k": 1_000, "т": 1_000}
NUM = r"(\d+(?:[   ]\d{3})*(?:[.,]\d+)?)"
MULT_RE = r"\s*(млн|миллион(?:а|ов)?|тыс(?:яч[и]?)?|мың|к|k|м|т)?\.?(?:ға|ге|қа|ке|нан|нен)?(?![a-zа-яәғқңөұүһі])"
CURRENCY = r"\s*(?:₸|тг|тнг|тенге|теңге|kzt)?"
PER_ITEM = re.compile(r"(за\s+(?:штуку|шт|единицу|1\s*шт)|бірі|данасы|әрқайсысы|per\s+item|/\s*шт)")

STOP_WORDS = {
    "куплю", "ищу", "нужен", "нужна", "нужно", "нужны", "хочу", "купить", "до", "за", "в", "во", "на", "и", "или",
    "с", "для", "от", "штук", "шт", "тенге", "тг", "млн", "тыс", "сатып", "аламын", "керек", "іздеймін", "дейін",
    "бюджет", "можно", "хорошем", "состоянии", "городе", "по", "казахстану", "всему", "весь", "не", "дороже",
    "недорого", "новый", "новая", "новое", "новые", "бу", "мың", "теңге", "дана", "жаңа", "бүкіл", "қазақстан",
    "қаласында", "алғым", "келеді", "күйде", "жақсы", "максимум", "штуку", "бірі", "данасы", "арзан", "шейін",
    "бар", "ма", "кто", "продаст", "продает", "срочно", "қолданылған", "только", "тек", "pcs", "kzt", "мне",
}


@dataclass
class Parsed:
    category: str | None = None
    model: str | None = None
    quantity: int = 1
    budget_max: Decimal | None = None
    per_item: bool = False
    city: str | None = None
    condition: str | None = None  # new | used
    keywords: list[str] = field(default_factory=list)
    language: str = "ru"  # ru | kk | mixed
    unclear: list[str] = field(default_factory=list)


def normalize(text: str) -> str:
    low = text.lower().replace("ё", "е").replace(" ", " ").replace(" ", " ")
    return re.sub(r"\s+", " ", low).strip()


def language(low: str) -> str:
    tokens = set(re.findall(r"[a-zа-яәғқңөұүһі]+", low))
    kk = bool(KK_LETTERS & set(low)) or bool(tokens & KK_WORDS)
    ru = bool(tokens & RU_WORDS)
    return "mixed" if kk and ru else "kk" if kk else "ru"


def _amount(num: str, mult: str | None) -> Decimal | None:
    try:
        value = Decimal(re.sub(r"[   ]", "", num).replace(",", "."))
    except InvalidOperation:
        return None
    value *= MULT.get(mult or "", 1)
    return value if value >= 100 else None  # "до 5" is not a budget


def budget(low: str) -> Decimal | None:
    found = budget_span(low)
    return found[0] if found else None


def budget_span(low: str) -> tuple[Decimal, int, int] | None:
    """The budget and where it stands in the text, so the search can cut it out of the words to match."""
    patterns = [
        rf"(?:до|по|бюджет(?:ом)?|за|не дороже|максимум|макс|в пределах|дейін|шейін|в районе|около)\s*{NUM}{MULT_RE}",
        rf"{NUM}{MULT_RE}{CURRENCY}\s*(?:-?(?:ке|ға|ге|қа)\s*)?(?:дейін|шейін)",
        rf"{NUM}{MULT_RE}\s*(?:₸|тг|тнг|тенге|теңге|kzt)",
        rf"{NUM}\s*(млн|миллион(?:а|ов)?|тыс(?:яч[и]?)?|мың)(?:ға|ге|нан)?(?![a-zа-яәғқңөұүһі])",
    ]
    for p in patterns:
        for m in re.finditer(p, low):
            value = _amount(m.group(1), m.group(2))
            if value is not None:
                return value, m.start(), m.end()
    return None


def quantity(low: str) -> int:
    m = re.search(rf"(\d{{1,5}})\s*{UNIT_WORDS}(?![a-zа-яәғқңөұүһі])", low)
    m = m or re.search(rf"(?<![\d.,])(\d{{1,5}})\s+(?:[а-я]+(?:ых|их|ый|ой|ая|ые|ие)\s+)?{COUNT_NOUNS}", low)
    if m:
        return max(1, int(m.group(1)))
    words = "|".join(NUMBER_WORDS)
    m = re.search(rf"\b({words})\s+(?:{UNIT_WORDS}|{COUNT_NOUNS})", low)
    return NUMBER_WORDS[m.group(1)] if m else 1


def model(low: str) -> str | None:
    found = [(m.start(), -len(brand), brand, m) for brand in BRANDS
             if (m := re.search(rf"(?<![a-z]){re.escape(brand)}(?![a-z])", low))]
    for _, _, brand, m in sorted(found, key=lambda t: t[:2])[:1]:  # the brand named first wins
        tail = []
        for tok in low[m.end():].split()[:3]:
            tok = tok.strip(",.;")
            if MODEL_TAIL.match(tok) and not re.fullmatch(r"\d{4,}", tok):
                tail.append(tok)
            else:
                break
        words = [DISPLAY.get(w, w.capitalize()) for w in brand.split()]
        words += [t.upper() if re.fullmatch(r"[a-z]\d+[a-z]?|m\d|x\d", t) else t.capitalize() for t in tail]
        return " ".join(words)
    return None


def city(low: str) -> str | None:
    if any(w in low for w in WHOLE_COUNTRY):
        return None
    for stem, name in CITIES.items():
        if re.search(rf"(?<![а-яәғқңөұүһі]){re.escape(stem)}", low):
            return name
    return None


def condition(low: str) -> str | None:
    if re.search(r"\bб/у\b|\bбу\b|\bбывш|\bподержан|қолданылған|\bused\b", low):
        return "used"
    if re.search(r"\bнов(?:ый|ая|ое|ые|ую|ого)\b|\bжаңа\b|\bзапечатан|\bв упаковке\b|\bnew\b", low):
        return "new"
    return None


BRAND_HINTS = {"galaxy", "samsung", "xiaomi", "redmi", "poco", "pixel", "lenovo", "asus", "acer", "jbl"}


def category(low: str) -> str | None:
    """The first named thing wins; a brand only decides when no product noun is named ("Samsung телевизор")."""
    best: tuple[int, int, str] | None = None
    for slug, words in CATEGORY_WORDS.items():
        for w in words:
            m = re.search(rf"(?<![a-zа-яәғқңөұүһі]){re.escape(w)}", low)
            if m:
                key = (1 if w in BRAND_HINTS else 0, m.start(), slug)
                best = min(best, key) if best else key
    return best[2] if best else None


def keywords(low: str) -> list[str]:
    tokens = re.findall(r"[a-zа-яәғқңөұүһі0-9]+", low)
    out: list[str] = []
    for t in tokens:
        if (t in STOP_WORDS or t.isdigit() or len(t) <= 2 or t in MULT or t in NUMBER_WORDS
                or any(t.startswith(s[:5]) for s in CITIES) or t in out):
            continue
        out.append(t)
    return out[:6]


def parse(text: str) -> Parsed:
    low = normalize(text)
    p = Parsed(category=category(low), model=model(low), quantity=quantity(low), budget_max=budget(low),
               city=city(low), condition=condition(low), keywords=keywords(low), language=language(low))
    if p.budget_max is not None and PER_ITEM.search(low) and p.quantity > 1:
        p.per_item = True
        p.budget_max *= p.quantity  # the matcher compares the batch total
    p.unclear = [name for name, value in (("category", p.category), ("budget", p.budget_max)) if value is None]
    return p
