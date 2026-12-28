"""Recorded loop of the home 3D scene, for computers that cannot draw it live (no graphics card, little memory).

Takes every frame of the seamless 20 s loop from hero3d.js, lays it over the hero's own glows and saves
backend/app/static/video/hero-loop.mp4 (H.264) and hero-loop.webm (VP8, for browsers without H.264).
Run again after changing the scene (needs ffmpeg, takes a few minutes without a graphics card):

    uvicorn app.main:app --port 8010        (in backend/)
    python tools/render_hero_loop.py
"""

import base64
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8010"
STATIC = Path(__file__).resolve().parents[1] / "backend" / "app" / "static"
WIDTH, HEIGHT, FPS, LOOP = 1366, 616, 15, 20

READY = 'frame(5);\nhero.classList.add("hero--3d");'
PATCH = 'window.shot=t=>{frame(t);return cv.toDataURL("image/png")};hero.classList.add("hero--3d");return;'
# only the glows stay visible for the backdrop picture
BACKDROP = """.hero > :not(.hero__bg), .hero__bg::after { display: none !important; }
.hero__gl, .top { visibility: hidden; }
.hero { height: HEIGHTpx !important; min-height: 0 !important; padding: 0 !important; }
.hero__bg { z-index: 0 !important; }""".replace("HEIGHT", str(HEIGHT))


def main() -> None:
    src = (STATIC / "js" / "hero3d.js").read_text(encoding="utf-8")
    assert src.count(READY) == 1 and src.count("alpha: true,") == 1, "hero3d.js changed, update this script"
    src = src.replace(READY, PATCH).replace("alpha: true,", "alpha: true, preserveDrawingBuffer: true,")
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
        browser = p.chromium.launch(args=["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
        ctx = browser.new_context(viewport={"width": WIDTH, "height": 900}, service_workers="block", bypass_csp=True)
        page = ctx.new_page()
        page.add_init_script("for (const k of ['hardwareConcurrency', 'deviceMemory'])"
                             "Object.defineProperty(navigator, k, { get: () => 8 });")
        page.route("**/hero3d.js*", lambda r: r.abort())
        page.route("**/static/video/**", lambda r: r.abort())  # the page must not put the old loop under the glows
        page.route("**/hero-loop-src.js", lambda r: r.fulfill(content_type="text/javascript", body=src))
        page.goto(BASE)
        page.add_style_tag(content=BACKDROP)
        page.evaluate("import('/static/js/hero-loop-src.js')")
        page.wait_for_function("window.shot", timeout=60000)
        page.wait_for_timeout(500)
        page.locator(".hero").screenshot(path=f"{tmp}/back.png", animations="disabled")
        for i in range(FPS * LOOP):
            data = page.evaluate("t => window.shot(t)", i / FPS)
            Path(tmp, f"{i:04}.png").write_bytes(base64.b64decode(data.split(",")[1]))
        browser.close()
        out = STATIC / "video"
        out.mkdir(exist_ok=True)
        # .92 is the opacity of the live scene (.hero--3d .hero__gl)
        graph = (f"[0]scale={WIDTH}:{HEIGHT}[b];[1]scale={WIDTH}:{HEIGHT},format=rgba,colorchannelmixer=aa=.92[f];"
                 "[b][f]overlay=shortest=1,format=yuv420p,split[x][y]")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-framerate", str(FPS), "-i", f"{tmp}/back.png",
                        "-framerate", str(FPS), "-i", f"{tmp}/%04d.png", "-filter_complex", graph,
                        "-map", "[x]", "-c:v", "libx264", "-profile:v", "main", "-preset", "slow", "-crf", "27",
                        "-movflags", "+faststart", str(out / "hero-loop.mp4"),
                        "-map", "[y]", "-c:v", "libvpx", "-crf", "24", "-b:v", "900k", str(out / "hero-loop.webm")],
                       check=True)
    for f in sorted(out.iterdir()):
        print(f.name, f"{f.stat().st_size / 1024:.0f} KB")


if __name__ == "__main__":
    main()
