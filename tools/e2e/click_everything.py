"""Press every control of every page and see that something happens.

For each page and role the script finds everything that can be pressed (buttons, switches, drop-downs, «details»,
tabs), opens the page again for each one, fills the form around it with sensible values and presses it with a real
click. New controls that appear after an action are pressed too. A problem is:
  dead      nothing changed: no navigation, no request, no change on the page, no browser hint about a field;
  blocked   a real click cannot reach it (covered, off the screen, disabled for ever);
  error     a JavaScript error, an HTTP answer 400+, or a page with raw JSON instead of a page.
Error messages that the site shows in words are listed as «says»: they need a human eye, not a fix by default.

Usage: click_everything.py <base_url> <setup.json> <role> [desktop|phone] [only_path]
setup.json: {"tokens": {role: session token or null}, "pages": {role: [paths]}} for a throw-away development database:
it changes and deletes things. Session-ending buttons are left out (see SKIP), buyer_journey.py and pytest cover them.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

from playwright.sync_api import Error, sync_playwright

BASE, SETUP, ROLE = sys.argv[1].rstrip("/"), json.loads(Path(sys.argv[2]).read_text(encoding="utf-8")), sys.argv[3]
VIEW = sys.argv[4] if len(sys.argv) > 4 else "desktop"
PAGES = [sys.argv[5]] if len(sys.argv) > 5 else SETUP["pages"][ROLE]
SKIP = re.compile(r"^(Выйти|Завершить|Деактивировать|Приостановить|Удалить аккаунт|Шығу)", re.IGNORECASE)
LAST = re.compile(r"архив|закры|удал|заблок|отмен|снять|отклон|продано|очист|block|delete|cancel", re.IGNORECASE)

FIND = r"""
() => {
  const sel = "button, summary, select, input[type=checkbox], input[type=radio], [role=button], [role=tab], a[data-more], a[data-retry], a:not([href])[class]";
  const vis = e => { const r = e.getBoundingClientRect(); return r.width > 1 && r.height > 1 && (!e.checkVisibility || e.checkVisibility({visibilityProperty: true, opacityProperty: false})); };
  const out = [], count = {};
  document.querySelectorAll(sel).forEach((e, i) => {
    if (e.matches(".seller:not([href])")) return;
    const label = e.labels?.[0], shown = vis(e) ? e : label && vis(label) ? label : null;
    const closed = [...(function*(){ for (let p = e.parentElement; p; p = p.parentElement) yield p; })()].some(p => p.tagName === "DETAILS" && !p.open && !(e.tagName === "SUMMARY" && e.parentElement === p));
    if (!shown && !closed) return;
    const txt = (e.getAttribute("aria-label") || e.textContent || label?.textContent || e.title || "").trim().replace(/\s+/g, " ").slice(0, 60) || e.name;
    const form = e.form?.getAttribute("action") || "";
    const chrome = e.closest("header, footer, .tabbar, .mobnav, [data-totop]") ? "chrome" : "page";
    const shape = [chrome, e.tagName, e.type || "", e.name || "", txt.replace(/\d+/g, "#"), form.replace(/[0-9a-f]{8,}|L[0-9a-f]{10}|\d+/g, "#"),
      e.matches("input,select") || e.closest("[data-view-grid], .grid") ? "" : e.value || ""].join("|");
    const many = e.closest(".card, .stay__grid, table, .facet__list, .stars") || e.matches("input[type=checkbox],input[type=radio]");
    const key = many ? shape.replace(txt.replace(/\d+/g, "#"), e.closest("table, .facet__list") && e.tagName !== "INPUT" ? txt.replace(/\d+/g, "#") : "*") : shape;
    count[key] = (count[key] || 0) + 1;
    if (count[key] > 1) return;
    e.dataset.ce = key; out.push({key, txt: txt || "(без подписи)", tag: e.tagName, type: e.type || "", chrome, disabled: !!e.disabled});
  });
  return out;
}
"""

PREP = r"""
(key) => {
  const e = [...document.querySelectorAll("[data-ce]")].find(x => x.dataset.ce === key);
  if (!e) return "gone";
  for (let p = e.parentElement; p; p = p.parentElement) if (p.tagName === "DETAILS" && !(e.tagName === "SUMMARY" && e.parentElement === p)) p.open = true;
  const fill = {phone: "+7 701 555 44 33", email: "test" + Date.now() % 1e6 + "@example.kz", price: "85000", code: "1234", bin: "990140001005", iin: "900101300123", target_price: "50000",
    price_min: "1000", price_max: "900000", year: "2020", hours: "Пн-Пт 9-18", tracking: "KZ777", name: "Имя Проверка", company: "ТОО Проверка", slug: "test-" + Date.now() % 1e6, guests: "2", refund_amount: "5000"};
  if (e.form && e.matches("button, input[type=submit]") && e.type !== "button") {
    const radios = new Set();
    for (const f of e.form.elements) {
      if (f.disabled || f.type === "hidden" || f.type === "file" || f === e) continue;
      if (f.type === "radio") { if (!radios.has(f.name) && ![...e.form.elements].some(x => x.name === f.name && x.checked)) f.checked = true; radios.add(f.name); }
      else if (f.type === "checkbox") { if (f.required || f.name === "ids") f.checked = true; }
      else if (f.tagName === "SELECT") { if (!f.value && f.options.length > 1) f.selectedIndex = [...f.options].findIndex(o => o.value && !o.disabled); }
      else if (f.type === "date") { const d = new Date(Date.now() + (f.name.includes("out") ? 33 : 30) * 864e5); f.value = d.toISOString().slice(0, 10); }
      else if ((f.tagName === "TEXTAREA" || f.tagName === "INPUT") && !f.value && f.name !== "attrs_json") {
        f.value = fill[f.name] || (f.type === "email" ? fill.email : f.type === "tel" ? fill.phone : f.inputMode === "numeric" ? "5" : "Проверочный текст для поля");
        f.dispatchEvent(new Event("input", {bubbles: true}));
      }
    }
  }
  window.__ce = {n: 0, print: 0};
  window.print = () => { window.__ce.print++; };
  const mo = new MutationObserver(l => { window.__ce.n += l.filter(m => !m.target.closest?.("svg, canvas, [data-rotator], [data-stage], .hero__bg, video") && !(m.attributeName === "style" && m.target.closest?.(".hero"))).length; });
  mo.observe(document.documentElement, {subtree: true, childList: true, attributes: true, characterData: true});
  const t = e.matches("input") && e.labels?.[0] && (e.getBoundingClientRect().width < 3 || getComputedStyle(e).opacity === "0" || e.matches(".sr")) ? e.labels[0] : e;
  document.querySelectorAll("[data-ce-go]").forEach(x => x.removeAttribute("data-ce-go"));
  t.setAttribute("data-ce-go", "1");
  if (e.matches("[data-totop]")) scrollTo(0, 1e6); else t.scrollIntoView({block: "center"});
  return e.disabled ? "disabled" : e.tagName === "SELECT" ? "select" : "click";
}
"""

STATE = r"""() => ({n: window.__ce?.n ?? -1, print: window.__ce?.print ?? 0, y: Math.round(scrollY), invalid: document.activeElement?.matches?.(":invalid") || false,
  focus: document.activeElement?.tagName + "." + document.activeElement?.name, vals: [...document.querySelectorAll("input,select,textarea")].map(f => f.type === "checkbox" || f.type === "radio" ? +f.checked : f.value).join("¦"),
  open: [...document.querySelectorAll("details,dialog")].map(d => +d.open).join(""), err: [...document.querySelectorAll(".toast--err,.alert,.flash,.err")].filter(e => e.offsetParent).map(e => e.textContent.trim().replace(/\s+/g, " ").slice(0, 140)).join(" / "),
  html: !!document.querySelector("main")})"""


def main() -> int:
    problems, says, pressed, t0 = [], [], 0, time.time()
    with sync_playwright() as p:
        exe = os.environ.get("SAUDA_CHROME")
        browser = p.chromium.launch(**({"executable_path": exe} if exe else {}))
        opts = dict(p.devices["iPhone 14"]) if VIEW == "phone" else {"viewport": {"width": 1366, "height": 850}}
        opts.pop("default_browser_type", None)
        ctx = browser.new_context(**opts, locale="ru-RU", reduced_motion="reduce", service_workers="block", permissions=["geolocation"],
                                  geolocation={"latitude": 43.24, "longitude": 76.9})
        ctx.route(re.compile(r"^https?://(?!localhost|127\.0\.0\.1)"), lambda r: r.abort())
        token = SETUP["tokens"].get(ROLE)
        if token:
            ctx.add_cookies([{"name": "sauda_session", "value": token, "url": BASE}])
        ctx.set_default_timeout(6000)
        seen_chrome: set[str] = set()
        for path in PAGES:
            done: set[str] = set()
            queue: list[dict] = []
            page = ctx.new_page()
            events: list[str] = []
            reqs: list[str] = []

            def hook(pg) -> None:
                pg.on("pageerror", lambda e: events.append(f"JS {e}"))
                pg.on("console", lambda m: events.append(f"console {m.text[:200]}") if m.type == "error" and "ERR_FAILED" not in m.text and "Failed to load resource" not in m.text else None)
                pg.on("response", lambda r: events.append(f"HTTP {r.status} {r.request.method} {r.url.replace(BASE, '')}") if r.status >= 400 and r.url.startswith(BASE) else None)
                pg.on("request", lambda r: reqs.append(r.url) if r.url.startswith(BASE) and "/poll" not in r.url and "/call" not in r.url else None)
                pg.on("dialog", lambda d: (events.append(f"dialog {d.message[:80]}"), d.accept()))
            hook(page)

            def look() -> None:
                for c in page.evaluate(FIND):
                    if c["key"] in done or c["key"] in seen_chrome or any(q["key"] == c["key"] for q in queue):
                        continue
                    if SKIP.search(c["txt"]):
                        continue
                    if c["chrome"] == "chrome":
                        seen_chrome.add(c["key"])
                    queue.append(c)
                queue.sort(key=lambda c: bool(LAST.search(c["txt"])))

            def load() -> bool:
                try:
                    r = page.goto(BASE + path, wait_until="load")
                except Error as e:
                    problems.append(f"error {path}: {str(e)[:120]}")
                    return False
                if r and r.status >= 400 and path != "/no-such-page":
                    problems.append(f"error {path}: page answers {r.status}")
                    return False
                page.wait_for_timeout(60)
                return True

            if not load():
                page.close()
                continue
            if [e for e in events if path != "/no-such-page"]:
                problems.append(f"error {path}: on load {events[:3]}")
            if token and not page.locator("body[data-signed-in]").count():
                sys.exit(f"{ROLE}: the session token does not work on {path}")
            look()
            first = True
            while queue and len(done) < 140:
                c = queue.pop(0)
                done.add(c["key"])
                if not first:
                    if not load():
                        break
                    page.evaluate(FIND)
                first = False
                events.clear()
                reqs.clear()
                where = f"{path} «{c['txt']}»"
                how = page.evaluate(PREP, c["key"])
                if how == "gone":
                    continue
                if how == "disabled":
                    says.append(f"{where}: disabled")
                    continue
                pressed += 1
                if "Наверх" in c["txt"]:
                    page.wait_for_timeout(600)  # the arrow fades in after the scroll
                    if not page.locator("[data-totop].is-on").count():
                        seen_chrome.discard(c["key"])  # a short page has no arrow: try it on the next one
                        continue
                before, url = page.evaluate(STATE), page.url
                el = page.locator("[data-ce-go]")
                try:
                    if how == "select":
                        opts_ = el.evaluate("e => [...e.options].filter(o => !o.disabled && o.value !== e.value).map(o => o.value)")
                        if not opts_:
                            continue
                        el.select_option(opts_[0])
                    else:
                        el.click(timeout=2500)
                except Error as e:
                    m = re.search(r"<[^>]{1,160}> (?:from .*? subtree )?intercepts pointer events", str(e))
                    problems.append(f"blocked {where}: {m.group(0) if m else str(e).splitlines()[0][:160]}")
                    continue
                page.wait_for_timeout(120)
                try:
                    page.wait_for_load_state("load", timeout=5000)
                    after = page.evaluate(STATE)
                    if after["n"] == before["n"] and page.url == url and not reqs:
                        page.wait_for_timeout(700)
                        after = page.evaluate(STATE)
                except Error as e:
                    problems.append(f"error {where}: {str(e)[:120]}")
                    continue
                moved = page.url != url
                alive = moved or reqs or after["n"] != before["n"] or after["print"] or events or any(after[k] != before[k] for k in ("y", "vals", "open", "focus", "err")) or after["invalid"]
                if not alive:
                    problems.append(f"dead {where} [{c['tag'].lower()} {c['type']}] {c['key'][:120]}")
                if moved and not after["html"]:  # maybe still loading
                    page.wait_for_timeout(1000)
                    after = page.evaluate(STATE)
                if moved and not after["html"]:
                    problems.append(f"error {where}: raw answer instead of a page, {page.url.replace(BASE, '')}: {page.locator('body').inner_text()[:160]}")
                bad = [e for e in events if not e.startswith("dialog")]
                if bad:
                    problems.append(f"error {where}: {bad[:3]}")
                if after["err"] and after["err"] != before["err"]:
                    says.append(f"{where}: {after['err']}")
                if moved and page.url.split("?")[0].split("#")[0] == (BASE + path).split("?")[0]:
                    look()  # the same page in a new state: press what has appeared
            page.close()
        browser.close()
    print(f"== {ROLE} {VIEW}: {pressed} controls pressed on {len(PAGES)} pages, {len(problems)} problems, {time.time() - t0:.0f} s")
    for x in problems:
        print("  ", x)
    print("-- says:")
    for x in says:
        print("  ", x)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
