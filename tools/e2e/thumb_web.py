"""One-hand check of the website on a big phone (iPhone 15 Pro Max, 430x932) in a real browser (Playwright).

The thumb of the hand holding a tall phone reaches the lower half of the screen; the top third is out of reach.
For each page the main action must sit in the lower half of the first screen, tap targets of the bottom bars must
be at least 44 px, the page must not scroll sideways and must log no JavaScript errors. Pages are checked as a
guest and signed in (the development SMS code is read from the sign-in page), in Russian and Kazakh.

    backend\\.venv\\Scripts\\python tools\\e2e\\thumb_web.py http://127.0.0.1:8011
Exit code 1 when something fails. Screenshots go to tools/e2e/out/thumb (not committed).
"""
import os
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8011").rstrip("/")
OUT = Path(__file__).parent / "out" / "thumb"
PHONE = {"viewport": {"width": 430, "height": 932}, "device_scale_factor": 3, "is_mobile": True, "has_touch": True}
# page -> CSS selector of its main action, which must be in the lower half of the first screen
# "field:" marks a search field: the keyboard opens under the thumb, so its «Search» key must send the form
GUEST = {"/": "field:.hsearch input[name=q]", "/catalog": ".thumbbar--catalog [data-drawer-open]", "/bot": ".botform .btn",
         "/login": "main form .btn", "/photo-search": ".photosearch .btn", "LISTING": ".thumbbar .btn--accent"}
SIGNED_IN = {"/post": ".postactions .btn--accent", "LISTING": ".thumbbar .btn--accent", "/profile": None, "/chats": None}
TAP_TARGETS = ".tabbar a, .thumbbar .btn, .thumbbar__ic, .thumbbar select, .postactions .btn"

problems: list[str] = []


def check(page, path: str, main: str | None, tag: str) -> None:
    errors: list[str] = []
    def on_error(exc):
        errors.append(str(exc))

    page.on("pageerror", on_error)
    page.goto(BASE + path, wait_until="networkidle")
    page.wait_for_timeout(300)
    OUT.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(OUT / f"{tag}{re.sub(r'[^a-z0-9]+', '_', path) or '_home'}.png"))
    h = page.viewport_size["height"]
    if main and main.startswith("field:"):
        el = page.locator(main[6:]).first
        if el.get_attribute("enterkeyhint") != "search":
            problems.append(f"{tag} {path}: search field {main[6:]} has no enterkeyhint=search")
    elif main:
        el = page.locator(main).first
        if not el.count() or not el.is_visible():
            problems.append(f"{tag} {path}: main action {main} not visible")
        else:
            box = el.bounding_box()
            if box["y"] < h / 2:
                problems.append(f"{tag} {path}: main action {main} at {box['y']:.0f}px, above the thumb zone ({h / 2:.0f}px)")
    for b in page.locator(TAP_TARGETS).all():
        if b.is_visible():
            box = b.bounding_box()
            if box["height"] < 44 or box["width"] < 44:
                problems.append(f"{tag} {path}: tap target {box['width']:.0f}x{box['height']:.0f} < 44 px: "
                                f"{(b.inner_text() or b.get_attribute('aria-label') or '').strip()[:30]}")
    if page.evaluate("document.documentElement.scrollWidth > innerWidth + 1"):
        problems.append(f"{tag} {path}: horizontal scroll")
    problems.extend(f"{tag} {path}: JS error {e}" for e in errors)
    page.remove_listener("pageerror", on_error)


def sign_in(page) -> None:
    page.goto(BASE + "/login")
    page.click("input[name=phone]")
    page.keyboard.type("7015550177", delay=15)
    page.click("main form:has(input[name=phone]) button.btn")
    page.wait_for_load_state("networkidle")
    code = re.search(r"код\s*(\d{4,6})", page.inner_text("main"))
    if not code:
        problems.append("sign-in: no development code on the page (SMS provider configured?)")
        return
    page.fill("input[name=code]", code.group(1))
    if page.locator("input[name=accept]").count():
        page.check("input[name=accept]")
    page.click("main form:has(input[name=code]) button.btn")
    page.wait_for_load_state("networkidle")


with sync_playwright() as p:
    browser = p.chromium.launch(headless=True, executable_path=os.environ.get("SAUDA_CHROME") or None)
    for lang in ("ru", "kk"):
        ctx = browser.new_context(**PHONE, reduced_motion="reduce")
        page = ctx.new_page()
        page.goto(f"{BASE}/lang/{lang}")
        page.goto(BASE + "/catalog")
        listing = page.locator("a[href^='/listing/']").first.get_attribute("href")
        for path, main in GUEST.items():
            check(page, listing if path == "LISTING" else path, main, f"[{lang} guest]")
        sign_in(page)
        for path, main in SIGNED_IN.items():
            check(page, listing if path == "LISTING" else path, main, f"[{lang} signed in]")
        ctx.close()
    browser.close()

print("\n".join(problems) if problems else "One-hand check passed: main actions under the thumb, no sideways scroll, no JS errors.")
sys.exit(1 if problems else 0)
