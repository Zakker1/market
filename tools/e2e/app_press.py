"""Presses every button of the Flutter app (its web build) and reports dead ones and errors.

Build:  cd mobile; flutter build web --release --dart-define=API_URL=http://localhost:8010/api/v1
Serve:  python -m http.server 8090 -d mobile/build/web
Run:    python tools/e2e/app_press.py http://localhost:8090 <session token or -> [home|catalog|bot|profile|post ...]

The app draws on a canvas, so buttons are found through its accessibility tree: a button that is not found here
is not reachable by TalkBack or VoiceOver either. Every screen that a button opens is pressed through as well,
one level deep per name; each press starts from a freshly opened app.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

from playwright.sync_api import Error, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
START = {"home": "Главная", "catalog": "Каталог", "bot": "Бот", "profile": "Профиль", "post": "Подать объявление"}
SKIP = re.compile(r"Выйти|Қазақ тілі|Удалить аккаунт|Добавить фото|Добавить видео|^Назад$|^Закрыть")
NODES = """() => [...document.querySelectorAll('flt-semantics[role=button],flt-semantics[role=tab],flt-semantics[role=checkbox],flt-semantics[role=switch],flt-semantics[role=radio],flt-semantics[flt-tappable]')]
  .map(e => { const r = e.getBoundingClientRect(); return {id: e.id, off: e.getAttribute('aria-disabled') === 'true',
    name: (e.getAttribute('aria-label') || e.textContent || '').trim().replace(/\\s+/g, ' ').slice(0, 70), w: r.width, h: r.height,
    x: r.x + r.width / 2, y: r.y + r.height / 2}; }).filter(n => n.w > 4 && n.h > 4)"""
STATE = """() => [...document.querySelectorAll('flt-semantics,input,textarea')].map(e => (e.getAttribute('aria-label') || '') +
  (e.getAttribute('aria-checked') || '') + (e.getAttribute('aria-selected') || '') + (e.getAttribute('aria-current') || '') +
  (e.childElementCount ? '' : e.textContent)).join('|')"""


class App:
    def __init__(self, browser, base: str, token: str | None):
        self.base = base
        self.ctx = browser.new_context(viewport={"width": 412, "height": 1600}, locale="ru-RU")
        self.ctx.route("**/flutter-canvaskit/**", lambda r: r.fulfill(
            path=ROOT / "mobile/build/web/canvaskit" / r.request.url.split("/flutter-canvaskit/")[1].split("/", 1)[1]))
        if token:
            # the app moves a token from the plain storage of old builds into the secure one by itself
            self.ctx.add_init_script(f"localStorage.setItem('flutter.token', {json.dumps(json.dumps(token))})")
        self.page = self.ctx.new_page()
        self.errors: list[str] = []
        self.calls: list[str] = []
        self.page.on("pageerror", lambda e: self.errors.append(str(e)[:160]))
        self.page.on("console", lambda m: self.errors.append(m.text[:160]) if m.type == "error" and "Failed to load" not in m.text else None)
        self.page.on("response", lambda r: self._seen(r))

    def _seen(self, r) -> None:
        if "/api/v1/" in r.url:
            self.calls.append(f"{r.request.method} {r.status} {r.url.split('/api/v1')[1][:60]}")

    def open(self, tab: str, path: tuple[str, ...]) -> None:
        try:
            self.page.goto(self.base, wait_until="load")
        except Error:  # «Back» is still leaving the app
            self.page.wait_for_timeout(500)
            self.page.goto(self.base, wait_until="load")
        self.page.wait_for_selector("flt-semantics-placeholder", state="attached", timeout=20000)
        self.page.evaluate("document.querySelector('flt-semantics-placeholder').click()")
        self.page.wait_for_selector("flt-semantics[role=button]", state="attached", timeout=20000)
        self.settle()
        for name in (START[tab], *path):
            self.press(name)

    def settle(self, limit: float = 4.0) -> str:
        last, same, t = "", 0, time.time()
        while time.time() - t < limit:
            self.page.wait_for_timeout(150)
            now = self.page.evaluate(STATE)
            same = same + 1 if now == last else 0
            last = now
            if same >= 3:
                break
        return last

    def nodes(self) -> list[dict]:
        return self.page.evaluate(NODES)

    def screen(self) -> str:
        """Which screen this is, by its heading and its first buttons (the feed below changes)."""
        return "|".join(n["name"] for n in self.nodes() if n["name"] not in START.values())[:160]

    def press(self, name: str) -> None:
        n = next((n for n in self.nodes() if n["name"] == name), None)
        if n is None:
            raise LookupError(name)
        if 0 < n["y"] < 1600 and 0 < n["x"] < 412:
            self.page.mouse.click(n["x"], n["y"])
        else:
            self.page.evaluate("id => document.getElementById(id).click()", n["id"])
        self.settle()


def main() -> None:
    base, token, tabs = sys.argv[1], sys.argv[2], sys.argv[3:] or list(START)
    pressed, problems, said, t0 = 0, [], [], time.time()
    seen: set[str] = set()
    told = 0
    done: set[str] = set()
    with sync_playwright() as p:
        exe = os.environ.get("SAUDA_CHROME")
        app = App(p.chromium.launch(executable_path=exe) if exe else p.chromium.launch(), base, None if token == "-" else token)
        for tab in tabs:
            tab, *start = tab.split("/")  # «profile/Мои объявления» starts at that screen
            todo: list[tuple[str, ...]] = [tuple(start)]
            while todo:
                path = todo.pop(0)
                if len(path) and path[-1] in done:
                    continue
                done.add(path[-1] if path else tab)
                try:
                    app.open(tab, path)
                except LookupError as lost:
                    print("   lost the way:", tab, path, lost, flush=True)
                    continue
                here = app.nodes()
                if "--shots" in os.environ.get("APP_PRESS", ""):
                    app.page.screenshot(path=f"/tmp/app_{tab}_{len(seen)}.png")
                names = [n["name"] for n in here if not n["off"] and not SKIP.search(n["name"])]
                problems += [f"{tab} {'/'.join(path)}: a button without a name {n['w']:.0f}x{n['h']:.0f}" for n in here if not n["name"]]
                fresh, home = True, app.screen()
                if path and path[-1].startswith(("Категория", "Город")):
                    names = names[:3]  # a long list of equal choices: a few are enough
                for name in dict.fromkeys(names):
                    key = re.sub(r"\d+", "#", name)
                    if not name or key in seen or name in START.values() and path:
                        continue
                    seen.add(key)
                    if not fresh:  # the browser's «Back» closes a screen or a sheet; anything else starts over
                        try:
                            app.page.go_back()
                            app.settle()
                            same = app.screen() == home
                        except Error:  # there was nothing to close, the browser left the app
                            same = False
                        if not same:
                            try:
                                app.open(tab, path)
                            except LookupError:  # the last press changed the way here
                                break
                    app.errors.clear()
                    app.calls.clear()
                    before = app.page.evaluate(STATE)
                    try:
                        app.press(name)
                    except (LookupError, Error):
                        fresh = False
                        continue  # the feed is different each time
                    pressed += 1
                    print(f"{time.time() - t0:5.0f} {tab} {'/'.join(path)} «{name}»", flush=True)
                    after = app.page.evaluate(STATE)
                    where = f"{tab} {'/'.join(path)} «{name}»"
                    bad = [c for c in app.calls if re.match(r"\w+ 5", c)]
                    refused = [c for c in app.calls if re.match(r"\w+ 4", c)]
                    if app.errors or bad:
                        problems.append(f"{where}: {(app.errors + bad)[:2]}")
                    elif after == before and not app.calls and app.page.url.rstrip("/").endswith(base.rstrip("/")[-5:]):
                        problems.append(f"{where}: nothing happened")
                    if refused:
                        said.append(f"{where}: {refused[:2]}")
                    if problems[told:]:
                        print("   PROBLEM", *problems[told:], sep="\n     ", flush=True)
                        told = len(problems)
                    fresh = after == before
                    gone = {n["name"] for n in here} - {n["name"] for n in app.nodes()}
                    if len(path) < 2 and len(gone) > len({n["name"] for n in here}) * .6:
                        todo.append((*path, name))  # another screen: press through it too
    print(f"== {' '.join(tabs)}: {pressed} buttons pressed, {len(problems)} problems, {time.time() - t0:.0f} s")
    print("\n".join("   " + x for x in problems))
    print("-- refused by the server:", *said, sep="\n   ")


if __name__ == "__main__":
    main()
