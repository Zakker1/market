"""Animated illustrations of the top-level categories: one source for the website and the app.

Run from the repository root:  python tools/gen_category_art.py
Writes:
  backend/app/templates/partials/category_art.html  Jinja macro cat_art(slug) with inline SVG
  backend/app/static/css/category-art.css           the motion (CSS keyframes, hover, reduced motion)
  mobile/lib/category_art_data.dart                 the same drawings and motion for Flutter

Each drawing is a still base plus moving parts. A part has a kind of motion, a pivot in the 120x90 view box,
a duration and a delay. Outlines and the ground shadow use currentColor, so they follow the text colour of
the theme (ink in light, pale in dark); fills are the brand colours, which read on both backgrounds.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

INK = "#16264d"
SUN = "#ffc83d"
SUN2 = "#ffb020"
SKY = "#00c2e0"
SKY2 = "#0096b8"
ICE = "#e8f7fb"
MINT = "#3fcf8e"
MINT2 = "#24a86c"
CORAL = "#ff7a59"
CORAL2 = "#ff9a7a"
VIOLET = "#7b66ff"
VIOLET2 = "#9c8cff"
PINK = "#ff9fb8"
WOOD = "#e2b98b"
STEEL = "#e2e7f1"
WHITE = "#ffffff"

S = 'stroke="currentColor" stroke-width="2.4" stroke-linejoin="round" stroke-linecap="round"'
T = 'stroke="currentColor" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round"'


def shadow(cx: float, rx: float, cy: float = 82) -> str:
    return f'<ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="4" fill="currentColor" opacity=".13"/>'


def curl(x: float, y: float, color: str = SUN, s: float = 1) -> str:
    """Small ram's-horn curl (koshkar muiz), the ornament of the 3D ribbons on the home page."""
    return (f'<path transform="translate({x} {y}) scale({s})" d="M-6 2c0-5 5-6 6-2 1 3-2 4-3 2M6 2c0-5-5-6-6-2" '
            f'fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round"/>')


def star(x: float, y: float, r: float = 7, color: str = SUN) -> str:
    k = r / 7
    return (f'<path transform="translate({x} {y}) scale({k})" d="M0-7C1-2 2-1 7 0 2 1 1 2 0 7-1 2-2 1-7 0-2-1-1-2 0-7z" '
            f'fill="{color}" {T}/>')


def part(kind: str, svg: str, ox: float, oy: float, dur: float, delay: float = 0, **amp) -> dict:
    return {"kind": kind, "svg": svg, "ox": ox, "oy": oy, "dur": dur, "delay": delay, **amp}


def wheel(cx: float, cy: float) -> str:
    return (f'<circle cx="{cx}" cy="{cy}" r="9.5" fill="{INK}" {S}/><circle cx="{cx}" cy="{cy}" r="4.2" fill="{STEEL}" {T}/>'
            f'<path d="M{cx} {cy - 9}v18M{cx - 9} {cy}h18" stroke="{STEEL}" stroke-width="1.6" opacity=".75"/>')


ART: dict[str, dict] = {
    # Phone with a message popping up
    "electronics": {
        "base": shadow(60, 26) + f'<g transform="rotate(-9 60 46)"><rect x="42" y="14" width="36" height="64" rx="7" fill="{INK}" {S}/>'
                f'<rect x="46" y="20" width="28" height="48" rx="3" fill="{SKY}"/><rect x="49" y="24" width="22" height="11" rx="2" fill="{WHITE}" opacity=".9"/>'
                f'<rect x="49" y="39" width="14" height="4" rx="2" fill="{WHITE}" opacity=".6"/><rect x="49" y="46" width="18" height="4" rx="2" fill="{WHITE}" opacity=".6"/>'
                f'<rect x="49" y="55" width="22" height="9" rx="2" fill="{SUN}" opacity=".9"/><rect x="55" y="71" width="10" height="3" rx="1.5" fill="{WHITE}" opacity=".5"/></g>',
        "parts": [
            part("pop", f'<path d="M80 8h20a5 5 0 0 1 5 5v9a5 5 0 0 1-5 5H89l-6 5v-5h-3a5 5 0 0 1-5-5v-9a5 5 0 0 1 5-5z" fill="{SUN}" {S}/>'
                        f'<circle cx="85" cy="17.5" r="1.7" fill="currentColor"/><circle cx="90" cy="17.5" r="1.7" fill="currentColor"/><circle cx="95" cy="17.5" r="1.7" fill="currentColor"/>',
                 82, 30, 2.8),
        ],
    },
    # Washing machine, water turning in the drum
    "appliances": {
        "base": shadow(60, 28) + f'<rect x="34" y="12" width="52" height="68" rx="6" fill="{ICE}" {S}/><path d="M34 27h52" {S}/>'
                f'<circle cx="43" cy="19.5" r="3" fill="{SUN}" {T}/><rect x="53" y="17.5" width="20" height="4" rx="2" fill="{SKY}"/>'
                f'<circle cx="60" cy="53" r="19" fill="{STEEL}" {S}/><circle cx="60" cy="53" r="14" fill="{SKY2}" {S}/>',
        "parts": [
            part("spin", f'<path d="M48 55c4-6 9 2 14-3s7 2 10 0" fill="none" stroke="{WHITE}" stroke-width="2.4" stroke-linecap="round" opacity=".9"/>'
                         f'<circle cx="55" cy="46" r="2.2" fill="{WHITE}" opacity=".85"/><circle cx="66" cy="60" r="1.7" fill="{WHITE}" opacity=".8"/>'
                         f'<path d="M63 44c3-1 6 1 5 4" fill="none" stroke="{SUN}" stroke-width="3" stroke-linecap="round"/>',
                 60, 53, 3.2),
        ],
    },
    # Car with turning wheels and a pattern stripe
    "transport": {
        "base": shadow(60, 44) + f'<path d="M16 64v-9c0-4 3-6 7-7l13-2 10-12c2-2 4-3 7-3h24c3 0 5 1 7 3l9 11 9 2c4 1 6 4 6 8v9c0 2-2 4-4 4H20c-2 0-4-2-4-4z" fill="{SKY}" {S}/>'
                f'<path d="M50 34h11v12H40z" fill="{ICE}" {S}/><path d="M66 34h11c2 0 3 1 4 2l7 10H66z" fill="{ICE}" {S}/>'
                f'<path d="M64 47v17" {S}/><circle cx="99" cy="55" r="3" fill="{SUN}" {T}/><path d="M22 57h76" stroke="{SUN}" stroke-width="2.6" stroke-linecap="round"/>'
                + curl(46, 60, INK, .8) + curl(82, 60, INK, .8),
        "parts": [
            part("spin", wheel(36, 67), 36, 67, 1.1),
            part("spin", wheel(88, 67), 88, 67, 1.1),
        ],
    },
    # Tower and a small house; windows light up
    "realty": {
        "base": shadow(62, 38) + f'<rect x="30" y="14" width="36" height="66" rx="3" fill="{SKY2}" {S}/>'
                + "".join(f'<rect x="{x}" y="{y}" width="8" height="7" rx="1.5" fill="{ICE}" opacity=".85"/>'
                          for x in (36, 52) for y in (21, 33, 45, 57) if (x, y) not in ((52, 33), (36, 57)))
                + f'<path d="M30 14l18-8 18 8" fill="{SKY}" {S}/>'
                f'<rect x="68" y="44" width="28" height="36" fill="{SUN}" {S}/><path d="M64 46l18-15 18 15z" fill="{CORAL}" {S}/>'
                f'<rect x="78" y="62" width="9" height="18" rx="1.5" fill="{INK}" {T}/>' + curl(82, 52, WHITE, .9),
        "parts": [
            part("blink", f'<rect x="52" y="33" width="8" height="7" rx="1.5" fill="{SUN}"/>', 56, 36, 3.4),
            part("blink", f'<rect x="36" y="57" width="8" height="7" rx="1.5" fill="{SUN}"/>', 40, 60, 3.4, 1.7),
        ],
    },
    # Pot with an ornament and a plant swaying
    "home": {
        "base": shadow(60, 24) + f'<path d="M44 58h32l-4 22H48z" fill="{CORAL}" {S}/><rect x="41" y="52" width="38" height="8" rx="3" fill="{CORAL2}" {S}/>'
                + curl(60, 68, WHITE, 1),
        "parts": [
            part("swing", f'<path d="M60 52V26" {S}/><path d="M60 42c-12 0-18-6-20-14 10 0 18 4 20 14z" fill="{MINT}" {S}/>'
                          f'<path d="M60 34c10-2 16-8 16-16-10 1-16 6-16 16z" fill="{MINT2}" {S}/><circle cx="60" cy="21" r="6" fill="{SUN}" {S}/>'
                          f'<circle cx="60" cy="21" r="2.2" fill="{CORAL}"/>',
                 60, 54, 3.0, a=6),
        ],
    },
    # Sofa with a cushion that settles
    "furniture": {
        "base": shadow(60, 44) + f'<rect x="22" y="32" width="76" height="28" rx="10" fill="{VIOLET2}" {S}/><rect x="18" y="52" width="84" height="18" rx="7" fill="{VIOLET}" {S}/>'
                f'<rect x="12" y="44" width="15" height="28" rx="6" fill="{VIOLET}" {S}/><rect x="93" y="44" width="15" height="28" rx="6" fill="{VIOLET}" {S}/>'
                f'<path d="M26 72v7M94 72v7" {S}/>' + curl(76, 42, SUN, 1) + curl(92, 42, SUN, 1),
        "parts": [
            part("bob", f'<rect x="34" y="38" width="24" height="17" rx="5" fill="{SUN}" {S} transform="rotate(-8 46 46)"/><path d="M40 46h12" stroke="{CORAL}" stroke-width="2" stroke-linecap="round" transform="rotate(-8 46 46)"/>',
                 46, 54, 2.6, dy=-3),
        ],
    },
    # Hammer striking a nail
    "repair": {
        "base": shadow(60, 38) + f'<rect x="20" y="66" width="80" height="12" rx="3" fill="{WOOD}" {S}/><path d="M28 72h18M58 74h16M80 70h10" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" opacity=".3"/>'
                f'<rect x="73" y="55" width="4" height="12" fill="{STEEL}" {T}/><rect x="69" y="53" width="12" height="3" rx="1.2" fill="{STEEL}" {T}/>',
        "parts": [
            part("hammer", f'<g transform="rotate(55 32 64)"><rect x="29" y="26" width="6" height="40" rx="3" fill="{SUN}" {S}/><rect x="20" y="16" width="26" height="12" rx="3" fill="{INK}" {S}/></g>',
                 32, 64, 1.6),
        ],
    },
    # Shirt on a hanger, swaying
    "clothes": {
        "base": shadow(60, 24),
        "parts": [
            part("swing", f'<path d="M60 16c0-7 8-7 8-2 0 3-4 4-8 7" fill="none" {S}/><path d="M60 21L30 32h60z" fill="none" {S}/>'
                          f'<path d="M40 31l-17 10 7 13 10-5v29h40V49l10 5 7-13-17-10c-2 6-9 9-20 9s-18-3-20-9z" fill="{CORAL}" {S}/>'
                          f'<rect x="40" y="62" width="40" height="5" fill="{SUN}"/>' + curl(60, 52, SUN, 1.1),
                 60, 12, 3.2, a=5),
        ],
    },
    # Perfume and lipstick with twinkling sparkles
    "beauty": {
        "base": shadow(60, 30) + f'<rect x="38" y="40" width="30" height="38" rx="8" fill="{PINK}" {S}/><rect x="47" y="32" width="12" height="8" fill="{STEEL}" {S}/>'
                f'<rect x="44" y="22" width="18" height="11" rx="3" fill="{SUN}" {S}/><rect x="44" y="52" width="18" height="12" rx="2" fill="{WHITE}" opacity=".85"/>'
                + curl(53, 58, CORAL, .8)
                + f'<rect x="76" y="56" width="12" height="22" rx="2" fill="{INK}" {S}/><path d="M77 56v-8l10-6v14z" fill="{CORAL}" {S}/>',
        "parts": [
            part("twinkle", star(28, 30), 28, 30, 2.2),
            part("twinkle", star(94, 28, 6), 94, 28, 2.2, .7),
            part("twinkle", star(84, 14, 4.5, WHITE), 84, 14, 2.2, 1.4),
        ],
    },
    # Rocking duck
    "kids": {
        "base": shadow(62, 34, 84),
        "parts": [
            part("swing", f'<path d="M24 74c22 11 56 11 78 0" fill="none" {S} stroke-width="4"/><path d="M48 70v7M76 70v7" {S}/>'
                          f'<path d="M30 54c0-12 12-18 26-16 8 1 12-6 12-12 0-8 6-12 12-12s12 5 12 12c0 6-4 10-8 12 6 4 8 10 8 16 0 10-12 18-30 18S30 66 30 54z" fill="{SUN}" {S}/>'
                          f'<path d="M44 55c6-7 17-7 21 0-6 6-15 6-21 0z" fill="{SUN2}" {S}/><circle cx="82" cy="25" r="2.3" fill="currentColor"/>'
                          f'<path d="M91 29l10 2-10 5z" fill="{CORAL}" {S}/>' + curl(54, 64, CORAL, .9),
                 62, 86, 2.4, a=7),
        ],
    },
    # Dumbbell being lifted, ball bouncing
    "sport": {
        "base": shadow(48, 30) + shadow(88, 12),
        "parts": [
            part("bob", f'<rect x="28" y="40" width="40" height="5" rx="2" fill="{STEEL}" {S}/><rect x="20" y="29" width="10" height="27" rx="3" fill="{INK}" {S}/>'
                        f'<rect x="66" y="29" width="10" height="27" rx="3" fill="{INK}" {S}/><rect x="30" y="33" width="5" height="19" rx="2" fill="{SKY}" {S}/>'
                        f'<rect x="61" y="33" width="5" height="19" rx="2" fill="{SKY}" {S}/>',
                 48, 42, 2.0, dy=-6),
            part("bounce", f'<circle cx="88" cy="66" r="12" fill="{CORAL}" {S}/><path d="M76 66h24M88 54v24M79 57c5 5 5 13 0 18M97 57c-5 5-5 13 0 18" fill="none" {T}/>',
                 88, 78, .9, dy=-14),
        ],
    },
    # Open book with notes floating up
    "hobby": {
        "base": shadow(60, 40) + f'<path d="M60 40c-10-6-24-7-38-4v40c14-3 28-2 38 4z" fill="{WHITE}" {S}/><path d="M60 40c10-6 24-7 38-4v40c-14-3-28-2-38 4z" fill="{ICE}" {S}/>'
                f'<path d="M20 78c14-3 28-2 40 5 12-7 26-8 40-5" fill="none" stroke="{SKY2}" stroke-width="4" stroke-linecap="round"/>'
                f'<path d="M30 48c8-1 16 0 22 2M30 56c8-1 16 0 22 2M30 64c8-1 16 0 22 2M68 50c6-2 14-3 22-2M68 58c6-2 14-3 22-2" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" opacity=".3"/>',
        "parts": [
            part("float", f'<path d="M78 14v14" {S}/><ellipse cx="74.5" cy="28" rx="4.2" ry="3.2" fill="{VIOLET}" {S}/><path d="M78 14l8 2v5l-8-2z" fill="{VIOLET}" {S}/>', 76, 28, 3.0),
            part("float", f'<path d="M46 18v12" {S}/><ellipse cx="42.5" cy="30" rx="4.2" ry="3.2" fill="{SUN}" {S}/>', 44, 30, 3.0, 1.5),
        ],
    },
    # Cat with a swinging tail
    "pets": {
        "base": shadow(60, 28) + f'<path d="M40 80c-4-18 2-34 18-34s22 16 18 34z" fill="{SUN2}" {S}/>'
                f'<path d="M48 60c4 2 8 2 11 0M50 68c4 2 8 2 11 0" stroke="{CORAL}" stroke-width="2" stroke-linecap="round"/>'
                f'<path d="M46 28l-3-15 11 8zM70 28l3-15-11 8z" fill="{SUN}" {S}/><circle cx="58" cy="36" r="14" fill="{SUN}" {S}/>'
                f'<ellipse cx="53" cy="35" rx="1.9" ry="2.7" fill="currentColor"/><ellipse cx="63" cy="35" rx="1.9" ry="2.7" fill="currentColor"/>'
                f'<path d="M56.5 41h3l-1.5 2z" fill="{CORAL}"/><path d="M44 40h7M44 44l7-1M65 40h7M65 43l7 1" stroke="currentColor" stroke-width="1.2" stroke-linecap="round" opacity=".5"/>'
                f'<path d="M47 49c7 4 15 4 22 0" fill="none" stroke="{SKY}" stroke-width="3" stroke-linecap="round"/><circle cx="58" cy="52" r="2.6" fill="{SUN}" {T}/>',
        "parts": [
            part("swing", f'<path d="M74 76c10 0 16-6 16-14s-6-12-10-10" fill="none" stroke="currentColor" stroke-width="8.4" stroke-linecap="round"/>'
                          f'<path d="M74 76c10 0 16-6 16-14s-6-12-10-10" fill="none" stroke="{SUN2}" stroke-width="4.4" stroke-linecap="round"/>',
                 74, 76, 1.8, a=14),
        ],
    },
    # Paint roller going up and down a wall
    "services": {
        "base": shadow(60, 38) + f'<rect x="22" y="16" width="76" height="62" rx="4" fill="{ICE}" {S}/><rect x="23.2" y="17.2" width="30" height="59.6" fill="{SKY}" opacity=".85"/>'
                + curl(36, 66, WHITE, 1) + curl(36, 30, WHITE, 1),
        "parts": [
            part("slide", f'<rect x="38" y="20" width="32" height="12" rx="4" fill="{SKY}" {S}/><path d="M70 26h12v14H66v6" fill="none" {S}/><rect x="63" y="45" width="6" height="26" rx="3" fill="{SUN}" {S}/>',
                 54, 26, 2.6, dy=22),
        ],
    },
    # Briefcase with growing bars behind
    "business": {
        "base": shadow(60, 36) + f'<path d="M50 50v-6c0-3 2-4 4-4h12c2 0 4 1 4 4v6" fill="none" {S}/>',
        "parts": [
            part("grow", f'<rect x="38" y="30" width="9" height="20" fill="{MINT}" {S}/>', 42, 50, 2.6),
            part("grow", f'<rect x="55" y="20" width="9" height="30" fill="{SKY}" {S}/>', 60, 50, 2.6, .3),
            part("grow", f'<rect x="72" y="12" width="9" height="38" fill="{SUN}" {S}/>', 76, 50, 2.6, .6),
            part("still", f'<rect x="32" y="48" width="56" height="32" rx="5" fill="{INK}" {S}/><path d="M33 62h54" stroke="{SUN}" stroke-width="2"/>'
                          f'<rect x="56" y="58" width="8" height="7" rx="1.5" fill="{SUN}" {T}/>', 60, 64, 1),
        ],
    },
    # Gift whose lid hops
    "free": {
        "base": shadow(60, 30) + f'<rect x="36" y="44" width="48" height="36" rx="4" fill="{CORAL}" {S}/><rect x="56" y="45.2" width="8" height="33.6" fill="{SUN}"/>'
                + curl(46, 62, WHITE, 1) + curl(74, 62, WHITE, 1),
        "parts": [
            part("hop", f'<rect x="32" y="34" width="56" height="12" rx="3" fill="{CORAL2}" {S}/><rect x="56" y="35.2" width="8" height="9.6" fill="{SUN}"/>'
                        f'<path d="M60 34c-8-10-18-8-14-2 4 4 10 3 14 2zM60 34c8-10 18-8 14-2-4 4-10 3-14 2z" fill="{SUN}" {S}/>',
                 60, 46, 2.4, dy=-7),
            part("twinkle", star(94, 30, 5), 94, 30, 2.4, .6),
        ],
    },
    # Parcel box
    "other": {
        "base": shadow(60, 30),
        "parts": [
            part("bob", f'<path d="M34 40l26-12 26 12v30L60 82 34 70z" fill="{WOOD}" {S}/><path d="M34 40l26 12 26-12M60 52v30" fill="none" {S}/>'
                        f'<path d="M47 34l26 12v8" fill="none" stroke="{SUN}" stroke-width="3" stroke-linecap="round"/>', 60, 80, 2.8, dy=-4),
        ],
    },
}

VIEW = "0 0 120 90"


def web_svg(slug: str) -> str:
    a = ART[slug]
    parts = []
    for p in a["parts"]:
        style = f"--ox:{p['ox']}px;--oy:{p['oy']}px;--d:{p['dur']}s;--dl:{p['delay']}s"
        if "a" in p:
            style += f";--a:{p['a']}deg"
        if "dy" in p:
            style += f";--dy:{p['dy']}px"
        parts.append(f'<g class="ca-m ca-{p["kind"]}" style="{style}">{p["svg"]}</g>')
    return (f'<svg class="ca" viewBox="{VIEW}" aria-hidden="true" focusable="false">{a["base"]}{"".join(parts)}</svg>')


def write_web() -> None:
    lines = ["{# Generated by tools/gen_category_art.py: animated category illustrations. Do not edit by hand. #}",
             "{% macro cat_art(slug) -%}"]
    first = True
    for slug in ART:
        lines.append(("{%- if" if first else "{%- elif") + f' slug == "{slug}" -%}}' + web_svg(slug))
        first = False
    lines.append('{%- else -%}' + web_svg("other") + "{%- endif -%}")
    lines.append("{%- endmacro %}")
    (ROOT / "backend/app/templates/partials/category_art.html").write_text("\n".join(lines) + "\n", encoding="utf-8")


CSS = """/* Generated by tools/gen_category_art.py. Motion of the category illustrations (ADR-0008). */
.ca { display: block; width: 100%; height: auto; overflow: visible; color: var(--text); }
.ca-m { transform-box: view-box; transform-origin: var(--ox) var(--oy); animation-duration: var(--d); animation-delay: var(--dl);
  animation-iteration-count: infinite; animation-timing-function: ease-in-out; will-change: transform; }
.ca-spin { animation-name: ca-spin; animation-timing-function: linear; }
.ca-swing { animation-name: ca-swing; }
.ca-bob { animation-name: ca-bob; }
.ca-hop { animation-name: ca-hop; }
.ca-bounce { animation-name: ca-bounce; animation-timing-function: cubic-bezier(.3, 0, .7, 1); }
.ca-pop { animation-name: ca-pop; }
.ca-blink { animation-name: ca-blink; }
.ca-twinkle { animation-name: ca-twinkle; }
.ca-float { animation-name: ca-float; animation-timing-function: ease-out; }
.ca-slide { animation-name: ca-slide; }
.ca-grow { animation-name: ca-grow; }
.ca-hammer { animation-name: ca-hammer; }
.ca-still { animation: none; }
@keyframes ca-spin { to { transform: rotate(360deg); } }
@keyframes ca-swing { 0%, 100% { transform: rotate(calc(var(--a) * -1)); } 50% { transform: rotate(var(--a)); } }
@keyframes ca-bob { 0%, 100% { transform: none; } 50% { transform: translateY(var(--dy)); } }
@keyframes ca-hop { 0%, 55%, 100% { transform: none; } 70% { transform: translateY(var(--dy)) rotate(-4deg); } 85% { transform: translateY(calc(var(--dy) * .3)) rotate(2deg); } }
@keyframes ca-bounce { 0%, 100% { transform: scale(1.08, .9); } 15% { transform: none; } 50% { transform: translateY(var(--dy)); } 85% { transform: none; } }
@keyframes ca-pop { 0%, 100% { transform: scale(.88); opacity: .85; } 40% { transform: scale(1.06); opacity: 1; } 60% { transform: scale(1); } }
@keyframes ca-blink { 0%, 40%, 100% { opacity: .2; } 50%, 90% { opacity: 1; } }
@keyframes ca-twinkle { 0%, 100% { transform: scale(.45); opacity: .35; } 50% { transform: scale(1.1); opacity: 1; } }
@keyframes ca-float { 0% { transform: translateY(6px); opacity: 0; } 25% { opacity: 1; } 100% { transform: translateY(-12px); opacity: 0; } }
@keyframes ca-slide { 0%, 100% { transform: none; } 50% { transform: translateY(var(--dy)); } }
@keyframes ca-grow { 0%, 100% { transform: scaleY(.55); } 50% { transform: none; } }
@keyframes ca-hammer { 0%, 100% { transform: rotate(-22deg); } 55% { transform: rotate(-22deg); } 70% { transform: rotate(8deg); } 76% { transform: rotate(2deg); } 82% { transform: rotate(8deg); } }

/* Hover and keyboard focus: the picture lifts and everything moves twice as fast */
.cat__art { display: block; width: 100%; max-width: 132px; margin: -4px 0 6px -6px; transition: transform .45s var(--ease); }
.cat:hover .cat__art, .cat:focus-visible .cat__art { transform: translateY(-4px) scale(1.07) rotate(-2deg); }
.cat:hover .ca-m, .cat:focus-visible .ca-m { animation-duration: calc(var(--d) / 2); }
.catgroup__art { display: block; width: 64px; flex: none; }
.catgroup h2 .catgroup__art svg { width: 64px; height: auto; color: var(--text); }
.catgroup:hover .ca-m { animation-duration: calc(var(--d) / 2); }

/* Not on screen yet, a weak device or reduced motion: the pictures stand still */
.is-lite .ca-m:not(.ca-still) { animation-iteration-count: 2; }
@media (prefers-reduced-motion: reduce) {
  .ca-m { animation: none !important; }
  .ca-float, .ca-twinkle, .ca-blink { opacity: 1; }
  .cat__art, .cat:hover .cat__art { transition: none; transform: none; }
}
"""


def write_css() -> None:
    (ROOT / "backend/app/static/css/category-art.css").write_text(CSS, encoding="utf-8")


def dart_str(s: str) -> str:
    return "'" + s.replace("\\", "\\\\").replace("'", "\\'").replace("$", "\\$") + "'"


def write_dart() -> None:
    out = ["// Generated by tools/gen_category_art.py: the category illustrations of the website, for Flutter.",
           "// Do not edit by hand.", "",
           "class ArtPart {",
           "  const ArtPart(this.kind, this.svg, this.ox, this.oy, this.dur, {this.delay = 0, this.amp = 0});",
           "  final String kind, svg;",
           "  /// Pivot in the 120x90 view box, duration and delay in seconds, amplitude in degrees or view-box units.",
           "  final double ox, oy, dur, delay, amp;",
           "}", "",
           "class ArtSpec {",
           "  const ArtSpec(this.base, this.parts);",
           "  final String base;",
           "  final List<ArtPart> parts;",
           "}", "",
           "const artViewWidth = 120.0;", "const artViewHeight = 90.0;", "",
           "String artSvg(String body) => '<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"" + VIEW + "\">$body</svg>';", "",
           "const categoryArt = <String, ArtSpec>{"]
    for slug, a in ART.items():
        out.append(f"  '{slug}': ArtSpec(")
        out.append(f"    {dart_str(a['base'])},")
        out.append("    [")
        for p in a["parts"]:
            amp = p.get("a", p.get("dy", 0))
            out.append(f"      ArtPart('{p['kind']}', {dart_str(p['svg'])}, {float(p['ox'])}, {float(p['oy'])}, {float(p['dur'])}, "
                       f"delay: {float(p['delay'])}, amp: {float(amp)}),")
        out.append("    ],")
        out.append("  ),")
    out.append("};")
    (ROOT / "mobile/lib/category_art_data.dart").write_text("\n".join(out) + "\n", encoding="utf-8")


if __name__ == "__main__":
    write_web()
    write_css()
    write_dart()
    print("category art:", ", ".join(ART), json.dumps(len(ART)))
