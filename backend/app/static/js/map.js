// Map search (/map): one round marker per district or city centre with the number of listings.
// Coordinates are only district centres (core/geo.py); the exact address is never on the page.
(() => {
  const el = document.getElementById("map");
  if (!el || !window.L) return;
  const d = el.dataset;
  const list = document.querySelector("[data-map-list]");
  const totalEl = document.querySelector("[data-map-total]");
  const fmt = new Intl.NumberFormat("ru-RU");
  const centre = d.centre ? d.centre.split(",").map(Number) : [48.0, 67.5];
  const map = L.map(el, { zoomControl: true, scrollWheelZoom: true }).setView(centre, d.centre ? 11 : 5);
  if (d.pmtiles && window.protomapsL) {
    // Our own vector map: one file, the browser reads only the pieces it needs (Range requests).
    protomapsL.leafletLayer({
      url: new URL(d.pmtiles, location.href).href, flavor: "light", lang: d.lang === "kk" ? "kk" : "ru",
      maxDataZoom: 12, maxZoom: 18, attribution: d.attribution,
    }).addTo(map);
  } else {
    L.tileLayer(d.tiles, { maxZoom: 18, attribution: d.attribution }).addTo(map);
  }

  const node = (tag, cls, text) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = text;
    return n;
  };
  const popup = (p) => {
    const box = node("div", "mappop");
    box.append(node("strong", "", p.place || p.city));
    const ul = node("ul", "mappop__items");
    for (const it of p.items) {
      const li = node("li");
      const a = node("a");
      a.href = `/listing/${encodeURIComponent(it.id)}`;
      if (it.thumb) {
        const img = node("img");
        img.src = it.thumb; img.alt = ""; img.loading = "lazy"; img.width = 44; img.height = 44;
        a.append(img);
      } else a.append(node("span", "mappop__noimg"));
      const t = node("span", "mappop__t");
      t.append(node("span", "", it.title), node("b", "", `${fmt.format(it.price)} ${d.tCurrency}`));
      a.append(t);
      li.append(a);
      ul.append(li);
    }
    box.append(ul);
    const all = node("a", "btn btn--soft btn--block", `${d.tAll} (${p.count})`);
    all.href = p.href;
    box.append(all);
    return box;
  };

  let layer = L.layerGroup().addTo(map);
  const load = async () => {
    const qs = new URLSearchParams(new FormData(document.querySelector("[data-map-form]")));
    let data;
    try {
      const r = await fetch(`/map/points?${qs}`, { headers: { accept: "application/json" } });
      data = await r.json();
    } catch { return; }
    layer.clearLayers();
    list.replaceChildren();
    totalEl.textContent = data.total ? `${d.tFound} ${fmt.format(data.total)}` : d.tEmpty;
    const max = Math.max(1, ...data.places.map((p) => p.count));
    const bounds = [];
    for (const p of data.places) {
      const size = Math.round(34 + 26 * Math.sqrt(p.count / max));
      const icon = L.divIcon({ className: "mapdot", html: `<span>${p.count > 999 ? "999+" : p.count}</span>`,
                               iconSize: [size, size] });
      const m = L.marker([p.lat, p.lng], { icon, title: p.place || p.city, keyboard: true })
        .bindPopup(() => popup(p), { maxWidth: 300 }).addTo(layer);
      bounds.push([p.lat, p.lng]);
      const li = node("li");
      const b = node("button", "mapplaces__b");
      b.type = "button";
      b.append(node("span", "", p.place || p.city), node("b", "", String(p.count)));
      b.addEventListener("click", () => { map.setView([p.lat, p.lng], Math.max(map.getZoom(), 11)); m.openPopup(); });
      li.append(b);
      list.append(li);
    }
    if (bounds.length && !d.centre) map.fitBounds(bounds, { padding: [40, 40], maxZoom: 11 });
  };
  document.querySelector("[data-map-form]").addEventListener("submit", (e) => {
    e.preventDefault();
    const qs = new URLSearchParams(new FormData(e.target));
    history.replaceState(null, "", `/map?${qs}`);
    d.centre = "";
    load();
  });
  load();
})();
