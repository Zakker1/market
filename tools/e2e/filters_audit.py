"""Every filter of the catalog, one by one: every category, every option, every range, every sort.

The forms are the real ones: the browser parses the page, the script sets one control, the browser serialises the form
exactly as a click on «Показать» would, and the listings that come back are compared with an independent check of the
database rows. Also covered: the chips that remove one filter, the region switch, direction tabs, subcategories,
the sort form (it must not lose a filter) and «Показать ещё».

Needs the site running on a development database filled by fill_listings.py:
    SAUDA_DATABASE_URL=sqlite:////tmp/s1/a.db python ../tools/e2e/filters_audit.py http://localhost:8011 [category ...] [1/4]
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import sys
import time
from datetime import UTC, datetime, timedelta

from playwright.sync_api import sync_playwright

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8011").rstrip("/")
ONLY = [a for a in sys.argv[2:] if "/" not in a]
SHARD = next((a for a in sys.argv[2:] if "/" in a), "1/1")  # 2/4: the second quarter of the categories
DB = os.environ["SAUDA_DATABASE_URL"].split("sqlite:///", 1)[1]

JS = r"""
async ({start, cases}) => {
  const parse = async (url, more) => {
    const r = await fetch(url, {credentials: "same-origin", headers: more ? {"x-requested-with": "fetch"} : {}});
    return {status: r.status, doc: new DOMParser().parseFromString(await r.text(), "text/html"), url: r.url};
  };
  const ids = (doc) => [...doc.querySelectorAll("[data-view-grid] > a.card, [data-view-grid] a.card")].map(a => a.getAttribute("href").split("/").pop());
  const send = (form) => "/catalog?" + new URLSearchParams(new FormData(form));
  const collect = async (url) => {
    // «Показать ещё» the way app.js does it: the next cards come as a fragment and name the page after them
    let u = url + (url.includes("nogroup") ? "" : "&nogroup=1");
    const first = await parse(u), d = first.doc, all = ids(d);
    if (first.status !== 200) return {status: first.status, url: u, ids: [], count: -1, chips: []};
    const more = d.querySelector("[data-more]");
    let next = more ? new URL(more.getAttribute("href"), location.href) : null;
    for (let n = 0; next && n < 10; n++) {  // long lists: the count and the first pages are enough
      const p = await parse(next, true);
      if (p.status !== 200) return {status: p.status, url: String(next), ids: [], count: -1, chips: []};
      all.push(...[...p.doc.querySelectorAll("a.card")].map(a => a.getAttribute("href").split("/").pop()));
      const after = p.doc.querySelector("[data-more-next]");
      if (after) next.searchParams.set("page", after.dataset.moreNext); else next = null;
    }
    return {status: 200, url, ids: all, cut: !!next, count: +(d.querySelector(".results__count b")?.textContent.replace(/\D/g, "") || 0),
      empty: !!d.querySelector(".results .empty"),
      chips: [...d.querySelectorAll(".activefilters a.chip")].map(a => [a.textContent.trim(), a.getAttribute("href")]),
      sortUrl: d.querySelector("form.sort") ? send(d.querySelector("form.sort")) : "",
      thumbUrl: d.querySelector("form.thumbbar__sort") ? send(d.querySelector("form.thumbbar__sort")) : "",
      regionUrl: d.querySelector("form.region") ? send(d.querySelector("form.region")) : "",
      tabs: [...d.querySelectorAll(".dirtabs a")].map(a => a.getAttribute("href")),
      formUrl: d.querySelector(".filters__form") ? send(d.querySelector(".filters__form")) : ""};
  };
  const base = (await parse(start)).doc;
  const inventory = [...base.querySelectorAll(".filters__form [name]")].filter(e => e.type !== "hidden").map(e => ({
    name: e.name, type: e.type, value: e.value, options: e.options ? [...e.options].map(o => o.value) : null}));
  if (!cases) return inventory;
  const out = [];
  const run = async (sets) => {
    const form = base.querySelector(".filters__form").cloneNode(true);
    for (const [name, value] of sets) {
      const els = [...form.querySelectorAll("[name]")].filter(e => e.name === name && e.type !== "hidden");
      const box = els.find(e => (e.type === "checkbox" || e.type === "radio") && e.value === value);
      if (box) { if (box.type === "radio") els.forEach(e => e.checked = false); box.checked = true; }
      else if (els[0]) els[0].value = value;
    }
    return collect(send(form));
  };
  for (let i = 0; i < cases.length; i += 6) out.push(...await Promise.all(cases.slice(i, i + 6).map(run)));
  return out;
}
"""

con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
con.row_factory = sqlite3.Row
ROWS = [dict(r) for r in con.execute("select * from listings where status in ('active','reserved')")]
PHOTOS = {r[0] for r in con.execute("select listing_id from listing_photos")}
PARENT = {r["slug"]: r["parent"] for r in con.execute("select slug, parent from categories")}
for x in ROWS:
    x["attributes"] = json.loads(x["attributes"] or "{}")
    x["at"] = datetime.fromisoformat(x["created_at"]).replace(tzinfo=UTC)


def inside(slug: str, top: str) -> bool:
    while slug:
        if slug == top:
            return True
        slug = PARENT.get(slug)
    return False


def num(text) -> float | None:
    m = re.search(r"\d[\d\s]*(?:[.,]\d+)?", str(text or ""))
    return float(re.sub(r"\s", "", m.group()).replace(",", ".")) if m else None


def DEAL_GUESS(x: dict) -> str:
    """A flat without a deal type: the site guesses it from the price (core/realty.py); the guess is the rule."""
    sys.path.insert(0, ".")
    from app.core import realty, repo
    return realty.deal(repo.listing_by_id(x["id"]))


def expected(sets: list, category: str) -> list[dict]:
    """The listings a person would expect for these controls."""
    category = next((v for n, v in sets if n == "category"), category)  # another category chosen in the form
    rows = [x for x in ROWS if not category or inside(x["category"], category)]
    attrs: dict[str, set] = {}
    for name, v in sets:
        if name == "attr":
            a, _, val = v.partition(":")
            attrs.setdefault(a, set()).add(val)
    for a, vals in attrs.items():
        rows = [x for x in rows if (x["attributes"].get(a) or (DEAL_GUESS(x) if a == "Тип сделки" else None)) in vals]
    for name, v in sets:
        if name in ("city", "district", "condition", "direction", "seller_type") and v:
            rows = [x for x in rows if x[name] == v]
        elif name == "price_min":
            rows = [x for x in rows if x["price"] >= float(re.sub(r"\D", "", v))]
        elif name == "price_max":
            rows = [x for x in rows if x["price"] <= float(re.sub(r"\D", "", v))]
        elif name == "with_photo":
            rows = [x for x in rows if x["id"] in PHOTOS]
        elif name == "delivery":
            rows = [x for x in rows if x["delivery"]]
        elif name == "posted" and v:
            rows = [x for x in rows if x["at"] >= datetime.now(UTC) - timedelta(days=int(v))]
        elif name.startswith("t."):
            rows = [x for x in rows if v.casefold() in str(x["attributes"].get(name[2:], "")).casefold()]
        elif name.startswith("rmin."):
            rows = [x for x in rows if (num(x["attributes"].get(name[5:])) or -1) >= float(v)]
        elif name.startswith("rmax."):
            rows = [x for x in rows if num(x["attributes"].get(name[5:])) is not None and num(x["attributes"][name[5:]]) <= float(v)]
    return rows


def cases_for(inv: list, category: str) -> list[list]:
    """Each control alone, then a few together."""
    out, seen = [[]], set()
    for c in inv:
        n, t = c["name"], c["type"]
        if n in ("q", "check_in", "check_out"):
            continue
        for v in (c["options"] or []) if c["options"] is not None else [c["value"]] if t in ("checkbox", "radio") else []:
            if v and (n, v) not in seen:
                seen.add((n, v))
                out.append([(n, v)])
        if t == "text" or t == "search":
            if n in ("price_min", "price_max"):
                out.append([(n, "300000")])
            elif n.startswith(("rmin.", "rmax.")):
                vals = sorted(num(x["attributes"].get(n[5:])) or 0 for x in expected([], category)) or [1]
                out.append([(n, str(int(vals[len(vals) // 2])))])
            elif n.startswith("t."):
                out.append([(n, "чёрн")])
    out.append([("price_min", "100 000"), ("price_max", "500 000")])
    combo = [(n, v) for n, v in [("condition", "used"), ("seller_type", "private"), ("delivery", "1"), ("price_max", "800000")]]
    boxes: dict[str, list] = {}
    for n, v in seen:
        if n == "attr":
            boxes.setdefault(v.split(":")[0], []).append(v)
    for vals in boxes.values():  # two options of one characteristic mean «any of»
        if len(vals) > 1:
            out.append([("attr", v) for v in sorted(vals)[:2]])
    out.append(combo + [("attr", sorted(v)[0]) for v in list(boxes.values())[:1]])
    return out


problems: list[str] = []


def bad(where: str, what: str) -> None:
    problems.append(f"{where}: {what}")


def check(where: str, got: dict, want: list[dict]) -> bool:
    if got["status"] != 200:
        bad(where, f"HTTP {got['status']} {got['url']}")
        return False
    g, w = got["ids"], {x["id"] for x in want}
    if len(g) != len(set(g)):
        bad(where, f"{len(g) - len(set(g))} listings shown twice")
    if got["cut"]:
        w_all, w = len(w), set(g) & w
        if got["count"] != w_all:
            bad(where, f"«Найдено» says {got['count']}, expected {w_all}  {got['url']}")
    if set(g) != w:
        bad(where, f"shown {len(set(g))}, expected {len(w)}; extra {sorted(set(g) - w)[:3]}, missing {sorted(w - set(g))[:3]}  {got['url']}")
        return False
    if not got["cut"] and got["count"] != len(w):
        bad(where, f"«Найдено» says {got['count']}, listings {len(w)}")
    return True


CATS = ONLY or ([""] + sorted(PARENT))[int(SHARD.split("/")[0]) - 1:: int(SHARD.split("/")[1])]
BY_ID = {x["id"]: x for x in ROWS}


def sorted_ok(where: str, ids: list[str], sort: str) -> None:
    key = {"cheap": lambda x: x["price"], "expensive": lambda x: -x["price"], "new": lambda x: -x["at"].timestamp()}.get(sort)
    vals = [key(BY_ID[i]) for i in ids if (BY_ID[i]["stale_stage"] or 0) < 60] if key else []
    if vals != sorted(vals):
        bad(where, f"order is wrong for sort={sort}")


def main() -> int:
    t0, total = time.time(), 0
    with sync_playwright() as p:
        exe = os.environ.get("SAUDA_CHROME")
        browser = p.chromium.launch(**({"executable_path": exe} if exe else {}))
        page = browser.new_page()
        page.goto(BASE + "/help")
        for cat in CATS:
            start = f"/catalog?category={cat}"
            inv = page.evaluate(JS, {"start": start, "cases": None})
            cases = cases_for(inv, cat)
            if cat and not ONLY:  # cities, sellers and dates work the same in every category: the whole list once, on the full catalog
                cases = [c for c in cases if not (len(c) == 1 and c[0][0] in ("city", "posted"))]
            city = "Алматы"
            results = page.evaluate(JS, {"start": start, "cases": cases})
            total += len(cases)
            follow = []
            for sets, got in zip(cases, results, strict=True):
                where = f"[{cat or 'все'}] " + (", ".join(f"{n}={v}" for n, v in sets) or "без фильтров")
                got["chips"] = [c for c in got.get("chips", []) if "nogroup=" in c[1]]  # our own nogroup=1 has a chip too
                ok = check(where, got, expected(sets, cat))
                if ok and sets and got["ids"]:
                    # re-sending the form or sorting must keep every filter; removing the chip must drop just that one
                    for name in ("formUrl", "sortUrl", "thumbUrl", "regionUrl"):
                        follow.append((f"{where} → {name}", got[name], expected(sets, cat)))
                    for label, href in got["chips"][:1] if len(sets) == 1 and sets[0][0] not in ("category", "direction") else []:
                        follow.append((f"{where} → убрать «{label}»", "/catalog" + href if href.startswith("?") else href, expected([], cat)))
                    if len(sets) == 1 and not got["chips"] and sets[0][0] not in ("direction", "category", "city"):  # the city has its own switch
                        bad(where, "no chip to remove this filter")
            if cat and not ONLY:
                follow = [f for i, f in enumerate(follow) if i % 5 == 0]
            for s in ("new", "cheap", "expensive", "near", "relevant"):
                follow.append((f"[{cat or 'все'}] sort={s}", f"/catalog?category={cat}&sort={s}", expected([], cat)))
            # districts need a city first
            follow_urls = [f[1] for f in follow]
            got_f = page.evaluate(JS.replace("for (let i = 0; i < cases.length; i += 6) out.push(...await Promise.all(cases.slice(i, i + 6).map(run)));",
                                             "for (let i = 0; i < cases.length; i += 6) out.push(...await Promise.all(cases.slice(i, i + 6).map(collect)));"),
                                  {"start": start, "cases": follow_urls})
            total += len(follow)
            for (where, url, want), got in zip(follow, got_f, strict=True):
                if check(where, got, want) and "sort=" in where:
                    sorted_ok(where, got["ids"], where.rsplit("sort=", 1)[1])
            if not cat or ONLY:
                start2 = f"/catalog?category={cat}&city={city}"
                inv2 = [c for c in page.evaluate(JS, {"start": start2, "cases": None}) if c["name"] == "district"]
                dc = [[("city", city), ("district", v)] for c in inv2 for v in c["options"] if v]
                if not dc:
                    bad(f"[{cat or 'все'}]", "no districts for a city that has them")
                for sets, got in zip(dc, page.evaluate(JS, {"start": start2, "cases": dc}), strict=True):
                    check(f"[{cat or 'все'}] {sets}", got, expected(sets, cat))
                total += len(dc)
        browser.close()
    for line in problems[:80]:
        print(" ", line)
    print(f"{total} filter checks, {len(problems)} problems, {time.time() - t0:.0f} s")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
