"""«Описание по фото»: a draft title, category and description made from the first photo when posting.

Two ways, and the page says which one made the draft:
- `ai`: when SAUDA_VISION_API_KEY is set, a vision model (Anthropic Messages API) looks at the photo. The photo is
  re-encoded first (core/media.process), so EXIF and phone GPS never leave the server;
- `local`: no key, no outside service. Listings with similar-looking photos (perceptual hash, the same as the photo
  search) suggest the category, brand and model; Pillow gives the main colour; the category's characteristics give
  the lines to fill in.
The seller always sees the draft in the form and can change everything; nothing is published by itself.
"""
from __future__ import annotations

import base64
import io
import json
import logging
from collections import Counter

from PIL import Image
from pydantic import BaseModel, Field

from . import i18n, media, repo
from .config import settings

log = logging.getLogger("sauda.describe")

SIMILAR_MIN = 80  # % of the photo search's similarity; below it the match says nothing about the item

COLOURS = [  # (name ru, name kk, rgb)
    ("чёрный", "қара", (25, 25, 25)), ("белый", "ақ", (235, 235, 235)), ("серый", "сұр", (128, 128, 128)),
    ("серебристый", "күміс түсті", (192, 192, 200)), ("красный", "қызыл", (200, 30, 40)),
    ("бордовый", "қошқыл қызыл", (110, 20, 35)), ("оранжевый", "қызғылт сары", (240, 130, 30)),
    ("жёлтый", "сары", (235, 205, 40)), ("зелёный", "жасыл", (40, 150, 70)), ("голубой", "көгілдір", (110, 180, 230)),
    ("синий", "көк", (30, 70, 170)), ("фиолетовый", "күлгін", (120, 60, 160)), ("розовый", "қызғылт", (235, 140, 180)),
    ("коричневый", "қоңыр", (120, 75, 40)), ("бежевый", "құба", (215, 195, 160)),
]


class Draft(BaseModel):
    title: str = ""
    description: str = ""
    category: str | None = None
    attributes: dict[str, str] = Field(default_factory=dict)
    colour: str | None = None
    price_hint: int | None = None  # median price of the similar listings, only as a hint
    source: str = "local"  # local | ai
    similar: list[str] = Field(default_factory=list)  # ids of the listings the draft leaned on


def main_colour(data: bytes) -> str | None:
    """The most common colour of the central part, by the nearest name; None for a picture with no clear colour."""
    try:
        with Image.open(io.BytesIO(data)) as img:
            img = img.convert("RGB")
            w, h = img.size
            img = img.crop((w // 5, h // 5, w - w // 5, h - h // 5)).resize((48, 48))
            pixels = list(img.getdata())
    except Exception:  # noqa: BLE001 - not a picture: the caller has already checked it
        return None
    kk = i18n.current() == "kk"

    def nearest(p):
        return min(COLOURS, key=lambda c: sum((a - b) ** 2 for a, b in zip(p, c[2], strict=True)))

    votes = Counter(nearest(p)[0] for p in pixels)
    name, n = votes.most_common(1)[0]
    if n < len(pixels) * 0.3:
        return None
    entry = next(c for c in COLOURS if c[0] == name)
    return entry[1] if kk else entry[0]


def _lines(category: str | None, attrs: dict[str, str], colour: str | None) -> list[str]:
    kk = i18n.current() == "kk"
    out = []
    cat = repo.category_by_slug(category) if category else None
    names = [a for p in repo.category_path(category) for a in p.attributes] if cat else []
    for a in names[:6]:
        out.append(f"{a}: {attrs.get(a, '…')}")
    if colour and not any(a.lower() in ("цвет", "түсі") for a in names):
        out.append(("Түсі" if kk else "Цвет") + f": {colour}")
    out += (["Жағдайы: …", "Жиынтығы: …", "Неге сатылады: …"] if kk
            else ["Состояние: …", "Комплектация: …", "Причина продажи: …"])
    return out


def local_draft(data: bytes) -> Draft:
    from ..modules.search import by_photo  # the photo search's index; imported here to avoid a cycle

    try:
        matches = [(x, s) for x, s in by_photo(data, limit=8) if s >= SIMILAR_MIN]
    except Exception:  # noqa: BLE001 - HTTPException for a bad picture: the caller checked it already
        matches = []
    colour = main_colour(data)
    category = title = None
    attrs: dict[str, str] = {}
    if matches:
        category = Counter(x.category for x, _ in matches).most_common(1)[0][0]
        same = [x for x, _ in matches if x.category == category]
        for key in ("Бренд", "Марка", "Модель", "Память"):
            vals = Counter(x.attributes[key] for x in same if x.attributes.get(key))
            if vals:
                attrs[key] = vals.most_common(1)[0][0]
        title = " ".join(attrs[k] for k in ("Бренд", "Марка", "Модель", "Память") if k in attrs) or same[0].title
    prices = sorted(int(x.price) for x, _ in matches if x.price > 0)
    lines = _lines(category, attrs, colour)
    return Draft(title=(title or "")[:120], description="\n".join(lines), category=category, attributes=attrs,
                 colour=colour, price_hint=prices[len(prices) // 2] if prices else None, source="local",
                 similar=[x.id for x, _ in matches[:5]])


PROMPT = """Ты помогаешь продавцу на сайте объявлений в Казахстане. По фото составь черновик объявления.
Ответь только JSON без пояснений: {{"title": "...", "category": "slug", "attributes": {{"Бренд": "..."}},
"description": "..."}}.
- title: до 70 символов, что это за вещь: бренд, модель, главное свойство. Без восклицаний и слов «срочно», «торг».
- category: один slug из списка ниже, самый точный; если не уверен, null.
- attributes: только то, что видно на фото или написано на самой вещи.
- description: 3-6 коротких строк на языке «{lang}»: что видно на фото (цвет, состояние, комплектация).
  То, чего по фото не узнать, оставь строкой с «…», например «Год покупки: …». Не придумывай факты.
Категории (slug: название): {cats}"""


def _vision(data: bytes) -> Draft | None:
    try:
        import anthropic  # optional: installed only where the operator turned the feature on
    except ImportError:
        log.warning("vision_api_key is set but the anthropic package is not installed")
        return None
    full, _thumb = media.process(data)  # WebP without EXIF: no GPS leaves the server
    cats = "; ".join(f"{c.slug}: {c.name}" for c in repo.categories() if c.parent)
    lang = "казахский" if i18n.current() == "kk" else "русский"
    try:
        client = anthropic.Anthropic(api_key=settings.vision_api_key, timeout=30.0, max_retries=1)
        resp = client.beta.messages.create(
            model=settings.vision_model, max_tokens=2000,
            betas=["server-side-fallback-2026-07-01"], fallbacks="default",
            output_config={"effort": "low"},
            messages=[{"role": "user", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": "image/webp",
                                             "data": base64.standard_b64encode(full).decode()}},
                {"type": "text", "text": PROMPT.format(lang=lang, cats=cats)},
            ]}],
        )
    except anthropic.APIStatusError as exc:
        log.warning("vision request failed: %s %s", exc.status_code, getattr(exc, "message", ""))
        return None
    except anthropic.APIConnectionError:
        log.warning("vision service unreachable")
        return None
    except Exception:
        log.exception("vision request could not be made")
        return None
    if resp.stop_reason == "refusal":
        return None
    text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text").strip()
    start, end = text.find("{"), text.rfind("}")
    try:
        raw = json.loads(text[start:end + 1]) if start >= 0 else {}
    except json.JSONDecodeError:
        return None
    if not isinstance(raw, dict):
        return None
    cat = raw.get("category") if isinstance(raw.get("category"), str) else None
    attrs = raw.get("attributes") if isinstance(raw.get("attributes"), dict) else {}
    return Draft(
        title=str(raw.get("title") or "")[:120],
        description=str(raw.get("description") or "")[:2000],
        category=cat if cat and repo.category_by_slug(cat) else None,
        attributes={str(k)[:40]: str(v)[:80] for k, v in list(attrs.items())[:8] if v},
        colour=main_colour(data), source="ai",
    )


def draft_from_photo(data: bytes) -> Draft:
    """Raises media.PhotoError for a file that is not a picture."""
    media.process(data)  # the same checks as a listing photo (format, size, decompression bombs)
    if settings.vision_api_key:
        made = _vision(data)
        if made is not None and (made.title or made.description):
            return made
    return local_draft(data)
