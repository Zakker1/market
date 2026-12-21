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
    # Electronics sub-categories, so headphones, a laptop or a TV do not all show the same phone
    # Laptop with a blinking cursor on the screen
    "laptops": {
        "base": shadow(60, 44) + f'<rect x="28" y="14" width="64" height="44" rx="5" fill="{INK}" {S}/>'
                f'<rect x="33" y="19" width="54" height="34" rx="2.5" fill="{SKY}"/><rect x="37" y="23" width="26" height="5" rx="2.5" fill="{WHITE}" opacity=".9"/>'
                f'<rect x="37" y="32" width="38" height="4" rx="2" fill="{WHITE}" opacity=".6"/><rect x="37" y="40" width="30" height="4" rx="2" fill="{WHITE}" opacity=".6"/>'
                f'<path d="M24 58h72l8 13a3 3 0 0 1-2.6 4.5H18.6A3 3 0 0 1 16 71z" fill="{STEEL}" {S}/>'
                f'<rect x="51" y="65" width="18" height="5" rx="2" fill="{WHITE}" {T}/>',
        "parts": [
            part("blink", f'<rect x="69" y="40" width="7" height="4" rx="1.5" fill="{SUN}"/>', 72, 42, 1.6),
            part("twinkle", star(98, 14, 6), 98, 14, 2.4, .5),
        ],
    },
    # Television with a sunny picture
    "tv": {
        "base": shadow(60, 34) + f'<path d="M48 81l7-9M72 81l-7-9" {S}/>'
                f'<rect x="16" y="12" width="88" height="60" rx="6" fill="{INK}" {S}/><rect x="21" y="17" width="78" height="48" rx="3" fill="{SKY}"/>'
                f'<path d="M21 56c9-9 18-11 27-4 8 6 14-8 26-6 10 2 17 6 25 10v6a3 3 0 0 1-3 3H24a3 3 0 0 1-3-3z" fill="{MINT}"/>'
                f'<path d="M21 60c12-5 22-3 32 1s25 2 46-1v2a3 3 0 0 1-3 3H24a3 3 0 0 1-3-3z" fill="{MINT2}"/>',
        "parts": [
            part("bob", f'<circle cx="80" cy="31" r="7" fill="{SUN}"/>', 80, 31, 3, dy=-3),
            part("twinkle", star(40, 28, 4.5, WHITE), 40, 28, 2.6, .8),
        ],
    },
    # Headphones with notes rising
    "audio": {
        "base": shadow(60, 30) + f'<path d="M32 56V46a28 28 0 0 1 56 0v10" fill="none" stroke="currentColor" stroke-width="6" stroke-linecap="round"/>'
                f'<path d="M32 56V46a28 28 0 0 1 56 0v10" fill="none" stroke="{VIOLET2}" stroke-width="2.4" stroke-linecap="round"/>'
                f'<rect x="22" y="50" width="17" height="28" rx="7" fill="{VIOLET}" {S}/><rect x="81" y="50" width="17" height="28" rx="7" fill="{VIOLET}" {S}/>'
                f'<rect x="35" y="54" width="7" height="20" rx="3" fill="{INK}" {T}/><rect x="78" y="54" width="7" height="20" rx="3" fill="{INK}" {T}/>',
        "parts": [
            part("float", f'<path d="M58 40V26l10-3v14" fill="none" {S}/><circle cx="55" cy="40" r="3.6" fill="{SUN}" {T}/><circle cx="65" cy="37" r="3.6" fill="{SUN}" {T}/>', 60, 34, 2.8),
        ],
    },
    # Game controller with blinking buttons
    "gaming": {
        "base": shadow(60, 38) + f'<path d="M36 30h48c10 0 16 8 18 20l3 16c1 7-7 12-13 6l-9-9H37l-9 9c-6 6-14 1-13-6l3-16c2-12 8-20 18-20z" fill="{INK}" {S}/>'
                f'<path d="M34 41v12M28 47h12" stroke="{WHITE}" stroke-width="4" stroke-linecap="round"/>'
                f'<circle cx="54" cy="52" r="3" fill="{STEEL}"/><circle cx="66" cy="52" r="3" fill="{STEEL}"/>',
        "parts": [
            part("blink", f'<circle cx="86" cy="42" r="4" fill="{SUN}"/>', 86, 42, 2.2),
            part("blink", f'<circle cx="78" cy="49" r="4" fill="{CORAL}"/>', 78, 49, 2.2, .55),
            part("blink", f'<circle cx="94" cy="49" r="4" fill="{MINT}"/>', 94, 49, 2.2, 1.1),
            part("blink", f'<circle cx="86" cy="56" r="4" fill="{SKY}"/>', 86, 56, 2.2, 1.65),
        ],
    },
    # Camera with a flash
    "photo": {
        "base": shadow(60, 38) + f'<path d="M44 26l5-8h22l5 8h20a5 5 0 0 1 5 5v40a5 5 0 0 1-5 5H24a5 5 0 0 1-5-5V31a5 5 0 0 1 5-5z" fill="{STEEL}" {S}/>'
                f'<path d="M19 38h82" {T}/><circle cx="60" cy="52" r="17" fill="{INK}" {S}/><circle cx="60" cy="52" r="11" fill="{SKY}" {S}/>'
                f'<circle cx="55" cy="47" r="3.5" fill="{WHITE}" opacity=".85"/><rect x="26" y="30" width="10" height="5" rx="2" fill="{CORAL}"/>',
        "parts": [
            part("twinkle", star(90, 16, 7), 90, 16, 2.2),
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

# ---------------------------------------------------------------------------------------------------------------
# Scenes of the home page blocks (directions and perks), 160x110 view box, same style and motion kinds.
SCENE_VIEW = "0 0 160 110"


# Optical size (Dec 2026): the drawings fill their 120x90 box differently (the cat is 58x73, the car 92x55),
# so side by side some looked bigger than others. Each one gets its own view box so that every drawing has the
# same visual weight (same sqrt(width*height)) and stays centred. Boxes measured with SVG getBBox() in Chromium
# (shadow included); re-measure after changing a drawing: tools/gen_category_art.py --measure is not automated,
# see docs/JOURNAL.md 21.12.2026.
BBOX: dict[str, tuple[float, float, float, float]] = {k: tuple(v) for k, v in __import__("json").loads('{"electronics":[34,8,71,78],"appliances":[32,12,56,74],"transport":[16,31,92,55],"realty":[24,6,76,80],"home":[36,15,48,71],"furniture":[12,32,96,54],"repair":[20,26.6,80,59.4],"clothes":[23,10.5,74,75.5],"beauty":[21,9.5,79,76.5],"kids":[24,14,78,74],"sport":[18,29,82,57],"hobby":[20,14,80,72],"pets":[32,13,58,73],"services":[22,16,76,70],"business":[24,12,72,74],"free":[30,25,69,61],"other":[30,28,60,58],"laptops":[15.6,8,88.8,78],"tv":[16,12,88,74],"audio":[22,18,76,68],"gaming":[14.9,30,90.2,56],"photo":[19,9,82,77]}').items()}
OPTICAL = 68.0  # target sqrt(width*height) in view-box units


def fit_view(slug: str) -> str:
    if slug not in BBOX:
        return VIEW
    x, y, w, h = BBOX[slug]
    k = min(OPTICAL / (w * h) ** .5, 106 / w, 80 / h)
    vw, vh = 120 / k, 90 / k
    cx, cy = x + w / 2, y + h / 2
    return f"{cx - vw / 2:.1f} {cy - vh / 2:.1f} {vw:.1f} {vh:.1f}"
TXT = 'font-family="Onest, sans-serif" font-weight="800" text-anchor="middle"'


def tag(x: float, y: float, color: str = SUN) -> str:
    """Price tag with the tenge sign hanging from (x, y)."""
    return (f'<path d="M{x} {y}v8" {T}/><path d="M{x - 11} {y + 14}l11-7 11 7v20a3 3 0 0 1-3 3h-16a3 3 0 0 1-3-3z" fill="{color}" {S}/>'
            f'<circle cx="{x}" cy="{y + 13}" r="1.8" fill="currentColor"/>'
            f'<text x="{x}" y="{y + 31}" font-size="13" fill="{INK}" {TXT}>₸</text>')


def scallops(x: float, y: float, n: int, w: float) -> str:
    out = []
    for i in range(n):
        c = CORAL if i % 2 == 0 else WHITE
        out.append(f'<path d="M{x + i * w} {y}a{w / 2} 8 0 0 0 {w} 0z" fill="{c}" {T}/>')
    return "".join(out)


SCENES: dict[str, dict] = {
    # Sale: a market stall, a price tag swinging under the awning, steam over the kettle
    "sale": {
        "base": shadow(80, 62, 102) + f'<path d="M30 64V26M130 64V26" {S}/>'
                f'<rect x="22" y="14" width="116" height="12" rx="3" fill="{CORAL}" {S}/>' + scallops(22, 26, 5, 23.2)
                + f'<path d="M38 56c0-9 6-14 14-14s14 5 14 14z" fill="{SKY}" {S}/><path d="M46 42c0-4 12-4 12 0" fill="{SKY2}" {S}/>'
                f'<path d="M66 50l9-6" stroke="currentColor" stroke-width="4.4" stroke-linecap="round"/><path d="M66 50l9-6" stroke="{SKY}" stroke-width="2" stroke-linecap="round"/>'
                f'<rect x="84" y="38" width="32" height="20" rx="4" fill="{VIOLET}" {S}/><circle cx="94" cy="48" r="5" fill="{INK}" {T}/>'
                f'<rect x="103" y="44" width="9" height="3" rx="1.5" fill="{WHITE}"/><rect x="103" y="50" width="6" height="3" rx="1.5" fill="{WHITE}"/>'
                f'<path d="M110 38l6-9" {T}/>'
                f'<rect x="20" y="58" width="120" height="38" rx="5" fill="{WOOD}" {S}/><path d="M21.2 68h117.6" stroke="{SUN}" stroke-width="4"/>'
                + curl(48, 84, CORAL, 1.1) + curl(80, 84, CORAL, 1.1) + curl(112, 84, CORAL, 1.1),
        "parts": [
            part("swing", tag(124, 26), 124, 26, 2.6, a=10),
            part("float", f'<path d="M77 38c-3-4 3-6 0-10" fill="none" stroke="{SKY2}" stroke-width="2.2" stroke-linecap="round"/>', 77, 38, 2.4),
            part("float", f'<path d="M82 40c-3-4 3-6 0-10" fill="none" stroke="{SKY2}" stroke-width="2.2" stroke-linecap="round"/>', 82, 40, 2.4, 1.2),
            part("twinkle", star(146, 44, 6), 146, 44, 2.2, .4),
        ],
    },
    # Buy: a request bubble with a budget, a magnifier over the listings, replies popping up
    "buy": {
        "base": shadow(80, 64, 102)
                + f'<path d="M12 14a8 8 0 0 1 8-8h60a8 8 0 0 1 8 8v26a8 8 0 0 1-8 8H34l-10 8v-8h-4a8 8 0 0 1-8-8z" fill="{WHITE}" {S}/>'
                f'<circle cx="26" cy="21" r="5" fill="none" {T}/><path d="M30 25l4 4" {T}/>'
                f'<rect x="38" y="16" width="38" height="5" rx="2.5" fill="currentColor" opacity=".35"/><rect x="38" y="25" width="26" height="5" rx="2.5" fill="currentColor" opacity=".2"/>'
                f'<rect x="20" y="34" width="34" height="9" rx="4.5" fill="{SUN}" {T}/><text x="37" y="41.6" font-size="8" fill="{INK}" {TXT}>₸ ₸ ₸</text>'
                + "".join(f'<rect x="{x}" y="66" width="34" height="30" rx="4" fill="{STEEL}" {S}/><rect x="{x + 5}" y="71" width="24" height="12" rx="2" fill="{c}"/>'
                          f'<rect x="{x + 5}" y="87" width="16" height="4" rx="2" fill="currentColor" opacity=".3"/>'
                          for x, c in ((22, SKY), (63, CORAL), (104, MINT))),
        "parts": [
            part("pop", f'<rect x="100" y="8" width="44" height="14" rx="7" fill="{MINT}" {T}/><circle cx="108" cy="15" r="3.2" fill="{WHITE}"/><rect x="114" y="13" width="24" height="4" rx="2" fill="{WHITE}" opacity=".85"/>', 100, 22, 3.0),
            part("pop", f'<rect x="108" y="27" width="44" height="14" rx="7" fill="{SKY}" {T}/><circle cx="116" cy="34" r="3.2" fill="{WHITE}"/><rect x="122" y="32" width="24" height="4" rx="2" fill="{WHITE}" opacity=".85"/>', 108, 41, 3.0, .5),
            part("pop", f'<rect x="100" y="46" width="44" height="14" rx="7" fill="{VIOLET}" {T}/><circle cx="108" cy="53" r="3.2" fill="{WHITE}"/><rect x="114" y="51" width="24" height="4" rx="2" fill="{WHITE}" opacity=".85"/>', 100, 60, 3.0, 1.0),
            part("slide", f'<circle cx="40" cy="76" r="13" fill="{ICE}" fill-opacity=".55" {S} stroke-width="3.2"/><path d="M49.5 85.5l10 10" stroke="currentColor" stroke-width="6" stroke-linecap="round"/>'
                          f'<path d="M50 86l9.5 9.5" stroke="{SUN}" stroke-width="2.6" stroke-linecap="round"/>', 40, 76, 3.6, dx=80),
        ],
    },
    # Exchange: two things swap places around a circle of arrows, a coin for the surcharge in the middle
    "exchange": {
        "base": shadow(80, 64, 102)
                + f'<path d="M40 38C52 18 108 18 120 38" fill="none" stroke="{SKY2}" stroke-width="3" stroke-linecap="round" stroke-dasharray="1 7"/>'
                f'<path d="M113 33l7 5 1-9" fill="none" stroke="{SKY2}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>'
                f'<path d="M120 88C108 108 52 108 40 88" fill="none" stroke="{CORAL}" stroke-width="3" stroke-linecap="round" stroke-dasharray="1 7"/>'
                f'<path d="M47 93l-7-5-1 9" fill="none" stroke="{CORAL}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>',
        "parts": [
            part("twinkle", f'<circle cx="80" cy="63" r="9" fill="{SUN}" {S}/><text x="80" y="67.5" font-size="12" fill="{INK}" {TXT}>₸</text>', 80, 63, 4.0, 2.0),
            part("swap", f'<rect x="22" y="52" width="36" height="24" rx="5" fill="{SKY}" {S}/><rect x="28" y="47" width="10" height="6" rx="2" fill="{SKY2}" {T}/>'
                         f'<circle cx="40" cy="64" r="8" fill="{INK}" {T}/><circle cx="40" cy="64" r="3.4" fill="{STEEL}"/><circle cx="52" cy="57" r="1.8" fill="{SUN}"/>',
                 40, 63, 4.0, sx=80, sy=-24),
            part("swap", f'<rect x="100" y="52" width="40" height="22" rx="11" fill="{VIOLET}" {S}/><path d="M110 59v8M106 63h8" stroke="{WHITE}" stroke-width="2.4" stroke-linecap="round"/>'
                         f'<circle cx="128" cy="60" r="2.4" fill="{SUN}"/><circle cx="133" cy="66" r="2.4" fill="{CORAL}"/>',
                 120, 63, 4.0, sx=-80, sy=24),
        ],
    },
    # Fair results: scales in balance with two equal listings, and a crossed-out crown
    "fair": {
        "base": shadow(80, 46, 102) + f'<path d="M80 30v64" {S} stroke-width="3.4"/><rect x="56" y="92" width="48" height="8" rx="4" fill="{INK}" {S}/>'
                f'<path d="M124 30l-3-17 10 8 7-12 7 12 10-8-3 17z" fill="{SUN}" {S}/><circle cx="138" cy="9" r="2.4" fill="{CORAL}" {T}/>'
                f'<path d="M118 34l40-30" stroke="currentColor" stroke-width="6.4" stroke-linecap="round"/><path d="M118 34l40-30" stroke="{CORAL}" stroke-width="3.2" stroke-linecap="round"/>' + curl(80, 84, SUN, 1),
        "parts": [
            part("swing", f'<rect x="28" y="30" width="104" height="6" rx="3" fill="{SKY2}" {S}/><circle cx="80" cy="30" r="5" fill="{SUN}" {S}/>'
                          f'<path d="M36 34l-12 30M36 34l12 30M124 34l-12 30M124 34l12 30" {T}/>'
                          f'<path d="M18 64h36a18 10 0 0 1-36 0z" fill="{SUN}" {S}/><path d="M106 64h36a18 10 0 0 1-36 0z" fill="{SUN}" {S}/>'
                          f'<rect x="27" y="50" width="18" height="14" rx="2" fill="{CORAL}" {T}/><rect x="31" y="53" width="10" height="5" rx="1" fill="{WHITE}" opacity=".85"/>'
                          f'<rect x="115" y="50" width="18" height="14" rx="2" fill="{MINT}" {T}/><rect x="119" y="53" width="10" height="5" rx="1" fill="{WHITE}" opacity=".85"/>',
                 80, 32, 3.4, a=4),
        ],
    },
    # Safety: a phone with an SMS code typing in, a shield, and a blurred spot instead of the exact address
    "safety": {
        "base": shadow(80, 60, 102) + f'<rect x="24" y="10" width="46" height="86" rx="8" fill="{INK}" {S}/><rect x="29" y="18" width="36" height="66" rx="3" fill="{ICE}"/>'
                f'<path d="M33 26a4 4 0 0 1 4-4h20a4 4 0 0 1 4 4v8a4 4 0 0 1-4 4H41l-5 4v-4h0a3 3 0 0 1-3-3z" fill="{SKY}"/>'
                f'<rect x="38" y="27" width="18" height="3" rx="1.5" fill="{WHITE}"/><rect x="38" y="32" width="11" height="3" rx="1.5" fill="{WHITE}" opacity=".7"/>'
                f'<rect x="33" y="52" width="28" height="13" rx="3" fill="{WHITE}" {T}/><rect x="42" y="88" width="10" height="3" rx="1.5" fill="{WHITE}" opacity=".5"/>'
                f'<circle cx="136" cy="82" r="15" fill="{SKY}" opacity=".22"/><circle cx="136" cy="82" r="15" fill="none" stroke="{SKY2}" stroke-width="1.8" stroke-dasharray="3 4"/>',
        "parts": [
            *[part("blink", f'<circle cx="{x}" cy="58.5" r="2.6" fill="{INK}"/>', x, 58.5, 2.8, d) for x, d in ((39, 0), (45.5, .3), (52, .6), (58.5, .9))],
            part("bob", f'<path d="M100 26l24 8v18c0 18-10 30-24 36-14-6-24-18-24-36V34z" fill="{MINT}" {S}/><path d="M100 32l18 6v14c0 14-8 23-18 28z" fill="{MINT2}" opacity=".55"/>'
                        f'<path d="M89 56l8 8 15-16" fill="none" stroke="{WHITE}" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>', 100, 88, 3.0, dy=-4),
            part("pop", f'<path d="M136 92c-7-8-10-13-10-17a10 10 0 0 1 20 0c0 4-3 9-10 17z" fill="{CORAL}" {S}/><circle cx="136" cy="75" r="3.4" fill="{WHITE}"/>', 136, 92, 2.6, .8),
        ],
    },
    # Price watch: the price line goes down, a tag shows the new price and a bell rings
    "price": {
        "base": shadow(76, 60, 102) + f'<rect x="12" y="18" width="96" height="74" rx="8" fill="{WHITE}" {S}/>'
                f'<path d="M22 36h76M22 52h76M22 68h76" stroke="currentColor" stroke-width="1.2" opacity=".15"/>'
                f'<path d="M22 34l18 6 16-2 18 18 22 10" fill="none" stroke="{CORAL}" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"/>'
                f'<path d="M22 34l18 6 16-2 18 18 22 10V84H22z" fill="{CORAL}" opacity=".12"/>'
                f'<circle cx="22" cy="34" r="3" fill="{WHITE}" {T}/><circle cx="40" cy="40" r="3" fill="{WHITE}" {T}/><circle cx="56" cy="38" r="3" fill="{WHITE}" {T}/><circle cx="74" cy="56" r="3" fill="{WHITE}" {T}/>',
        "parts": [
            part("pop", f'<circle cx="96" cy="66" r="5.5" fill="{CORAL}" {S}/>', 96, 66, 2.4),
            part("swing", tag(128, 52, MINT), 128, 52, 2.8, a=9),
            part("swing", f'<path d="M136 10v5" {S}/><path d="M124 36c0-14 4-21 12-21s12 7 12 21l3 4h-30z" fill="{SUN}" {S}/><circle cx="136" cy="43" r="3.6" fill="{SUN2}" {S}/>',
                 136, 10, 1.6, a=16),
        ],
    },
    # Two languages: «Сәлем» and «Привет» bubbles above one search line with a blinking cursor
    "lang": {
        "base": shadow(80, 64, 102)
                + f'<path d="M44 44c0 10 14 10 20 22M116 52c0 8-10 8-16 14" fill="none" stroke="currentColor" stroke-width="1.8" stroke-dasharray="2 5" stroke-linecap="round" opacity=".5"/>'
                f'<rect x="14" y="68" width="132" height="26" rx="13" fill="{WHITE}" {S}/><circle cx="30" cy="80" r="5" fill="none" {T}/><path d="M34 84l4 4" {T}/>'
                f'<text x="82" y="85" font-size="12" fill="{INK}" {TXT}>сәлем, привет</text>',
        "parts": [
            part("bob", f'<path d="M10 18a12 12 0 0 1 12-12h44a12 12 0 0 1 12 12 12 12 0 0 1-12 12H40l-8 8v-8h-10a12 12 0 0 1-12-12z" fill="{SKY}" {S}/>'
                        f'<text x="44" y="23" font-size="13" fill="{INK}" {TXT}>Сәлем</text>', 44, 38, 2.8, dy=-4),
            part("bob", f'<path d="M82 34a12 12 0 0 1 12-12h44a12 12 0 0 1 12 12 12 12 0 0 1-12 12h-10v8l-8-8H94a12 12 0 0 1-12-12z" fill="{SUN}" {S}/>'
                        f'<text x="116" y="39" font-size="13" fill="{INK}" {TXT}>Привет</text>', 116, 54, 2.8, 1.4, dy=-4),
            part("blink", f'<rect x="129" y="73" width="2.4" height="15" rx="1.2" fill="{SKY2}"/>', 130, 80, 1.1),
        ],
    },
}


def web_svg(slug: str, art: dict | None = None, view: str = VIEW) -> str:
    a = (art or ART)[slug]
    parts = []
    for p in a["parts"]:
        style = f"--ox:{p['ox']}px;--oy:{p['oy']}px;--d:{p['dur']}s;--dl:{p['delay']}s"
        if "a" in p:
            style += f";--a:{p['a']}deg"
        for k in ("dy", "dx", "sx", "sy"):
            if k in p:
                style += f";--{k}:{p[k]}px"
        parts.append(f'<g class="ca-m ca-{p["kind"]}" style="{style}">{p["svg"]}</g>')
    return (f'<svg class="ca" viewBox="{view}" aria-hidden="true" focusable="false">{a["base"]}{"".join(parts)}</svg>')


def write_web() -> None:
    lines = ["{# Generated by tools/gen_category_art.py: animated category illustrations. Do not edit by hand. #}",
             "{% macro cat_art(slug) -%}"]
    first = True
    for slug in ART:
        lines.append(("{%- if" if first else "{%- elif") + f' slug == "{slug}" -%}}' + web_svg(slug, view=fit_view(slug)))
        first = False
    lines.append('{%- else -%}' + web_svg("other", view=fit_view("other")) + "{%- endif -%}")
    lines.append("{%- endmacro %}")
    lines.append("{% macro scene_art(name) -%}")
    first = True
    for name in SCENES:
        lines.append(("{%- if" if first else "{%- elif") + f' name == "{name}" -%}}' + web_svg(name, SCENES, SCENE_VIEW))
        first = False
    lines.append("{%- endif -%}")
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
.ca-swap { animation-name: ca-swap; }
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
@keyframes ca-slide { 0%, 100% { transform: none; } 50% { transform: translate(var(--dx, 0px), var(--dy, 0px)); } }
@keyframes ca-swap { 0%, 12% { transform: none; } 20% { transform: translate(calc(var(--sx) * .15), calc(var(--sy) * .6)); } 28% { transform: translate(calc(var(--sx) * .5), var(--sy)); }
  36% { transform: translate(calc(var(--sx) * .85), calc(var(--sy) * .6)); } 44%, 62% { transform: translate(var(--sx), 0); }
  70% { transform: translate(calc(var(--sx) * .85), calc(var(--sy) * -.6)); } 78% { transform: translate(calc(var(--sx) * .5), calc(var(--sy) * -1)); }
  86% { transform: translate(calc(var(--sx) * .15), calc(var(--sy) * -.6)); } 94%, 100% { transform: none; } }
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
           "  const ArtPart(this.kind, this.svg, this.ox, this.oy, this.dur, {this.delay = 0, this.amp = 0, this.dx = 0});",
           "  final String kind, svg;",
           "  /// Pivot in the view box, duration and delay in seconds, amplitude in degrees or view-box units,",
           "  /// dx the horizontal travel (slide, swap).",
           "  final double ox, oy, dur, delay, amp, dx;",
           "}", "",
           "class ArtSpec {",
           "  const ArtSpec(this.base, this.parts, {this.width = 120, this.height = 90, this.x = 0, this.y = 0});",
           "  final String base;",
           "  /// View box: x, y, width, height (category drawings are fitted to the same optical size).",
           "  final double width, height, x, y;",
           "  final List<ArtPart> parts;",
           "}", "",
           "String artSvg(String body, double w, double h, [double x = 0, double y = 0]) => '<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"$x $y $w $h\">$body</svg>';", ""]

    def dump(name: str, art: dict, size: str) -> None:
        out.append(f"const {name} = <String, ArtSpec>{{")
        for slug, a in art.items():
            out.append(f"  '{slug}': ArtSpec(")
            out.append(f"    {dart_str(a['base'])},")
            out.append("    [")
            for p in a["parts"]:
                amp = p.get("a", p.get("dy", p.get("sy", 0)))
                dx = p.get("dx", p.get("sx", 0))
                out.append(f"      ArtPart('{p['kind']}', {dart_str(p['svg'])}, {float(p['ox'])}, {float(p['oy'])}, {float(p['dur'])}, "
                           f"delay: {float(p['delay'])}, amp: {float(amp)}, dx: {float(dx)}),")
            fit = "" if size else ", width: {2}, height: {3}, x: {0}, y: {1}".format(*fit_view(slug).split())
            out.append(f"    ]{size}{fit},")
            out.append("  ),")
        out.append("};")
        out.append("")

    dump("categoryArt", ART, "")
    dump("sceneArt", SCENES, ", width: 160, height: 110")
    (ROOT / "mobile/lib/category_art_data.dart").write_text("\n".join(out) + "\n", encoding="utf-8")


if __name__ == "__main__":
    write_web()
    write_css()
    write_dart()
    print("category art:", ", ".join(ART), json.dumps(len(ART)), "scenes:", ", ".join(SCENES))
