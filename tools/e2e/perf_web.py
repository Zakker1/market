"""Lab measurement of the main pages (skill performance-optimization): TTFB, LCP, CLS, bytes and requests.

    backend\\.venv\\Scripts\\python tools\\e2e\\perf_web.py http://127.0.0.1:8011
Median of 3 cold loads per page and width. Budgets: LCP <= 2500 ms, CLS <= 0.1.
"""
import os
import statistics
import sys

from playwright.sync_api import sync_playwright

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8011").rstrip("/")
PAGES = ["/", "/catalog", "/bot"]
OBSERVE = """() => { window.__lcp = 0; window.__cls = 0;
  new PerformanceObserver(l => l.getEntries().forEach(e => window.__lcp = e.startTime)).observe({type: 'largest-contentful-paint', buffered: true});
  new PerformanceObserver(l => l.getEntries().forEach(e => { if (!e.hadRecentInput) window.__cls += e.value })).observe({type: 'layout-shift', buffered: true}); }"""

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True, executable_path=os.environ.get("SAUDA_CHROME") or None)
    for width, height in ((1366, 900), (390, 844)):
        for path in PAGES:
            runs = []
            for _ in range(3):
                ctx = browser.new_context(viewport={"width": width, "height": height})
                page = ctx.new_page()
                sizes = []
                page.on("response", lambda r, s=sizes: s.append(int(r.headers.get("content-length") or 0)))
                page.add_init_script(f"({OBSERVE})()")
                page.goto(BASE + path, wait_until="networkidle")
                page.wait_for_timeout(500)
                nav = page.evaluate("performance.getEntriesByType('navigation')[0].toJSON()")
                runs.append((nav["responseStart"] - nav["requestStart"], page.evaluate("window.__lcp"),
                             page.evaluate("window.__cls"), sum(sizes), len(sizes)))
                ctx.close()
            med = [statistics.median(r[i] for r in runs) for i in range(5)]
            flag = " OVER BUDGET" if med[1] > 2500 or med[2] > 0.1 else ""
            print(f"{width:>4} {path:<10} TTFB {med[0]:6.0f} ms  LCP {med[1]:6.0f} ms  CLS {med[2]:.3f}  "
                  f"{med[3] / 1024:7.0f} KB in {med[4]:.0f} requests{flag}")
    browser.close()
