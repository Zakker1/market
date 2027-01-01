/* Sauda web: small progressive enhancements. Every page works without this file. */
(() => {
  "use strict";
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  /* Texts shown by this file: Russian is the key, the page brings the translation (base.html, #js-i18n) */
  const I18N = (() => { try { return JSON.parse($("#js-i18n").textContent); } catch (e) { return {}; } })();
  const tr = (s) => I18N[s] || s;

  /* Weak device or slow / metered connection: the page keeps its look but drops the costly extras */
  const conn = navigator.connection || {};
  const slowNet = !!conn.saveData || /(^|-)(2g|3g)$/.test(conn.effectiveType || "");
  const cores = navigator.hardwareConcurrency || 8, mem = navigator.deviceMemory || 8;
  const weak = cores <= 2 || mem <= 2;
  if (slowNet || weak || cores <= 4 || mem <= 4) document.documentElement.classList.add("is-lite");

  /* Film behind the home hero (tools/hero_film.py): fetched only after the page has loaded and the browser is idle,
     never on a slow or metered connection; phones and narrow tablets keep the drawn background, there the copy fills
     the whole width. Weak computers get the small film at 15 frames a second and the calm mode. */
  const filmHero = $("[data-hero-film]");
  if (filmHero && !slowNet && matchMedia("(min-width: 820px)").matches) {
    const go = () => {
      const small = weak || softwareGL();
      if (small) { document.documentElement.classList.add("is-lite"); startCalm(); }
      heroFilm(small);
    };
    const idle = () => ("requestIdleCallback" in window ? requestIdleCallback(go, { timeout: 2500 }) : setTimeout(go, 600));
    if (document.readyState === "complete") idle(); else addEventListener("load", idle, { once: true });
  }

  /* No graphics card (or a blocked driver): the processor decodes the film and redraws the page */
  function softwareGL() {
    const gl = document.createElement("canvas").getContext("webgl2", { failIfMajorPerformanceCaveat: true });
    if (!gl) return true;
    const info = gl.getExtension("WEBGL_debug_renderer_info");
    const name = String(gl.getParameter(info ? info.UNMASKED_RENDERER_WEBGL : gl.RENDERER));
    gl.getExtension("WEBGL_lose_context")?.loseContext();
    return /swiftshader|llvmpipe|softpipe|software|basic render/i.test(name);
  }

  function heroFilm(small) {
    const v = document.createElement("video");
    Object.assign(v, { muted: true, loop: true, playsInline: true, preload: "auto", disablePictureInPicture: true });
    v.className = "hero__gl";
    v.tabIndex = -1;
    const files = [["hero-loop.webm", 'video/webm; codecs="vp8"']]; // for browsers without H.264
    files.unshift(small ? ["hero-loop.mp4", 'video/mp4; codecs="avc1.4D401F"'] : ["hero-film.mp4", 'video/mp4; codecs="avc1.640028"']);
    for (const [name, type] of files) {
      v.append(Object.assign(document.createElement("source"), { src: `/static/video/${name}?v=2`, type }));
    }
    if (reduced) v.defaultPlaybackRate = v.playbackRate = 0.35;
    let visible = true, scrolling = false, still = 0;
    const run = () => { if (visible && !scrolling && !document.hidden) v.play().catch(() => {}); else v.pause(); };
    v.addEventListener("playing", () => filmHero.classList.add("hero--3d", "hero--loop"), { once: true });
    $(".hero__bg", filmHero).append(v);
    new IntersectionObserver(([e]) => { visible = e.intersectionRatio > .3; run(); }, { threshold: [0, .3, .6] }).observe(filmHero);
    document.addEventListener("visibilitychange", run);
    if (small) addEventListener("scroll", () => { // a weak computer gives the whole frame to scrolling
      if (!scrolling) { scrolling = true; run(); }
      clearTimeout(still);
      still = setTimeout(() => { scrolling = false; run(); }, 160);
    }, { passive: true });
  }

  /* Calm mode for weak devices: every looping animation keeps moving, but all of them are redrawn together, 20 times
     a second (fewer if the device is still late) instead of each one on every frame of the screen. Without a graphics
     card the redraw is what loads the processor. Pictures that only move under the mouse are left to CSS. */
  const calmDraw = []; // canvas animations that join the same rhythm
  let calm = false;
  function startCalm() {
    if (calm || reduced || !document.getAnimations) return;
    calm = true;
    const STEPS = [50, 80, 120];
    let level = 0, own = new Map(), last = performance.now(), found = -1e9, late = [];
    const collect = () => {
      const next = new Map();
      for (const a of document.getAnimations()) {
        const el = a.effect?.target;
        if (!el || !a.animationName || a.effect.getTiming().iterations !== Infinity) continue;
        if (own.has(a)) { next.set(a, own.get(a)); continue; }
        if (a.playState !== "running" || el.closest(".thumb__art")) continue;
        a.pause();
        next.set(a, { el, t: a.currentTime });
      }
      own = next;
    };
    const tick = (now) => {
      const gap = now - last;
      last = now;
      if (now - found > 1000) { found = now; collect(); }
      const dt = Math.min(gap, 200), v = $("video.hero__gl"), video = !!v && !v.paused && !!v.requestVideoFrameCallback && level === 0;
      const scrolling = !!$(".hero.is-scrolling");
      // first read everything, then write: reading after a write makes the browser recount styles every time
      const due = [...own].filter(([a, o]) => a.playState === "paused" && !o.el.closest(scrolling ? ".is-off, .hero" : ".is-off"));
      for (const [a, o] of due) a.currentTime = o.t += dt;
      calmDraw.forEach((draw) => draw(now, dt));
      late.push(gap);
      if (late.length === 30) {
        const med = late.sort((a, b) => a - b)[15];
        late = [];
        if (med > (video ? 67 : STEPS[level]) * 1.4 && level < STEPS.length - 1) level++;
      }
      /* while the recorded scene plays, everything moves on its frames, so the screen is put together once, not twice */
      let fired = false;
      const once = () => { if (!fired) { fired = true; tick(performance.now()); } };
      if (video) {
        v.requestVideoFrameCallback(once);
        setTimeout(() => requestAnimationFrame(once), 150);
      } else setTimeout(() => requestAnimationFrame(once), Math.max(0, STEPS[level] - 12 - (performance.now() - now)));
    };
    requestAnimationFrame(tick);
  }
  if (document.documentElement.classList.contains("is-lite")) startCalm();

  /* Listing on a phone: the floating action bar steps aside while the page's own «Написать продавцу» is in
     clear view, or «Купить» is in clear view, so the same button is not shown twice on one screen */
  const actBar = $(".thumbbar:not(.thumbbar--catalog)");
  const ownCtas = actBar ? $$('form[action$="/chat"] button, form[action$="/buy"] button').filter((b) => !actBar.contains(b)) : [];
  if (ownCtas.length && "IntersectionObserver" in window) {
    const inView = new Set();
    const io = new IntersectionObserver((entries) => {
      entries.forEach((e) => (e.isIntersecting ? inView.add(e.target) : inView.delete(e.target)));
      const away = inView.size > 0;
      actBar.classList.toggle("is-away", away); actBar.inert = away;
    }, { rootMargin: "0px 0px -170px 0px", threshold: 1 });
    ownCtas.forEach((b) => io.observe(b));
  }

  /* Light or dark theme: the attribute switches at once, the cookie keeps the choice for the server-rendered pages */
  const themeBtn = $("[data-theme-toggle]");
  if (themeBtn) {
    // theme-init.js may have switched to the system's dark theme before the page rendered
    if (document.documentElement.dataset.theme === "dark") {
      themeBtn.setAttribute("aria-pressed", "true");
      const meta = $('meta[name="theme-color"]');
      if (meta) meta.content = "#0a1122";
    }
    themeBtn.addEventListener("click", () => {
      const root = document.documentElement;
      const dark = root.dataset.theme !== "dark";
      root.classList.add("theme-anim");
      root.dataset.theme = dark ? "dark" : "light";
      themeBtn.setAttribute("aria-pressed", String(dark));
      document.cookie = `theme=${dark ? "dark" : "light"}; path=/; max-age=31536000; samesite=lax`;
      const meta = $('meta[name="theme-color"]');
      if (meta) meta.content = dark ? "#0a1122" : "#0b1530";
      dispatchEvent(new CustomEvent("themechange", { detail: { dark } }));
      setTimeout(() => root.classList.remove("theme-anim"), 400);
    });
  }

  /* Voice input for search fields (Web Speech API, where the browser has it): Russian or Kazakh by the page language.
     The recognised text goes into the field; the person checks it and sends the form themselves. */
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (SR) {
    const kk = document.documentElement.lang === "kk";
    $$("[data-voice]").forEach((field) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "voicebtn";
      btn.setAttribute("aria-label", kk ? "Дауыспен айту" : "Сказать голосом");
      btn.title = btn.getAttribute("aria-label");
      btn.innerHTML = '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21"/></svg>';
      field.insertAdjacentElement("afterend", btn);
      let rec = null;
      btn.addEventListener("click", () => {
        if (rec) { rec.stop(); return; }
        rec = new SR();
        rec.lang = kk ? "kk-KZ" : "ru-RU";
        rec.interimResults = true;
        rec.maxAlternatives = 1;
        btn.classList.toggle("is-on", true);
        rec.onresult = (ev) => { field.value = [...ev.results].map((r) => r[0].transcript).join(" ").trim(); };
        rec.onend = rec.onerror = () => { btn.classList.toggle("is-on", false); rec = null; field.focus(); };
        rec.start();
      });
    });
  }

  /* Smart search: Enter sends the query (Shift+Enter makes a new line), so the keyboard's «Search» key works */
  $$("textarea[data-enter-submit]").forEach((t) => t.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing && t.value.trim()) { e.preventDefault(); t.form.requestSubmit(); }
  }));

  /* Photo upload zone: show the chosen file's name in place of the prompt */
  $$("input[data-file]").forEach((inp) => inp.addEventListener("change", () => {
    const name = inp.closest("label")?.querySelector("[data-file-name]");
    if (name && inp.files.length) name.textContent = inp.files[0].name;
    inp.closest("label")?.classList.toggle("is-set", inp.files.length > 0);
  }));

  /* Proof of work on sign-in (ADR-0006): find n so that sha256("salt:n") starts with `bits` zero bits, then send */
  const powField = $("[data-pow]");
  if (powField && crypto.subtle) {
    const [salt, bits] = powField.dataset.pow.split(".");
    const need = Number(bits);
    const enc = new TextEncoder();
    const zeros = (buf) => {
      const b = new Uint8Array(buf);
      let n = 0;
      for (const x of b) { if (x === 0) { n += 8; continue; } return n + Math.clz32(x) - 24; }
      return n;
    };
    (async () => {
      for (let n = 0; n < 5e6; n += 1) {
        if (zeros(await crypto.subtle.digest("SHA-256", enc.encode(salt + ":" + n))) >= need) {
          powField.value = powField.dataset.pow + "." + n;
          const note = $("[data-pow-note]");
          if (note) note.hidden = true;
          if (powField.form.phone.value) powField.form.requestSubmit();
          return;
        }
      }
    })();
  }

  /* Search quality: tell the server once that a result of this search was opened (no personal data) */
  const slog = $("[data-search-log]");
  if (slog && navigator.sendBeacon) {
    slog.addEventListener("click", (e) => {
      if (e.target.closest("a.card") && !slog.dataset.sent) {
        slog.dataset.sent = "1";
        navigator.sendBeacon("/search/click/" + slog.dataset.searchLog);
      }
    });
  }

  /* Post form: only the districts of the chosen city */
  const distField = $("[data-district]");
  if (distField) {
    const citySel = distField.closest("form").querySelector("[name=city]");
    const distSel = distField.querySelector("select");
    const sync = () => {
      let any = false;
      distSel.querySelectorAll("optgroup").forEach((g) => {
        const on = g.dataset.city === citySel.value;
        g.hidden = !on;
        g.disabled = !on;
        any = any || on;
      });
      const cur = distSel.selectedOptions[0];
      if (cur && cur.parentElement.disabled) distSel.value = "";
      distField.hidden = !any;
    };
    citySel.addEventListener("change", sync);
    sync();
  }

  /* «Ближе ко мне»: the position is rounded to about 1 km here and kept only in this browser's cookie */
  $$("[data-locate]").forEach((b) => b.addEventListener("click", () => {
    if (!navigator.geolocation) return;
    b.disabled = true;
    navigator.geolocation.getCurrentPosition((p) => {
      const v = p.coords.latitude.toFixed(2) + "," + p.coords.longitude.toFixed(2);
      document.cookie = "near=" + v + "; path=/; max-age=" + 60 * 60 * 24 * 30 + "; samesite=lax";
      const u = new URL(location.href);
      u.searchParams.set("sort", "near");
      location.href = u.toString();
    }, () => { b.disabled = false; b.textContent = b.dataset.fail || b.textContent; }, { maximumAge: 600000, timeout: 10000 });
  }));

  /* Web Push in this browser (the key comes from the server; nothing third-party is loaded) */
  const wp = $("[data-webpush]");
  if (wp && "serviceWorker" in navigator && "PushManager" in window && "Notification" in window) {
    wp.hidden = false;
    const state = $("[data-webpush-state]", wp);
    const btn = $("[data-webpush-on]", wp);
    const show = (on) => {
      btn.hidden = on;
      state.textContent = on ? state.dataset.on : Notification.permission === "denied" ? state.dataset.denied : "";
    };
    const keyBytes = () => {
      const s = wp.dataset.webpush.replace(/-/g, "+").replace(/_/g, "/");
      const raw = atob(s + "=".repeat((4 - (s.length % 4)) % 4));
      return Uint8Array.from(raw, (c) => c.charCodeAt(0));
    };
    navigator.serviceWorker.ready.then((reg) => reg.pushManager.getSubscription()).then((sub) => show(!!sub));
    btn.addEventListener("click", async () => {
      if ((await Notification.requestPermission()) !== "granted") { show(false); return; }
      const reg = await navigator.serviceWorker.ready;
      const sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes() });
      const r = await fetch("/push/subscribe", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(sub) });
      show(r.ok);
    });
  }

  /* Automatic translation of a listing, shown in place with a note; one click returns the original */
  const trBtn = $("[data-translate]");
  if (trBtn) {
    const title = $("[data-tr-title]"), desc = $("[data-tr-desc]"), note = $("[data-tr-note]");
    const original = { title: title.textContent, desc: desc ? desc.textContent : "", label: trBtn.textContent };
    let shown = false;
    trBtn.addEventListener("click", async () => {
      if (shown) {
        title.textContent = original.title;
        if (desc) desc.textContent = original.desc;
        trBtn.textContent = original.label;
        note.textContent = "";
        shown = false;
        return;
      }
      trBtn.disabled = true;
      try {
        const r = await fetch(`/api/v1/listings/${trBtn.dataset.translate}/translation?lang=${trBtn.dataset.lang}`);
        if (!r.ok) throw new Error(String(r.status));
        const t = await r.json();
        title.textContent = t.title;
        if (desc) desc.textContent = t.description;
        note.textContent = trBtn.dataset.tDone;
        trBtn.textContent = trBtn.dataset.tOriginal;
        shown = true;
      } catch (e) {
        note.textContent = trBtn.dataset.tFail;
      }
      trBtn.disabled = false;
    });
  }

  /* «+N похожих» on a card opens the group (the card itself is a link to the listing) */
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-go]");
    if (!b) return;
    e.preventDefault();
    location.href = b.dataset.go;
  });

  /* Header turns solid after the hero */
  const top = $("[data-top]");
  if (top) {
    // Only when the state flips, at most once a frame: no style work on every scroll event.
    let solid = null, queued = false;
    const apply = () => { queued = false; const s = scrollY > 40; if (s !== solid) { solid = s; top.classList.toggle("is-solid", s); } };
    apply();
    addEventListener("scroll", () => { if (!queued) { queued = true; requestAnimationFrame(apply); } }, { passive: true });
  }

  /* Help: filter questions as you type */
  const helpForm = $("[data-help-search]");
  if (helpForm) {
    helpForm.addEventListener("submit", (e) => e.preventDefault());
    $("input", helpForm).addEventListener("input", (e) => {
      const words = e.target.value.toLowerCase().split(/\s+/).filter(Boolean);
      let any = false;
      $$("[data-help-sec]").forEach((sec) => {
        let shown = 0;
        $$("[data-help-q]", sec).forEach((q) => {
          const ok = words.every((w) => q.textContent.toLowerCase().includes(w));
          q.hidden = !ok; q.open = ok && words.length > 0; shown += ok;
        });
        sec.hidden = !shown; any ||= shown > 0;
      });
      $("[data-help-none]").hidden = any;
    });
  }

  /* Forms that apply on change (the region switch in the catalog) */
  /* a select that sends its form on change (inline handlers are blocked by the CSP) */
  $$("select[data-submit]").forEach((el) => el.addEventListener("change", () => el.form.submit()));
  $$("form[data-autosubmit]").forEach((f) => f.addEventListener("change", () => f.requestSubmit ? f.requestSubmit() : f.submit()));

  /* Logo: a full turn on click, then go home (on the home page it only spins) */
  const logo = $("[data-logo]");
  if (logo) {
    logo.addEventListener("click", (e) => {
      if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
      if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
      e.preventDefault();
      logo.classList.remove("is-spinning");
      void logo.offsetWidth; // restart the animation on repeated clicks
      logo.classList.add("is-spinning");
      if (location.pathname !== "/") setTimeout(() => { location.href = logo.href; }, 450);
      else scrollTo({ top: 0, behavior: "smooth" });
    });
    logo.addEventListener("animationend", () => logo.classList.remove("is-spinning"));
  }

  /* "Back to top" arrow: shows after a screen of scrolling, stands out at the very bottom of the page */
  const totop = $("[data-totop]");
  if (totop) {
    let ticking = false;
    const update = () => {
      ticking = false;
      const y = scrollY, end = document.documentElement.scrollHeight - innerHeight - 4;
      totop.hidden = false;
      totop.classList.toggle("is-on", y > innerHeight * 0.8);
      totop.classList.toggle("is-end", y >= end && y > 0);
      totop.tabIndex = y > innerHeight * 0.8 ? 0 : -1;
    };
    addEventListener("scroll", () => { if (!ticking) { ticking = true; requestAnimationFrame(update); } }, { passive: true });
    update();
    totop.addEventListener("click", () => {
      const smooth = !matchMedia("(prefers-reduced-motion: reduce)").matches;
      scrollTo({ top: 0, behavior: smooth ? "smooth" : "auto" });
      (document.getElementById("main") || document.body).focus({ preventScroll: true });
    });
  }

  /* Looping decorations (gradients, ornaments, the glowing frame) pause off screen, and the hero's pause while
     the page scrolls: each of them repaints on every frame, which competes with scrolling on weak devices. */
  const loops = $$("main > section, .hero, .cta__in, .phone");
  if (loops.length && "IntersectionObserver" in window) {
    const off = new IntersectionObserver((es) => es.forEach((e) => e.target.classList.toggle("is-off", !e.isIntersecting)),
      { rootMargin: "120px 0px" });
    loops.forEach((el) => off.observe(el));
    /* A section can be taller than the screen: its category pictures also pause one by one */
    const offArt = new IntersectionObserver((es) => es.forEach((e) => e.target.classList.toggle("is-off", !e.isIntersecting)),
      { rootMargin: "40px 0px" });
    $$("svg.ca").forEach((el) => { if (!el.closest(".thumb__art")) offArt.observe(el); });
    let idleT = 0;
    const root = $(".hero") || document.documentElement; // a class on the hero restyles only the hero
    addEventListener("scroll", () => {
      if (!idleT) root.classList.toggle("is-scrolling", true);
      clearTimeout(idleT);
      idleT = setTimeout(() => { idleT = 0; root.classList.toggle("is-scrolling", false); }, 160);
    }, { passive: true });
  }

  /* Reveal on scroll */
  const io = new IntersectionObserver((entries) => {
    for (const e of entries) {
      if (!e.isIntersecting) continue;
      e.target.classList.add("is-in");
      io.unobserve(e.target);
    }
  }, { threshold: 0.12, rootMargin: "0px 0px -40px 0px" });
  $$(".reveal, [data-how]").forEach((el) => io.observe(el));
  // Stagger cards inside grids
  $$(".grid, .cats, .perks, .dirs, .matches").forEach((g) =>
    [...g.children].forEach((c, i) => c.style.setProperty("--i", i % 8)));

  /* Number counters */
  const countIO = new IntersectionObserver((entries) => {
    for (const e of entries) {
      if (!e.isIntersecting) continue;
      countIO.unobserve(e.target);
      const el = e.target, end = +el.dataset.count;
      if (reduced) { el.textContent = end; continue; }
      const t0 = performance.now(), dur = 1400;
      const tick = (t) => {
        const p = Math.min(1, (t - t0) / dur);
        el.textContent = Math.round(end * (1 - Math.pow(1 - p, 3)));
        if (p < 1) requestAnimationFrame(tick);
      };
      requestAnimationFrame(tick);
    }
  });
  $$("[data-count]").forEach((el) => countIO.observe(el));

  /* Rotating headline word */
  const rot = $("[data-rotator]");
  if (rot) {
    // Each word stays on one line; a word longer than the title (Kazakh «айырбастағанды табамыз») gets a smaller
    // font instead of a second line, so the title no longer keeps an empty line under the shorter words.
    const fit = () => {
      const avail = rot.parentElement.clientWidth;
      for (const w of rot.children) {
        w.style.fontSize = "";
        const probe = w.cloneNode(true);  // the word on one line, outside the layout
        probe.style.cssText = "position:absolute;left:0;top:0;white-space:nowrap;visibility:hidden;transform:none";
        rot.append(probe);
        const width = probe.getBoundingClientRect().width;
        probe.remove();
        if (width > avail) w.style.fontSize = `${Math.max(0.6, (avail - 2) / width).toFixed(3)}em`;
      }
    };
    fit();
    document.fonts?.ready.then(fit);
    let fitT;
    addEventListener("resize", () => { clearTimeout(fitT); fitT = setTimeout(fit, 150); });
  }
  if (rot && !reduced) {
    const words = [...rot.children];
    let i = 0;
    setInterval(() => {
      const cur = words[i];
      i = (i + 1) % words.length;
      cur.classList.remove("is-on");
      cur.classList.add("is-out");
      words[i].classList.remove("is-out");
      words[i].classList.add("is-on");
      setTimeout(() => cur.classList.remove("is-out"), 600);
    }, 2600);
  }

  /* Hero search: direction tabs with a sliding indicator */
  const hs = $("[data-hsearch]");
  if (hs) {
    const ink = $(".hsearch__ink", hs), input = $('input[name="direction"]', hs);
    const tabs = $$("[data-dir]", hs);
    const place = (b) => {
      ink.style.width = b.offsetWidth + "px";
      ink.style.transform = `translateX(${b.offsetLeft - 4}px)`;
    };
    const pick = (b) => {
      tabs.forEach((x) => { x.classList.toggle("is-on", x === b); x.setAttribute("aria-selected", x === b); x.tabIndex = x === b ? 0 : -1; });
      input.value = b.dataset.dir;
      place(b);
    };
    tabs.forEach((b, i) => {
      b.tabIndex = b.classList.contains("is-on") ? 0 : -1;
      b.addEventListener("click", () => pick(b));
      b.addEventListener("keydown", (e) => { // arrow keys move between the tabs
        if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
        const next = tabs[(i + (e.key === "ArrowRight" ? 1 : tabs.length - 1)) % tabs.length];
        pick(next); next.focus(); e.preventDefault();
      });
    });
    const settle = () => place($(".is-on", hs));
    settle();
    document.fonts?.ready.then(settle);
    addEventListener("resize", settle);
  }

  /* Matching demo: type the request, then show tags, wires, offers and the verdict. Loops. */
  const stage = $("[data-stage]");
  if (stage) {
    const target = $("[data-type]", stage);
    const text = target.dataset.type;
    const steps = ["is-tags", "is-wires", "is-offers", "is-picked", "is-verdict"];
    const run = async () => {
      if (reduced) { target.textContent = text; stage.classList.add(...steps); return; }
      for (;;) {
        stage.classList.remove(...steps);
        target.textContent = "";
        await wait(900);
        for (let i = 1; i <= text.length; i++) {
          target.textContent = text.slice(0, i);
          await wait(text[i - 1] === " " ? 70 : 38 + Math.random() * 40);
        }
        const delays = [450, 700, 900, 900, 500];
        for (let k = 0; k < steps.length; k++) {
          await wait(delays[k]);
          stage.classList.add(steps[k]);
        }
        await wait(5200);
      }
    };
    run();
  }

  /* Starfield on dark heroes */
  const cv = $("[data-stars]");
  if (cv && !reduced) {
    const ctx = cv.getContext("2d");
    let stars = [], w = 0, h = 0;
    const size = () => {
      const dpr = Math.min(devicePixelRatio || 1, 2);
      w = cv.clientWidth; h = cv.clientHeight;
      cv.width = w * dpr; cv.height = h * dpr;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      stars = Array.from({ length: Math.round((w * h) / 9000) }, () => ({
        x: Math.random() * w, y: Math.random() * h, r: Math.random() * 1.3 + 0.2,
        v: Math.random() * 0.25 + 0.05, p: Math.random() * Math.PI * 2,
      }));
    };
    size();
    addEventListener("resize", size);
    /* draws at most 30 times a second, only while on screen, and stops once the 3D scene takes over */
    let visible = true, raf = 0, lastT = 0;
    const paint = (t, dt) => {
      ctx.clearRect(0, 0, w, h);
      for (const s of stars) {
        s.y -= s.v * dt / 16.7; if (s.y < -2) { s.y = h + 2; s.x = Math.random() * w; }
        ctx.globalAlpha = 0.35 + 0.35 * Math.sin(t / 900 + s.p);
        ctx.fillStyle = "#cdefff";
        ctx.beginPath(); ctx.arc(s.x, s.y, s.r, 0, 7); ctx.fill();
      }
    };
    calmDraw.push((t, dt) => { if (visible && !cv.closest(".hero--3d, .is-scrolling")) paint(t, dt); });
    const run = () => {
      cancelAnimationFrame(raf);
      if (!calm && visible && !document.hidden && !cv.closest(".hero--3d")) raf = requestAnimationFrame(draw);
    };
    new IntersectionObserver(([e]) => { visible = e.isIntersecting; run(); }).observe(cv);
    document.addEventListener("visibilitychange", run);
    const draw = (t) => {
      raf = requestAnimationFrame(draw);
      if (calm || cv.closest(".hero--3d")) { cancelAnimationFrame(raf); return; }
      if (t - lastT < 32) return;
      paint(t, Math.min(t - lastT, 100));
      lastT = t;
    };
    run();
  }

  /* Gentle 3D tilt on direction cards (pointer devices only) */
  if (!reduced && matchMedia("(hover: hover)").matches) {
    $$("[data-tilt]").forEach((el) => {
      el.addEventListener("pointermove", (e) => {
        const r = el.getBoundingClientRect();
        const x = (e.clientX - r.left) / r.width - 0.5, y = (e.clientY - r.top) / r.height - 0.5;
        el.style.transform = `perspective(800px) rotateX(${-y * 7}deg) rotateY(${x * 9}deg) translateY(-4px)`;
      });
      el.addEventListener("pointerleave", () => (el.style.transform = ""));
    });
  }

  /* Favourites and comparison buttons */
  document.addEventListener("click", (e) => {
    const fav = e.target.closest("[data-fav], [data-watch]");
    if (fav) { e.preventDefault(); toggleFav(fav); }
    const cmpBtn = e.target.closest("[data-compare]");
    if (cmpBtn) {
      e.preventDefault();
      const picker = $("[data-picker]");
      const adding = !loadCompare().includes(cmpBtn.dataset.compare);
      toggleCompare(cmpBtn.dataset.compare);
      if (adding && picker && cmpBtn.hasAttribute("data-compare-pick")) openPicker(picker);
    }
    const withBtn = e.target.closest("[data-cmp-with]");
    if (withBtn) {
      /* compare this listing with the picked one right away, two side by side */
      const current = $("[data-compare-pick]")?.dataset.compare;
      const ids = [current, withBtn.dataset.cmpWith];
      localStorage.setItem(CMP_KEY, JSON.stringify(ids));
      location.href = "/compare?ids=" + encodeURIComponent(ids.join(","));
    }
    if (e.target.closest("[data-picker-close]")) $("[data-picker]")?.close();
    if (e.target.closest("[data-compare-clear]")) { saveCompare([]); location.href = "/"; }
    const soon = e.target.closest("[data-soon]");
    if (soon) { e.preventDefault(); toast(tr("Эта функция появится на следующем этапе")); }
  });

  /* Comparison: up to five listings kept in this browser */
  const CMP_KEY = "sauda:compare";
  function loadCompare() {
    try { return JSON.parse(localStorage.getItem(CMP_KEY)) || []; } catch { return []; }
  }
  function saveCompare(ids) {
    localStorage.setItem(CMP_KEY, JSON.stringify(ids));
    renderCompare();
  }
  function toggleCompare(id) {
    let ids = loadCompare();
    if (ids.includes(id)) ids = ids.filter((x) => x !== id);
    else if (ids.length >= 5) { toast(tr("Сравнить можно до пяти объявлений")); return; }
    else ids.push(id);
    saveCompare(ids);
  }
  function renderCompare() {
    const ids = loadCompare();
    $$("[data-compare]").forEach((b) => {
      const on = ids.includes(b.dataset.compare);
      b.classList.toggle("is-on", on);
      b.setAttribute("aria-pressed", on ? "true" : "false");
      const label = b.querySelector("span");
      if (label) label.textContent = on ? tr("В сравнении") : tr("Сравнить");
    });
    let bar = $(".cmpbar");
    if (ids.length < 1 || location.pathname === "/compare") { if (bar) bar.remove(); return; }
    if (!bar) {
      bar = document.createElement("a");
      bar.className = "cmpbar";
      document.body.append(bar);
    }
    bar.href = "/compare?ids=" + encodeURIComponent(ids.join(","));
    bar.textContent = ids.length < 2 ? tr("В сравнении 1, добавьте ещё") : tr("Сравнить") + ` (${ids.length})`;
  }
  renderCompare();

  /* Compare picker: a side sheet on wide screens, a bottom sheet on phones */
  function openPicker(picker) {
    if (typeof picker.showModal !== "function") return;
    picker.showModal();
    const q = $("[data-picker-q]", picker);
    if (q && matchMedia("(min-width: 900px)").matches) q.focus();
  }
  const pickerEl = $("[data-picker]");
  if (pickerEl) {
    const q = $("[data-picker-q]", pickerEl), city = $("[data-picker-city]", pickerEl);
    const none = $("[data-picker-none]", pickerEl);
    const items = $$("[data-cmp-with]", pickerEl);
    const filterPicker = () => {
      const words = (q?.value || "").toLowerCase().split(/\s+/).filter(Boolean);
      const region = city?.value || "";
      let shown = 0;
      items.forEach((b) => {
        const li = b.parentElement;
        const ok = (!region || li.dataset.city === region) && words.every((w) => b.dataset.text.includes(w));
        li.hidden = !ok;
        shown += ok;
      });
      if (none) none.hidden = shown > 0 || !items.length;
    };
    q?.addEventListener("input", filterPicker);
    city?.addEventListener("change", filterPicker);
    pickerEl.addEventListener("click", (e) => { if (e.target === pickerEl) pickerEl.close(); }); // backdrop
  }

  /* Catalog filters drawer on phones */
  const drawer = $("[data-drawer]");
  if (drawer) {
    const open = () => { drawer.classList.add("is-open"); document.body.style.overflow = "hidden"; };
    const close = () => { drawer.classList.remove("is-open"); document.body.style.overflow = ""; };
    $$("[data-drawer-open]").forEach((b) => b.addEventListener("click", open));
    $$("[data-drawer-close]").forEach((b) => b.addEventListener("click", close));
    addEventListener("keydown", (e) => e.key === "Escape" && close());
  }

  /* Post form: show "what you want in exchange" and relabel price by direction */
  const pf = $("[data-postform]");
  if (pf) {
    const sync = () => {
      const dir = $('input[name="direction"]:checked', pf)?.value;
      $("[data-exchange-field]", pf).hidden = dir !== "exchange";
      $("[data-price-label]", pf).textContent = dir === "buy" ? tr("Бюджет до, ₸") : dir === "exchange" ? tr("Доплата, ₸") : tr("Цена, ₸");
    };
    pf.addEventListener("change", sync);

    /* Autosave (ADV-002): unfinished text stays in this browser until it is sent; "Сохранить черновик"
       stores it on the server, so it is available on every device */
    const editing = pf.hasAttribute("data-editing"); // an existing listing: the unfinished new one stays as it was
    const DKEY = "sauda:postdraft", note = $("[data-draftnote]");
    const fields = () => $$("input, select, textarea", pf).filter((f) => f.name && f.type !== "file" && f.type !== "hidden");
    const snapshot = () => {
      const out = {};
      fields().forEach((f) => { if (f.type === "radio") { if (f.checked) out[f.name] = f.value; } else if (f.value) out[f.name] = f.value; });
      return out;
    };
    const title = $('[name="title"]', pf), restored = {};
    if (title && !title.value && !editing) {
      try {
        const saved = JSON.parse(localStorage.getItem(DKEY) || "null");
        if (saved && Object.keys(saved).length) {
          fields().filter((f) => !f.name.startsWith("attr.")).forEach((f) => {
            if (!(f.name in saved)) return;
            if (f.type === "radio") f.checked = f.value === saved[f.name]; else f.value = saved[f.name];
          });
          Object.entries(saved).forEach(([k, v]) => { if (k.startsWith("attr.")) restored[k.slice(5)] = v; });
          if (note) note.hidden = false;
        }
      } catch { /* a broken entry is ignored */ }
    }
    let timer = 0;
    const save = () => { if (editing) return; clearTimeout(timer); timer = setTimeout(() => { try { localStorage.setItem(DKEY, JSON.stringify(snapshot())); } catch { /* storage full or off */ } }, 400); };
    pf.addEventListener("input", save);
    pf.addEventListener("change", save);
    pf.addEventListener("submit", () => { clearTimeout(timer); if (!editing) localStorage.removeItem(DKEY); });
    $("[data-draft-clear]")?.addEventListener("click", () => { localStorage.removeItem(DKEY); location.reload(); });

    /* Preview (ADV-001): the listing as buyers will see it, built from the form without sending it */
    const dlg = $("[data-preview-dlg]");
    const fmt = (v) => (v ? Number(v).toLocaleString("ru-RU").replace(/,/g, " ") + " ₸" : tr("Бесплатно"));
    $("[data-preview]", pf)?.addEventListener("click", () => {
      if (!dlg || !pf.reportValidity()) return;
      const val = (n) => ($(`[name="${n}"]`, pf)?.value || "").trim();
      const dir = $('input[name="direction"]:checked', pf)?.value;
      $("[data-pv-title]", dlg).textContent = val("title");
      $("[data-pv-price]", dlg).textContent = (dir === "buy" ? tr("до") + " " : "") + fmt(val("price"));
      const catSel = $("[data-category]", pf);
      $("[data-pv-meta]", dlg).textContent = [val("city"), catSel?.selectedOptions[0]?.textContent.trim()].filter(Boolean).join(" · ");
      const specs = $("[data-pv-specs]", dlg);
      specs.replaceChildren();
      const chips = [$('[name="condition"]:checked', pf)?.nextElementSibling?.textContent || ""];
      $$('[name^="attr."]', pf).forEach((f) => { if (f.value) chips.push(f.tagName === "SELECT" ? f.selectedOptions[0].textContent : f.value); });
      chips.filter(Boolean).forEach((c) => specs.append(Object.assign(document.createElement("i"), { textContent: c })));
      $("[data-pv-desc]", dlg).textContent = val("description");
      const img = $("[data-pv-img]", dlg);
      img.replaceChildren();
      const file = $('input[type="file"]', pf)?.files?.[0];
      if (file) img.append(Object.assign(document.createElement("img"), { src: URL.createObjectURL(file), alt: "" }));
      else img.textContent = tr("Без фото");
      dlg.showModal();
    });
    dlg?.addEventListener("click", (e) => {
      if (e.target === dlg || e.target.closest("[data-preview-close]")) dlg.close();
      if (e.target.closest("[data-preview-publish]")) { dlg.close(); pf.requestSubmit(); }
    });
    sync();

    /* Characteristics of the chosen category: a select where the values are fixed, a text field otherwise */
    const cat = $("[data-category]", pf), box = $("[data-attrs]", pf), grid = $("[data-attrs-grid]", pf);
    const map = JSON.parse($("#attr-map")?.textContent || "{}");
    const kept = Object.assign(JSON.parse($("#attr-values")?.textContent || "{}"), restored);
    const el = (tag, props = {}) => Object.assign(document.createElement(tag), props);
    const build = () => {
      $$("input, select", grid).forEach((f) => { if (f.value) kept[f.name.slice(5)] = f.value; });
      grid.replaceChildren();
      const attrs = map[cat.value] || [];
      box.hidden = !attrs.length;
      attrs.forEach(([name, label, options, optionLabels]) => {
        const field = el("label", { className: "field" });
        field.append(el("span", { textContent: label }));
        let input;
        if (options) {
          input = el("select");
          input.append(el("option", { value: "", textContent: "—" }));
          options.forEach((o, i) => input.append(el("option", { value: o, textContent: optionLabels[i] })));
        } else {
          input = el("input", { maxLength: 80 });
          if (name === "Модель" && $("#post-models")) input.setAttribute("list", "post-models");
        }
        input.name = "attr." + name;
        input.value = kept[name] || "";
        field.append(input);
        grid.append(field);
      });
    };
    if (cat && grid) { cat.addEventListener("change", build); build(); }

    /* «Заполнить по фото»: a draft from the first photo; only empty fields are filled, the person checks it all */
    const desc = $("[data-describe]", pf), photos = $('input[name="photos"]', pf);
    if (desc && photos) {
      const note = $("[data-describe-note]", desc), run = $("[data-describe-run]", desc);
      photos.addEventListener("change", () => { desc.hidden = !photos.files.length; });
      run.addEventListener("click", async () => {
        const file = photos.files[0];
        if (!file) return;
        run.disabled = true;
        note.textContent = tr("Смотрим на фото…");
        try {
          const body = new FormData();
          body.append("photo", file);
          const r = await fetch("/post/describe", { method: "POST", body, credentials: "same-origin", headers: { "x-requested-with": "fetch" } });
          const d = await r.json();
          if (!r.ok) throw new Error(d.detail || "");
          const setIfEmpty = (name, v) => { const f = $(`[name="${name}"]`, pf); if (f && v && !f.value.trim()) f.value = v; };
          setIfEmpty("title", d.title);
          setIfEmpty("description", d.description);
          if (d.category && cat && !cat.value && [...cat.options].some((o) => o.value === d.category)) {
            cat.value = d.category;
          }
          Object.entries(d.attributes || {}).forEach(([k, v]) => { if (!kept[k]) kept[k] = v; });
          if (cat && grid) build();
          pf.dispatchEvent(new Event("input"));
          const parts = [d.source === "ai" ? tr("Черновик составлен по фото автоматически.") : tr("Черновик по похожим объявлениям и цвету на фото.")];
          if (d.price_hint) parts.push(tr("Похожие продаются примерно за") + " " + fmt(d.price_hint) + ".");
          parts.push(tr("Проверьте и поправьте: заполнены только пустые поля."));
          note.textContent = parts.join(" ");
        } catch (err) {
          note.textContent = err.message || tr("Не получилось. Заполните поля вручную.");
        } finally { run.disabled = false; }
      });
    }
  }

  /* Photo picker: previews of chosen files */
  $$("[data-upload]").forEach((box) => {
    const input = $("input[type=file]", box);
    const previews = $("[data-previews]", box);
    input.addEventListener("change", () => {
      previews.textContent = "";
      Array.from(input.files).slice(0, 10).forEach((f) => {
        const img = document.createElement("img");
        img.src = URL.createObjectURL(f);
        img.alt = "";
        previews.append(img);
      });
    });
  });

  /* Listing gallery: switch the big photo */
  $$("[data-gallery]").forEach((strip) => {
    strip.addEventListener("click", (e) => {
      const b = e.target.closest("button[data-src]");
      const big = strip.closest(".detail__media")?.querySelector(".thumb__img");
      if (!b || !big) return;
      big.src = b.dataset.src;
      $$("button", strip).forEach((x) => x.classList.toggle("is-on", x === b));
    });
  });

  /* Profile: tick all listings for a bulk status change */
  $$("[data-bulk]").forEach((form) => {
    const all = $("[data-bulk-all]", form);
    all?.addEventListener("change", () => {
      $$("input[name=ids]", form).forEach((box) => { box.checked = all.checked; });
    });
    form.addEventListener("submit", (e) => {
      if (!$$("input[name=ids]:checked", form).length) { e.preventDefault(); toast(tr("Отметьте объявления")); }
    });
  });

  /* Phone input: keep +7 prefix */
  $$("[data-phone]").forEach((inp) => {
    inp.addEventListener("focus", () => {
      if (inp.value) return;
      inp.value = "+7 ";
      // the caret goes after "+7 ", otherwise typed digits land in front of it and the number comes out scrambled
      requestAnimationFrame(() => inp.setSelectionRange(inp.value.length, inp.value.length));
    });
    inp.addEventListener("input", () => {
      const i = inp.value.indexOf("+7 ");
      if (i > 0) {  // the click put the caret before the prefix: move the typed digits after it
        inp.value = "+7 " + inp.value.slice(0, i) + inp.value.slice(i + 3);
        inp.setSelectionRange(inp.value.length, inp.value.length);
      }
    });
  });

  /* Chat: send without reload and fetch new messages every 4 s while the page is visible */
  const box = $("[data-chat]");
  if (box) {
    const id = box.dataset.chat;
    let after = Number(box.dataset.after || 0);
    const end = $("#end", box);
    const scroll = () => { box.scrollTop = box.scrollHeight; };
    const add = (m) => {
      const el = document.createElement("div");
      el.className = "msg" + (m.mine ? " msg--mine" : "") + (m.warning ? " msg--warn" : "");
      const p = document.createElement("p");
      p.textContent = m.body;
      el.append(p);
      if (m.warning) {
        const w = document.createElement("span");
        w.className = "msg__warn";
        w.textContent = m.warning_text || tr("Похоже на просьбу о предоплате. Будьте осторожны.");
        el.append(w);
      }
      const t = document.createElement("time");
      t.textContent = m.time;
      el.append(t);
      $(".chat__empty", box)?.remove();
      box.insertBefore(el, end);
    };
    const poll = async () => {
      if (document.hidden) return;
      try {
        const r = await fetch(`/chats/${id}/poll?after=${after}`, { credentials: "same-origin" });
        if (!r.ok) return;
        const data = await r.json();
        data.messages.forEach((m) => { add(m); after = Math.max(after, m.id); });
        if (data.messages.length) scroll();
      } catch (_) { /* offline: try again on the next tick */ }
    };
    scroll();
    setInterval(poll, 4000);
    const form = $("[data-chat-form]");
    const area = form && $("textarea", form);
    if (form) {
      area.addEventListener("keydown", (e) => {
        if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); form.requestSubmit(); }
      });
      form.addEventListener("submit", async (e) => {
        e.preventDefault();
        const text = area.value.trim();
        if (!text) return;
        const r = await fetch(form.action, {
          method: "POST", credentials: "same-origin", headers: { "x-requested-with": "fetch" },
          body: new URLSearchParams({ text }),
        });
        if (r.redirected || !r.ok) { location.href = r.url || location.href; return; }
        area.value = "";
        poll();
      });
    }
  }

  /* Favorites and price watch: saved on the server; signed-out people go to sign in */
  async function toggleFav(btn) {
    const watch = btn.hasAttribute("data-watch");
    const id = btn.dataset.fav || btn.dataset.watch;
    if (!document.body.hasAttribute("data-signed-in")) {
      /* a guest: no request (it could only answer 401); the heart is kept in this browser (USER-001) */
      if (watch) { location.href = `/login?next=${encodeURIComponent(location.pathname)}`; return; }
      const on = toggleGuestFav(id);
      $$(`[data-fav="${id}"]`).forEach((b) => setFav(b, on, tr("В избранном"), tr("В избранное")));
      if (on) toast(tr("Сохранено на этом устройстве. Войдите, чтобы не потерять"));
      return;
    }
    btn.disabled = true;
    try {
      const r = await fetch(`/favorites/${id}`, {
        method: "POST", credentials: "same-origin", headers: { "x-requested-with": "fetch" },
        body: new URLSearchParams({ what: watch ? "watch" : "fav" }),
      });
      const data = await r.json();
      if (r.status === 401) {
        /* a guest's heart stays in this browser and joins the account after sign-in (USER-001) */
        if (watch) { location.href = data.login; return; }
        const on = toggleGuestFav(id);
        $$(`[data-fav="${id}"]`).forEach((b) => setFav(b, on, tr("В избранном"), tr("В избранное")));
        if (on) toast(tr("Сохранено на этом устройстве. Войдите, чтобы не потерять"));
        return;
      }
      if (!r.ok) { toast(data.error || tr("Не получилось")); return; }
      $$(`[data-fav="${id}"]`).forEach((b) => setFav(b, data.fav, tr("В избранном"), tr("В избранное")));
      $$(`[data-watch="${id}"]`).forEach((b) => setFav(b, data.watch, tr("Слежу за ценой"), tr("Следить за ценой")));
      if (watch) toast(data.watch ? tr("Сообщим, когда цена снизится") : tr("Больше не следим за ценой"));
    } catch (_) {
      toast(tr("Нет связи с сервером"));
    } finally {
      btn.disabled = false;
    }
  }

  /* Guest favourites: kept in localStorage until sign-in, then merged into the account without duplicates */
  const GFAV_KEY = "sauda:guest-favs";
  const signedIn = document.body.hasAttribute("data-signed-in");
  function loadGuestFavs() {
    try {
      const v = JSON.parse(localStorage.getItem(GFAV_KEY));
      return Array.isArray(v) ? v.filter((x) => typeof x === "string" && /^[\w-]{1,64}$/.test(x)) : [];
    } catch { return []; }
  }
  function toggleGuestFav(id) {
    let ids = loadGuestFavs();
    const on = !ids.includes(id);
    ids = on ? [id, ...ids].slice(0, 200) : ids.filter((x) => x !== id);
    localStorage.setItem(GFAV_KEY, JSON.stringify(ids));
    return on;
  }
  (async () => {
    const ids = loadGuestFavs();
    if (!signedIn) {
      ids.forEach((id) => $$(`[data-fav="${id}"]`).forEach((b) => setFav(b, true, tr("В избранном"), tr("В избранное"))));
      const box = $("[data-guest-favs]");
      if (box && ids.length) {
        try {
          const r = await fetch("/favorites/cards?ids=" + encodeURIComponent(ids.join(",")), { credentials: "same-origin" });
          if (r.ok) {
            box.innerHTML = await r.text();
            // Cards added after load: the reveal observer and the grid stagger have to see them too, or they stay hidden.
            [...box.children].forEach((c, i) => c.style.setProperty("--i", i % 8));
            box.querySelectorAll(".reveal").forEach((el) => io.observe(el));
            box.querySelectorAll("[data-fav]").forEach((b) => setFav(b, true, tr("В избранном"), tr("В избранное")));
            const total = $("[data-fav-total]");
            if (total) { total.textContent = box.children.length; total.hidden = !box.children.length; }
          }
        } catch (_) { /* offline: the empty note stays */ }
      }
      if (box) $("[data-guest-empty]")?.toggleAttribute("hidden", box.children.length > 0);
      return;
    }
    if (!ids.length) return;
    try {
      const r = await fetch("/favorites/merge", {
        method: "POST", credentials: "same-origin", headers: { "x-requested-with": "fetch" },
        body: new URLSearchParams({ ids: ids.join(",") }),
      });
      if (!r.ok) return;
      const data = await r.json();
      localStorage.removeItem(GFAV_KEY);
      (data.ids || []).forEach((id) => $$(`[data-fav="${id}"]`).forEach((b) => setFav(b, true, tr("В избранном"), tr("В избранное"))));
      if (data.added) {
        toast(tr("Избранное с этого устройства перенесено в аккаунт"));
        if (location.pathname === "/favorites") location.reload();
      }
    } catch (_) { /* try again on the next page */ }
  })();

  /* «Для вас» for a guest: hearts and the last opened listings stay on this device; the server only gets ids */
  const SEEN_KEY = "sauda:seen";
  const seenId = $("[data-seen]")?.getAttribute("data-seen");
  if (!signedIn && seenId && /^[\w-]{1,32}$/.test(seenId)) {
    try {
      const old = JSON.parse(localStorage.getItem(SEEN_KEY)) || [];
      localStorage.setItem(SEEN_KEY, JSON.stringify([seenId, ...old.filter((x) => x !== seenId)].slice(0, 30)));
    } catch { /* storage off */ }
  }
  const forYou = $("[data-for-you]");
  if (forYou && !signedIn) {
    let seen = [];
    try { seen = (JSON.parse(localStorage.getItem(SEEN_KEY)) || []).filter((x) => typeof x === "string" && /^[\w-]{1,32}$/.test(x)); } catch { /* none */ }
    const favs = loadGuestFavs().slice(0, 60);
    if (favs.length || seen.length) {
      const q = new URLSearchParams({ seed: favs.join(","), seen: seen.join(",") });
      fetch("/for-you/cards?" + q, { credentials: "same-origin" })
        .then((r) => (r.ok ? r.text() : ""))
        .then((html) => {
          if (!html.trim()) return;
          forYou.innerHTML = html;
          forYou.hidden = false;
          forYou.querySelectorAll(".reveal").forEach((el) => io.observe(el));
          loadGuestFavs().forEach((id) => forYou.querySelectorAll(`[data-fav="${id}"]`).forEach((b) => setFav(b, true, tr("В избранном"), tr("В избранное"))));
        })
        .catch(() => { /* offline: the block stays hidden */ });
    }
  }

  /* Receipt: print or save as PDF */
  document.addEventListener("click", (e) => {
    if (e.target.closest("[data-print]")) window.print();
  });

  function setFav(b, on, onText, offText) {
    b.classList.toggle("is-on", on);
    b.setAttribute("aria-pressed", on ? "true" : "false");
    const label = $("span", b);
    if (label) label.textContent = on ? onText : offText;
  }

  function toast(msg) {
    let t = $(".flash");
    if (!t) {
      t = document.createElement("div");
      t.className = "flash";
      t.setAttribute("role", "status");
      document.body.append(t);
    }
    t.textContent = msg;
    t.classList.add("is-on");
    clearTimeout(t._h);
    t._h = setTimeout(() => t.classList.remove("is-on"), 2600);
  }

  /* Installable app: service worker (offline page, cached static files) */
  if ("serviceWorker" in navigator && location.protocol !== "file:") {
    addEventListener("load", () => navigator.serviceWorker.register("/sw.js").catch(() => {}));
  }
  const retry = $("[data-retry]");
  if (retry) {
    retry.addEventListener("click", (e) => { e.preventDefault(); location.reload(); });
    addEventListener("online", () => location.reload());
  }
  /* Catalogue: grid or list; the cookie lets the server render the same view next time (no flash) */
  const viewGrid = $("[data-view-grid]");
  $$("[data-view]").forEach((b) => b.addEventListener("click", () => {
    const list = b.dataset.view === "list";
    if (viewGrid) viewGrid.classList.toggle("is-list", list);
    $$("[data-view]").forEach((x) => { const on = x === b; x.classList.toggle("is-on", on); x.setAttribute("aria-pressed", String(on)); });
    document.cookie = "view=" + (list ? "list" : "grid") + "; path=/; max-age=31536000; samesite=lax";
  }));

  /* «Предложить цену»: quick amounts fill the field */
  $$("[data-offer]").forEach((b) => b.addEventListener("click", () => {
    const input = b.closest("form").querySelector('input[name="price"]');
    input.value = b.dataset.offer; input.focus();
  }));
  /* Catalogue «Показать ещё»: the next cards are fetched and added under the ones already shown */
  const more = $("[data-more]");
  if (more && viewGrid) {
    more.addEventListener("click", async (e) => {
      e.preventDefault();
      more.setAttribute("aria-busy", "true");
      try {
        const r = await fetch(more.href, { headers: { "x-requested-with": "fetch" } });
        if (!r.ok) throw new Error(String(r.status));
        const tpl = document.createElement("template");
        tpl.innerHTML = await r.text();
        const next = tpl.content.querySelector("[data-more-next]");
        if (next) next.remove();
        const start = viewGrid.children.length;
        viewGrid.append(tpl.content);
        [...viewGrid.children].slice(start).forEach((c, i) => {
          c.style.setProperty("--i", i % 8);
          if (c.classList.contains("reveal")) io.observe(c);
          const fav = c.querySelector("[data-fav]");
          if (fav && !signedIn && loadGuestFavs().includes(fav.dataset.fav)) setFav(fav, true, tr("В избранном"), tr("В избранное"));
        });
        if (next) {
          const u = new URL(more.href, location.href);
          u.searchParams.set("page", next.dataset.moreNext);
          more.href = u.toString();
        } else {
          more.parentElement.remove();
        }
      } catch (err) {
        location.href = more.href; // fall back to the plain link
      } finally {
        more.removeAttribute("aria-busy");
      }
    });
  }


  /* Ипотечный калькулятор (core/realty.py): аннуитет, пересчёт на каждый ввод */
  const mort = $("[data-mortgage]");
  if (mort) {
    const f = (k) => $(`[data-m="${k}"]`, mort), out = (k) => $(`[data-out="${k}"]`, mort);
    const fmt = (v) => Math.round(v).toLocaleString("ru-RU").replace(/,/g, " ") + " ₸";
    const num = (el) => parseFloat(String(el.value).replace(/[^\d.,]/g, "").replace(",", ".")) || 0;
    const calc = () => {
      const price = num(f("price")), down = price * Math.min(95, num(f("down"))) / 100;
      const rate = num(f("rate")), n = Math.round(num(f("years")) * 12), loan = price - down;
      if (!(price > 0 && n > 0 && n <= 420 && rate <= 60)) { ["monthly", "down", "loan", "overpay", "income"].forEach((k) => { out(k).textContent = "—"; }); return; }
      const r = rate / 1200, m = r ? loan * r / (1 - Math.pow(1 + r, -n)) : loan / n;
      out("monthly").textContent = fmt(m); out("down").textContent = fmt(down); out("loan").textContent = fmt(loan);
      out("overpay").textContent = fmt(Math.max(0, m * n - loan)); out("income").textContent = fmt(m * 2);
    };
    $$("[data-m]", mort).forEach((el) => el.addEventListener("input", calc));
    $$("[data-preset]", mort).forEach((b) => b.addEventListener("click", () => {
      f("rate").value = b.dataset.rate; f("down").value = b.dataset.down; f("years").value = b.dataset.years;
      $$("[data-preset]", mort).forEach((x) => x.classList.toggle("is-on", x === b)); calc();
    }));
    calc();
  }

  /* Посуточная аренда: календарь на 2 месяца; гость выбирает заезд и выезд, хозяин отмечает занятые ночи */
  const stay = $("[data-stay]");
  if (stay) {
    const cal = $("[data-stay-cal]", stay), owner = !!stay.dataset.owner, price = +stay.dataset.price || 0;
    const busy = new Set(JSON.parse($("[data-stay-busy]", stay)?.textContent || "[]"));
    const months = cal.dataset.months.split(","), wd = cal.dataset.days.split(",");
    const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
    const today = new Date(); today.setHours(0, 0, 0, 0);
    const inEl = $("[data-stay-in]", stay), outEl = $("[data-stay-out]", stay), total = $("[data-stay-total]", stay);
    const daysEl = $("[data-stay-days]", stay);
    if (inEl) { inEl.min = iso(today); outEl.min = iso(new Date(today.getTime() + 864e5)); }
    const nightsOf = () => {
      if (!inEl || !inEl.value || !outEl.value) return [];
      const a = new Date(inEl.value + "T00:00"), b = new Date(outEl.value + "T00:00"), out = [];
      for (let d = new Date(a); d < b && out.length <= 400; d.setDate(d.getDate() + 1)) out.push(iso(d));
      return out;
    };
    const draw = () => {
      const picked = new Set(nightsOf());
      cal.replaceChildren();
      for (let k = 0; k < 2; k++) {
        const first = new Date(today.getFullYear(), today.getMonth() + k, 1);
        const box = document.createElement("div"); box.className = "stay__month";
        const h = document.createElement("b"); h.textContent = `${months[first.getMonth()]} ${first.getFullYear()}`; box.append(h);
        const grid = document.createElement("div"); grid.className = "stay__grid";
        wd.forEach((w) => { const e = document.createElement("span"); e.className = "stay__wd"; e.textContent = w; grid.append(e); });
        for (let i = 0; i < (first.getDay() + 6) % 7; i++) grid.append(document.createElement("span"));
        for (let d = new Date(first); d.getMonth() === first.getMonth(); d.setDate(d.getDate() + 1)) {
          const key = iso(d), past = d < today;
          const b = document.createElement("button"); b.type = "button"; b.textContent = d.getDate(); b.dataset.day = key;
          b.className = "stay__day" + (busy.has(key) ? " is-busy" : "") + (picked.has(key) ? " is-pick" : "");
          b.disabled = past || (!owner && busy.has(key));
          b.setAttribute("aria-pressed", busy.has(key) || picked.has(key) ? "true" : "false");
          grid.append(b);
        }
        box.append(grid); cal.append(box);
      }
      if (total) {
        const n = picked.size, clash = [...picked].some((d) => busy.has(d));
        total.textContent = !n ? "" : clash ? total.dataset.tplBusy
          : `${total.dataset.tplNights}: ${n} · ${total.dataset.tplTotal}: ${(n * price).toLocaleString("ru-RU").replace(/,/g, " ")} ₸`;
        total.classList.toggle("is-err", clash);
      }
    };
    cal.addEventListener("click", (e) => {
      const b = e.target.closest("[data-day]"); if (!b || b.disabled) return;
      const day = b.dataset.day;
      if (owner) {
        busy.has(day) ? busy.delete(day) : busy.add(day);
        daysEl.value = [...busy].sort().join(",");
      } else if (!inEl.value || outEl.value || day <= inEl.value) {
        inEl.value = day; outEl.value = "";
      } else {
        const next = new Date(day + "T00:00"); next.setDate(next.getDate() + 1); outEl.value = iso(next);
      }
      draw();
    });
    [inEl, outEl].forEach((el) => el && el.addEventListener("change", draw));
    draw();
  }

  /* «Модель» после «Марки»: подсказки моделей выбранной марки (форма объявления и фильтры каталога) */
  const models = (() => { try { return JSON.parse($("#model-map")?.textContent || "{}"); } catch (e) { return {}; } })();
  const fillModels = (list, makes) => {
    list.replaceChildren(...[...new Set(makes.flatMap((m) => models[m] || []))].map((v) => Object.assign(document.createElement("option"), { value: v })));
  };
  $$("[data-model-list]").forEach((list) => {
    const scope = list.closest("form") || document;
    const update = () => {
      const sel = $$('select[name="attr.Марка"]', scope).map((x) => x.value)
        .concat($$('input[name="attr"][value^="Марка:"]:checked', scope).map((x) => x.value.slice(6))).filter(Boolean);
      fillModels(list, sel.length ? sel : Object.keys(models));
    };
    scope.addEventListener("change", update);
    update();
  });
})();

// «Проверенный продавец»: the QR page waits until the signature in eGov Mobile is checked.
(() => {
  const box = document.querySelector("[data-sign-poll]");
  if (!box) return;
  const until = Date.now() + 5 * 60 * 1000;
  const tick = async () => {
    try {
      const r = await fetch(box.dataset.signPoll, { credentials: "same-origin" });
      if (r.ok && (await r.json()).status !== "pending") { location.href = "/profile#identity"; return; }
    } catch (_) { /* offline for a moment: try again */ }
    if (Date.now() > until) {
      box.querySelector("[data-sign-live]").hidden = true;
      box.querySelector("[data-sign-late]").hidden = false;
      return;
    }
    setTimeout(tick, 2500);
  };
  tick();
})();

// Safe deal: the seller's QR screen waits for the payment and shows «Оплачено» without a reload.
(() => {
  const box = document.querySelector("[data-qr-poll]");
  if (!box) return;
  const wait = box.querySelector("[data-qr-wait]"), ok = box.querySelector("[data-qr-ok]");
  let stopped = false;
  const tick = async () => {
    if (stopped) return;
    try {
      const r = await fetch(box.dataset.qrPoll, { credentials: "same-origin" });
      if (r.ok) {
        const data = await r.json();
        if (data.paid) {
          stopped = true;
          if (wait) wait.hidden = true;
          if (ok) {
            ok.hidden = false;
            const link = ok.querySelector("[data-qr-order]");
            if (link && data.order) link.href = `/order/${encodeURIComponent(data.order)}`;
          }
          if (navigator.vibrate) navigator.vibrate(200);
          return;
        }
      }
    } catch (_) { /* offline for a moment: try again */ }
    setTimeout(tick, document.hidden ? 8000 : 2500);
  };
  setTimeout(tick, 2500);
})();
