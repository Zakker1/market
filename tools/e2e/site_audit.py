"""Full site audit with Playwright: every link, every page type, every screen width, both languages, both themes.

What it checks (a problem fails the run):
  links      every internal link a guest and a signed-in user can reach answers 200, catalog links open the category
             they name;
  layout     no sideways scroll, nothing sticks out of the screen, no text cut off without «…», no two buttons or
             links on top of each other, cards in one row have price / title / city on the same line;
  health     no JavaScript errors, no failed requests to the site, no broken images.
Screens of every page (1440 and 390 px) go to the output folder for a visual review.

Usage (the site must be running, see README):
    backend\\.venv\\Scripts\\python tools\\e2e\\site_audit.py [base_url] [out_dir]
Default base_url http://localhost:8011, out_dir dist/audit. Python Playwright: pip install playwright;
in the cloud container set SAUDA_CHROME=/opt/pw-browsers/chromium.
"""
from __future__ import annotations

import collections
import html
import json
import os
import random
import re
import sys
import urllib.parse
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8011").rstrip("/")
OUT = Path(sys.argv[2] if len(sys.argv) > 2 else Path(__file__).resolve().parents[2] / "dist" / "audit")
WIDTHS = [320, 390, 768, 1024, 1440, 1920]
CRAWL_LIMIT = int(os.environ.get("SAUDA_AUDIT_PAGES", "700"))
PLACE = re.compile(r"^/(?!(?:listing|user|legal|chats|order|tasks|lang|pay|static|media)/)[a-z-]+/[a-z-]+(?:/[a-z0-9-]+){0,2}$")
SKIP = re.compile(r"^/(lang/|logout|static/|admin|moderation|staff|api/|media/|speculation)|/(delete|export|qr\.png)")

RU_UI: dict[str, set[str]] = {}
# Texts that are the same in both languages (names, brands)
KK_SAME = {"Sauda", "Telegram", "Email", "SMS", "Push", "Kaspi", "eGov", "PS5", "iPhone", "Аккаунт", "Алматы", "Астана", "Атырау", "Павлодар", "Тараз", "Шымкент", "Актау", "Кокшетау"}
_KK = json.loads((Path(__file__).resolve().parents[2] / "backend/app/i18n/kk.json").read_text(encoding="utf-8"))
KK_SAME |= {k for k, v in _KK.items() if k == v}  # words spelled the same in Kazakh: Каталог, Профиль, Сервис

# Runs inside the page: the layout checks. Returns a list of [kind, detail].
LAYOUT_JS = r"""
() => {
  const out = [], vw = document.documentElement.clientWidth;
  const sw = document.documentElement.scrollWidth;
  if (sw > vw + 1) out.push(["sideways-scroll", `page is ${sw}px wide on a ${vw}px screen`]);
  const visible = e => { const r = e.getBoundingClientRect(); if (r.width <= 2 || r.height <= 2) return false;
    if (e.checkVisibility && !e.checkVisibility({ opacityProperty: true, visibilityProperty: true, contentVisibilityAuto: true })) return false;
    return !e.closest(".sr,[hidden],[aria-hidden=true],details:not([open]) > :not(summary)"); };
  const label = e => (e.getAttribute("aria-label") || e.textContent || e.className || e.tagName).toString().trim().replace(/\s+/g, " ").slice(0, 50);
  const inScroller = e => { for (let p = e.parentElement; p && p !== document.body; p = p.parentElement) {
      const o = getComputedStyle(p).overflowX; if (o === "auto" || o === "scroll" || o === "hidden" || o === "clip") return true; } return false; };
  const fixedish = e => { for (let p = e; p && p !== document.body; p = p.parentElement) {
      const pos = getComputedStyle(p).position; if (pos === "fixed" || pos === "sticky") return true; } return false; };
  // 1. sticks out of the screen
  document.querySelectorAll("main *, header *, footer *").forEach(e => {
    if (!visible(e) || inScroller(e)) return;
    const r = e.getBoundingClientRect();
    if (r.right > vw + 2 || r.left < -2) out.push(["off-screen", `${e.tagName.toLowerCase()}.${(e.className.baseVal ?? e.className).toString().split(" ")[0]} «${label(e)}» x=${Math.round(r.left)}..${Math.round(r.right)}`]);
  });
  // 2. text cut off without an ellipsis
  document.querySelectorAll("main *, header *, footer *").forEach(e => {
    if (!visible(e) || e.children.length > 3) return;
    if (![...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim())) return;
    const cs = getComputedStyle(e);
    // an ellipsis only works on a block box: on a flex or grid box the text is cut hard, so that still counts
    if ((cs.textOverflow === "ellipsis" && !/flex|grid/.test(cs.display)) || cs.webkitLineClamp !== "none" || e.matches("input,select,textarea,option")) return;
    if (e.scrollWidth > e.clientWidth + 2 && (cs.overflowX === "hidden" || cs.overflowX === "clip"))
      out.push(["text-cut", `«${label(e)}» needs ${e.scrollWidth}px, has ${e.clientWidth}px`]);
    if (e.scrollHeight > e.clientHeight + 3 && (cs.overflowY === "hidden" || cs.overflowY === "clip") && cs.display !== "-webkit-box"
        && cs.flexWrap !== "wrap")  // a one-line wrapping row that hides what does not fit (old price) is on purpose
      out.push(["text-cut", `«${label(e)}» needs ${e.scrollHeight}px of height, has ${e.clientHeight}px`]);
  });
  // 3. a button or link covered by something else (a real click would hit the other element);
  //    floating bars (fixed / sticky) cover content on purpose while scrolling, so they are not counted
  const hits = [...document.querySelectorAll("a[href], button, input:not([type=hidden]), select, textarea, summary")]
    .filter(e => visible(e) && !fixedish(e));
  const vh = innerHeight, H = document.documentElement.scrollHeight;
  for (let y = 0; y < H; y += vh - 100) {
    scrollTo(0, y);
    for (const e of hits) {
      const r = e.getBoundingClientRect();
      const pts = [[r.left + r.width / 2, r.top + r.height / 2], [r.left + 6, r.top + r.height / 2], [r.right - 6, r.top + r.height / 2]];
      for (const [x, yy] of pts) {
        if (yy < 0 || yy > vh || x < 0 || x > vw) continue;
        const top = document.elementFromPoint(x, yy);
        if (!top || e.contains(top) || top.contains(e) || (top.closest("label") && top.closest("label").control === e)) continue;
        if (fixedish(top)) continue;
        if (getComputedStyle(top).pointerEvents === "none") continue;
        out.push(["covered", `«${label(e)}» is under «${label(top)}»`]); break;
      }
    }
  }
  scrollTo(0, 0);
  // 4. cards in one row: price, title and place on the same line
  const groups = new Map();
  document.querySelectorAll(".card, .fc").forEach(c => { if (!visible(c)) return; const t = Math.round(c.getBoundingClientRect().top);
    const g = groups.get(c.parentElement) || {}; (g[t] = g[t] || []).push(c); groups.set(c.parentElement, g); });
  groups.forEach(rows => Object.values(rows).forEach(r => { if (r.length < 2) return;
    for (const s of [".card__price,.fc__price", ".card__title,.fc__title", ".card__meta,.fc__meta"]) {
      const ys = [...new Set(r.map(c => c.querySelector(s)).filter(Boolean).map(e => Math.round(e.getBoundingClientRect().top)))];
      if (ys.length > 1 && Math.max(...ys) - Math.min(...ys) > 2) out.push(["uneven-row", `${s.split(",")[0]} at ${ys.join(", ")}px in one row`]);
    }}));
  // 5. interface texts (for the Kazakh check: the same text on the Russian page means it is not translated)
  const ui = [...document.querySelectorAll("th, label, button, legend, summary, h2, h3, .btn, nav a, .chip, .foot__h, .pill")]
    .filter(visible).map(e => e.textContent.trim().replace(/\s+/g, " ")).filter(t => /[а-яё]{3}/i.test(t) && t.length < 80);
  out.push(["__ui__", JSON.stringify([...new Set(ui)])]);
  // 6. broken images
  document.querySelectorAll("img").forEach(i => { if (i.complete && i.naturalWidth === 0 && visible(i)) out.push(["broken-image", i.currentSrc || i.src]); });
  // 7. boxes stuck together: a card or panel touching the block above it in the normal page flow
  //    (flex and grid parents set their own gap, so they are left out)
  document.querySelectorAll("main .panel, main .empty, main .card, main .note, main table").forEach(e => {
    if (!visible(e)) return;
    const par = e.parentElement, pd = getComputedStyle(par).display;
    if (/flex|grid/.test(pd)) return;
    let prev = e.previousElementSibling;
    while (prev && (!visible(prev) || /absolute|fixed/.test(getComputedStyle(prev).position))) prev = prev.previousElementSibling;
    if (!prev) return;
    const gap = e.getBoundingClientRect().top - prev.getBoundingClientRect().bottom;
    if (gap >= 0 && gap < 8) out.push(["stuck-together", `«${label(e)}» is ${Math.round(gap)}px under «${label(prev)}»`]);
  });
  // 8. short page: the footer must reach the bottom of the window, no strip of page background below it
  const foot = document.querySelector(".foot");
  if (foot && visible(foot) && document.documentElement.scrollHeight <= innerHeight + 1) {
    const fb = foot.getBoundingClientRect().bottom;
    if (fb < innerHeight - 2) out.push(["footer-floats", `footer ends at ${Math.round(fb)}px of ${innerHeight}px`]);
  }
  return out;
}
"""


def login(page) -> None:
    page.goto(f"{BASE}/login?next=/")
    page.locator("input[name=phone]").first.fill(f"70177{random.randint(10000, 99999)}")
    page.get_by_role("button", name=re.compile("Получить код|Код алу")).click()
    code = re.search(r"(?:код|кодыңыз)\D{0,12}(\d{4,6})", page.locator("main").inner_text(), re.IGNORECASE).group(1)
    page.locator("input[name=code]").fill(code)
    if page.locator("input[type=checkbox]").count():
        page.locator("input[type=checkbox]").first.check()
    page.get_by_role("button", name=re.compile("Войти|Кіру")).last.click()
    page.wait_for_load_state("networkidle")


def crawl(ctx, who: str, problems: list) -> list[str]:
    """Follow every internal link; return one example URL per page type."""
    req = ctx.request
    seen, kinds = set(), {}
    queue = collections.deque([("/", "/", "")])
    names = {}
    while queue and len(seen) < CRAWL_LIMIT:
        url, src, text = queue.popleft()
        if url in seen:
            continue
        seen.add(url)
        r = req.get(BASE + url, max_redirects=5)
        if r.status >= 400:
            problems.append({"kind": "broken-link", "who": who, "url": url, "from": src, "text": text, "detail": f"HTTP {r.status}"})
            continue
        if "text/html" not in r.headers.get("content-type", ""):
            continue
        body = r.text()
        path = urllib.parse.urlsplit(url).path
        kind = re.sub(r"/[A-Za-z0-9-]{8,}", "/<id>", path)
        if kind == "/catalog" and "category=" in url:
            kind = "/catalog?category"
        place = PLACE.match(path)  # /almaty/phones/apple: a catalog page in words (ADR-0026)
        if place:
            kind = "/<place>" + "/<name>" * (path.count("/") - 1)
        kinds.setdefault(kind, url)
        if path == "/catalog" or (place and path.count("/") == 2):
            qs = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
            slug = path.split("/")[2] if place else (qs.get("category") or [""])[0]
            h1 = re.search(r"<h1[^>]*>(.*?)</h1>", body, re.DOTALL)
            h1 = html.unescape(re.sub(r"<[^>]+>", "", h1.group(1))).strip() if h1 else ""
            if slug and names.get(slug) and names[slug] not in h1:
                problems.append({"kind": "wrong-page", "who": who, "url": url, "from": src, "text": text,
                                 "detail": f"category link opened «{h1}», expected «{names[slug]}»"})
        for m in re.finditer(r'<a\b[^>]*href="(/[^"#]*)"[^>]*>(.*?)</a>', body, re.DOTALL):
            href = html.unescape(m.group(1))
            label = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", m.group(2))).split())[:40]
            if SKIP.search(href):
                continue
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(href).query)
            if href.startswith("/catalog?") and set(q) - {"category", "direction", "city", "q"}:
                continue  # filter and sort variants: the same page type, already covered
            if href not in seen:
                queue.append((href, url, label))
        # learn category names from the catalog's own category chips, for the «wrong page» check
        for slug, name in re.findall(r'href="/(?:catalog\?category=|[a-z-]+/)([a-z-]+)[^"]*"[^>]*>(?:<span[^>]*>.*?</span>)?<span class="catchip__name">([^<]+)<', body, re.DOTALL):
            names[slug] = html.unescape(name).strip()
    print(f"  {who}: {len(seen)} links followed, {len(kinds)} page types")
    return list(kinds.values())


def audit_pages(browser, state, pages: list[str], problems: list) -> None:
    shots = OUT / "screens"
    shots.mkdir(parents=True, exist_ok=True)
    runs = [(w, lang, "light") for w in WIDTHS for lang in ("ru", "kk")] + [(w, "ru", "dark") for w in (390, 1440)]
    for w, lang, theme in runs:
        ctx = browser.new_context(viewport={"width": w, "height": 900 if w > 600 else 844}, storage_state=state,
                                  color_scheme=theme, locale="kk-KZ" if lang == "kk" else "ru-RU")
        ctx.add_cookies([{"name": "lang", "value": lang, "url": BASE}])
        page = ctx.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e, errors=errors: errors.append(f"JS error: {e}"))
        page.on("console", lambda m, errors=errors: errors.append(f"console: {m.text}") if m.type == "error" else None)
        page.on("response", lambda r, errors=errors: errors.append(f"HTTP {r.status} {r.url}") if r.status >= 400 and r.url.startswith(BASE) else None)
        for url in pages:
            errors.clear()
            sep = "&" if "?" in url else "?"
            try:
                page.goto(f"{BASE}{url}{sep}hl={lang}" if lang == "kk" else BASE + url, wait_until="networkidle", timeout=30000)
            except Exception as e:  # noqa: BLE001
                problems.append({"kind": "load", "url": url, "width": w, "lang": lang, "theme": theme, "detail": str(e)[:200]})
                continue
            if theme == "dark":
                page.evaluate("document.documentElement.dataset.theme = 'dark'")
            page.add_style_tag(content=".reveal,.rise{transition:none!important;animation:none!important;opacity:1!important;transform:none!important}*{content-visibility:visible!important}")
            page.wait_for_timeout(300)
            for kind, detail in page.evaluate(LAYOUT_JS):
                if kind == "__ui__":
                    texts = set(json.loads(detail))
                    if lang == "ru" and theme == "light":
                        RU_UI.setdefault(url, set()).update(texts)
                    elif lang == "kk":
                        for t in sorted(texts & RU_UI.get(url, set())):
                            if t not in KK_SAME and re.sub(r"^\d+\.\s*|\s*\d+$", "", t) not in KK_SAME:
                                problems.append({"kind": "not-translated", "url": url, "width": w, "lang": lang, "theme": theme, "detail": t})
                    continue
                problems.append({"kind": kind, "url": url, "width": w, "lang": lang, "theme": theme, "detail": detail})
            for e in dict.fromkeys(errors):
                if "favicon" in e or "Failed to load resource" in e:
                    continue
                problems.append({"kind": "health", "url": url, "width": w, "lang": lang, "theme": theme, "detail": e[:300]})
            if lang == "ru" and w in (390, 1440):
                name = re.sub(r"[^a-z0-9]+", "_", url.lower()).strip("_") or "home"
                page.screenshot(path=str(shots / f"{name}-{w}-{theme}.jpg"), type="jpeg", quality=70, full_page=True)
        ctx.close()


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    problems: list[dict] = []
    with sync_playwright() as p:
        exe = os.environ.get("SAUDA_CHROME")
        browser = p.chromium.launch(**({"executable_path": exe} if exe else {}))
        guest = browser.new_context()
        print("Links:")
        pages = crawl(guest, "guest", problems)
        user = browser.new_context()
        login(user.new_page())
        pages += [u for u in crawl(user, "signed in", problems) if u not in pages]
        state = user.storage_state()
        pages = sorted(set(pages))
        print(f"Layout and health: {len(pages)} page types x {len(WIDTHS)} widths x ru/kk + dark theme")
        audit_pages(browser, state, pages, problems)
        browser.close()
    seen, uniq = set(), []
    for pr in problems:  # one line per problem, not one per width
        key = (pr["kind"], pr["url"], pr["detail"])
        if key not in seen:
            seen.add(key)
            uniq.append(pr)
    (OUT / "audit.json").write_text(json.dumps(uniq, ensure_ascii=False, indent=1), encoding="utf-8")
    by = collections.Counter(p["kind"] for p in uniq)
    print(f"{len(uniq)} problems: " + (", ".join(f"{k} {v}" for k, v in by.most_common()) or "none"))
    for pr in uniq[:60]:
        print(f"  [{pr['kind']}] {pr['url']} {pr.get('width', '')} {pr.get('lang', '')} {pr.get('theme', '')}: {pr['detail']}")
    print(f"Report: {OUT / 'audit.json'}, screens: {OUT / 'screens'}")
    return 1 if uniq else 0


if __name__ == "__main__":
    sys.exit(main())
