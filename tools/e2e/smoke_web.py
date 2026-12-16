"""Smoke test of the website in a real browser (skill webapp-testing).

Opens every public page on desktop and phone width, in Russian and Kazakh, and reports console errors,
failed requests (4xx/5xx), broken images, horizontal scroll and images without alt text.

    backend\\.venv\\Scripts\\python tools\\e2e\\smoke_web.py http://127.0.0.1:8011
"""
import os
import sys

from playwright.sync_api import sync_playwright

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8011").rstrip("/")
PAGES = ["/", "/catalog", "/catalog?q=iphone", "/bot", "/photo-search", "/login", "/help", "/legal/terms",
         "/security", "/compare", "/feedback", "/offline", "/no-such-page"]
VIEWPORTS = {"desktop": (1366, 900), "phone": (390, 844)}

problems: list[str] = []
with sync_playwright() as p:
    # SAUDA_CHROME: a Chromium already on the machine, when the pip package expects a newer build
    browser = p.chromium.launch(headless=True, executable_path=os.environ.get("SAUDA_CHROME") or None)
    for lang in ("ru", "kk"):
        for vp_name, (w, h) in VIEWPORTS.items():
            ctx = browser.new_context(viewport={"width": w, "height": h})
            page = ctx.new_page()
            page.goto(f"{BASE}/lang/{lang}")
            listing = None
            for path in PAGES + ["LISTING"]:
                if path == "LISTING":
                    if not listing:
                        continue
                    path = listing
                errors: list[str] = []  # the 404 page logs its own status, which is expected
                page.on("console", lambda m, e=errors: m.type == "error" and e.append(m.text))
                page.on("pageerror", lambda exc, e=errors: e.append(str(exc)))
                bad: list[str] = []
                page.on("response", lambda r, b=bad: r.status >= 400 and "/no-such-page" not in r.url
                        and b.append(f"{r.status} {r.url}"))
                page.goto(BASE + path, wait_until="networkidle")
                tag = f"[{lang} {vp_name}] {path}"
                if listing is None:
                    href = page.eval_on_selector_all("a[href^='/listing/']", "a => a.length ? a[0].getAttribute('href') : ''")
                    listing = href or None
                for e in (errors if path != "/no-such-page" else []):
                    problems.append(f"{tag}: console error: {e[:200]}")
                for b in bad:
                    problems.append(f"{tag}: request failed: {b}")
                broken = page.eval_on_selector_all("img", "i => i.filter(x => x.complete && x.naturalWidth === 0 && x.src).map(x => x.src)")
                for src in broken:
                    problems.append(f"{tag}: broken image {src}")
                no_alt = page.eval_on_selector_all("img:not([alt])", "i => i.map(x => x.src)")
                for src in no_alt:
                    problems.append(f"{tag}: image without alt {src}")
                overflow = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
                if overflow > 1:
                    wide = page.evaluate("""() => [...document.querySelectorAll('body *')].filter(e => {
                        const r = e.getBoundingClientRect(); return r.right > innerWidth + 1 && r.width > 0 &&
                        getComputedStyle(e).position !== 'fixed'}).slice(0, 3).map(e => e.tagName + '.' + e.className)""")
                    problems.append(f"{tag}: horizontal scroll {overflow}px, e.g. {wide}")
                untitled = page.eval_on_selector_all(
                    "button, a[href]", "els => els.filter(e => !(e.textContent.trim() || e.getAttribute('aria-label') || "
                    "e.getAttribute('title') || e.querySelector('img[alt]:not([alt=\"\"])'))).map(e => e.outerHTML.slice(0, 120))")
                for u in untitled:
                    problems.append(f"{tag}: control without accessible name {u}")
            ctx.close()
    browser.close()

seen = set()
for line in problems:
    key = line.split("] ", 1)[1]
    if key not in seen:
        seen.add(key)
        print(line)
print(f"\n{len(seen)} distinct problems")
