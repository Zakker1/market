"""Ten visitors with computers from very old to middling: each opens the home page, scrolls, searches, opens a listing
and signs in. Shows how loaded the computer is, how long the page froze and whether every animation still moves.

The whole browser gets a share of the processor and a memory limit (Linux control groups v1, needs root). There is no
graphics card here: visitors marked gpu=True report one to the page, the 3D scene itself is then not drawn, and page
layers are still put together by the processor, so their load is higher than on a real computer.

    python tools/e2e/old_pcs.py http://127.0.0.1:8010 [numbers of visitors, for example 1,2,3]
"""
import json
import os
import random
import re
import stat
import sys
import tempfile
import time
from pathlib import Path

from playwright.sync_api import Error, sync_playwright

BASE = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://127.0.0.1:8010"
ONLY = {int(n) for n in sys.argv[2].split(",")} if len(sys.argv) > 2 else None
# name, speed of one core against this machine, cores, memory GB (as the browser reports it), free MB, gpu, screen
USERS = [
    ("Нетбук Atom, 2008", .20, 2, 1, 400, False, (1024, 600)),
    ("Celeron, 2009, память занята на 90%", .35, 1, 2, 200, False, (1366, 768)),
    ("Pentium Dual-Core, 2009", .50, 2, 2, 600, False, (1280, 1024)),
    ("Core 2 Duo, 2010", .55, 2, 2, 900, False, (1440, 900)),
    ("Ноутбук AMD E-450, 2011", .30, 2, 4, 1500, True, (1366, 768)),
    ("Core i3, 2011", .80, 4, 4, 1800, True, (1366, 768)),
    ("Ноутбук Celeron N4000, 2018", .60, 2, 4, 1800, True, (1366, 768)),
    ("Core i5, 2012, без драйвера видеокарты", .95, 4, 8, 3000, False, (1920, 1080)),
    ("Core i3, 2017", 1, 4, 8, 4000, True, (1920, 1080)),
    ("Core i5, 2018", 1, 6, 8, 5000, True, (1920, 1080)),
]
FIRST = int(os.environ.get("FIRST_CORE", "0"))  # lets two runs with two-core visitors go side by side
CG = Path("/sys/fs/cgroup")
MOCK = """([cores, mem, gpu]) => {
  Object.defineProperty(navigator, 'hardwareConcurrency', { get: () => cores });
  Object.defineProperty(navigator, 'deviceMemory', { get: () => mem });
  if (gpu) { const P = WebGL2RenderingContext.prototype, get = P.getParameter;
    P.getParameter = function (k) { return k === 37446 ? 'ANGLE (Intel HD Graphics)' : get.call(this, k); }; }
  window.__gap = 0; window.__n = 0; let last = performance.now();
  setInterval(() => { const n = performance.now(); window.__gap = Math.max(window.__gap, n - last - 50); last = n; }, 50);
}"""
# share of visible looping animations that moved within 1.5 s, and the 3D background
MOVING = """async () => {
  const seen = (e) => { const b = e.getBoundingClientRect(); return b.width && b.bottom > 0 && b.top < innerHeight; };
  const list = document.getAnimations().filter((a) => a.animationName && a.effect.getTiming().iterations === Infinity
    && !a.effect.target.closest('.thumb__art') && seen(a.effect.target.closest('svg') || a.effect.target));
  // glows and grid are drawn inside the 3D background once it is on
  const live = list.filter((a) => !(document.querySelector('.hero--3d') && a.effect.target.closest('.hero__bg')));
  const v = document.querySelector('video.hero__gl'), c = document.querySelector('canvas.hero__gl');
  const a0 = live.map((a) => a.currentTime), v0 = v && v.currentTime;
  await new Promise((r) => setTimeout(r, 1500));
  return { moving: live.filter((a, i) => a.currentTime !== a0[i]).length, all: live.length,
    scene: v ? (v.currentTime !== v0 ? 'ролик' : 'ролик стоит') : c ? 'живая 3D' : 'нет' };
}"""


def group(name: str, quota: float, mb: int) -> list[Path]:
    dirs = [CG / "cpu" / name, CG / "memory" / name, CG / "cpuacct" / name]
    for d in dirs:
        d.mkdir(exist_ok=True)
    (dirs[0] / "cpu.cfs_period_us").write_text("20000")
    (dirs[0] / "cpu.cfs_quota_us").write_text(str(int(20000 * quota)))
    (dirs[1] / "memory.limit_in_bytes").write_text(f"{mb}M")
    return dirs


def login(page) -> None:
    page.goto(f"{BASE}/login?next=/")
    page.locator("input[name=phone]").first.fill(f"70155{random.randint(10000, 99999)}")
    page.get_by_role("button", name="Получить код").click()
    code = re.search(r"код (\d{4,6})", page.locator("main").inner_text())
    if not code:
        raise Error("код входа не показан: сработал лимит кодов, перезапустите сервер")
    page.locator("input[name=code]").fill(code.group(1))
    if page.locator("input[type=checkbox]").count():
        page.locator("input[type=checkbox]").first.check()
    page.get_by_role("button", name="Войти").last.click()
    page.wait_for_url(BASE + "/")


def visit(p, n: int, user) -> dict:
    name, speed, cores, mem, free, gpu, (w, h) = user
    tag = f"oldpc{os.getpid()}"
    dirs = group(tag, speed * min(cores, 4), free)
    res = {"n": n, "name": name}
    with tempfile.TemporaryDirectory() as tmp:
        run = Path(tmp, "chrome")
        run.write_text("#!/bin/sh\n" + "".join(f"echo $$ > {d}/cgroup.procs\n" for d in dirs)
                       + f'exec taskset -c {FIRST}-{FIRST + min(cores, 4) - 1} "{p.chromium.executable_path}" "$@"\n')
        run.chmod(run.stat().st_mode | stat.S_IEXEC)
        browser = None
        try:
            browser = p.chromium.launch(executable_path=str(run), timeout=60000)
            ctx = browser.new_context(viewport={"width": w, "height": h}, locale="ru-RU", service_workers="block")
            page = ctx.new_page()
            page.set_default_timeout(45000)
            page.add_init_script(f"({MOCK})({json.dumps([cores, mem, gpu])})")
            if gpu:  # the graphics card's part of the work does not exist here
                def no_draw(route):
                    r = route.fetch()
                    route.fulfill(response=r, body=r.text().replace("R.render(S,cam)}", "}"))
                page.route("**/hero3d.js*", no_draw)

            def used() -> float:
                return int((dirs[2] / "cpuacct.usage").read_text()) / 1e9

            t = time.time()
            page.goto(BASE + "/", wait_until="load")
            res["open"] = round(time.time() - t, 1)
            page.wait_for_timeout(7000)
            page.evaluate("window.__gap = 0")
            c, t = used(), time.time()
            page.wait_for_timeout(4000)
            res["load"] = round((used() - c) / (time.time() - t) / (speed * min(cores, 4)) * 100)
            res["freeze"] = round(page.evaluate("window.__gap"))
            res.update(page.evaluate(MOVING))
            page.screenshot(path=f"{os.environ.get('SHOTS', tmp)}/pc{n}.png")
            page.evaluate("window.__gap = 0")
            page.mouse.move(w / 2, h / 2)
            for _ in range(12):
                page.mouse.wheel(0, 300)
                page.wait_for_timeout(120)
            res["scroll"] = round(page.evaluate("window.__gap"))
            page.evaluate("scrollTo(0, 0)")
            t = time.time()
            box = page.get_by_placeholder("iPhone 15 Pro", exact=False).first
            box.fill("айфон")
            box.press("Enter")
            page.wait_for_url("**/catalog*")
            page.locator("a[href^='/listing/']").first.wait_for()
            res["search"] = round(time.time() - t, 1)
            page.goto(BASE + page.locator("a[href^='/listing/']").first.get_attribute("href"))
            t = time.time()
            login(page)
            res["login"] = round(time.time() - t, 1)
        except Error as e:
            res["error"] = str(e).splitlines()[0][:110]
        finally:
            res["mb"] = round(int((dirs[1] / "memory.max_usage_in_bytes").read_text()) / 2**20)
            res["oom"] = int(re.search(r"oom_kill (\d+)", (dirs[1] / "memory.oom_control").read_text() + " oom_kill 0")
                             .group(1))
            if browser:
                try:
                    browser.close()
                except Error:
                    pass
    for _ in range(50):
        try:
            for d in dirs:
                if d.exists():
                    d.rmdir()
            break
        except OSError:
            time.sleep(.1)
    return res


with sync_playwright() as p:
    for i, u in enumerate(USERS, 1):
        if not ONLY or i in ONLY:
            print(json.dumps(visit(p, i, u), ensure_ascii=False), flush=True)
