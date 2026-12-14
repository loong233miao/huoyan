"use strict";

// Opening stage, command palette, card spotlight and scroll reveals.
// Loaded after app.js; it only reads `state` and dispatches the app's own data-action buttons.
(() => {
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const intro = document.getElementById("intro");
  const root = document.documentElement;
  const finePointer = matchMedia("(hover: hover) and (pointer: fine)").matches;
  const introTemplate = intro?.cloneNode(true);
  document.querySelector(".brand")?.addEventListener("click", event => {
    event.preventDefault();
    if (document.getElementById("intro") || !introTemplate) return;
    root.classList.remove("no-intro");
    const replay = introTemplate.cloneNode(true);
    document.body.append(replay);
    startIntro(replay, true);
  });

  const TRACKS = ["营业收入", "归母净利润", "扣非净利润", "经营现金流", "存货", "应收账款", "毛利率", "期间费用"];
  const DEMO_VALUES = ["128.60 亿", "24.80 亿", "23.10 亿", "9.70 亿", "18.20 亿", "31.50 亿", "36.40%", "8.20 亿"];

  // Split heading text into per-character spans so it can ink in gently (text and <br> only).
  function splitChars(el) {
    if (!el || el.dataset.split || reduce) return;
    if ([...el.children].some(c => c.tagName !== "BR")) return;
    let n = 0;
    el.dataset.split = "1";
    el.setAttribute("aria-label", el.textContent);
    el.innerHTML = [...el.childNodes].map(node => node.nodeType === 3
      ? [...node.textContent].map(c => `<span class="ch" aria-hidden="true" style="--i:${n++}">${c}</span>`).join("")
      : "<br>").join("");
    el.classList.add("in");
  }

  /* ---------- Opening stage: one slogan, one screen ---------- */
  function startIntro(intro = document.getElementById("intro"), replay = false) {
    if (!intro) return;
    if (root.classList.contains("no-intro")) { intro.remove(); return; }
    root.classList.add("intro-open");
    const background = [...document.querySelectorAll(".sidebar, .app-shell")];
    background.forEach(el => { el.inert = true; });
    const canvas = intro.querySelector("#intro-canvas");
    const ctx = canvas.getContext("2d");
    const born = performance.now();
    let w = 0, h = 0, raf = 0, last = born;
    const lens = { x: 0, y: 0, tx: 0, ty: 0, r: 92, mouse: false };
    let bars = [];

    function resize() {
      const dpr = Math.min(2, devicePixelRatio || 1);
      w = intro.clientWidth; h = intro.clientHeight;
      canvas.width = w * dpr; canvas.height = h * dpr;
      canvas.style.width = `${w}px`; canvas.style.height = `${h}px`;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      const colors = ["#d4552f", "#c9a45c", "#7f9a7c", "#e8dfd0"];
      bars = TRACKS.flatMap((label, i) => [0, 1].map(k => ({
        track: i, label: k ? "" : label,
        x: k ? w * .86 + i * 5 : w * (mobile() ? .32 : .61) + (i % 3) * 20,
        w: mobile() ? 130 : 200,
        speed: (k ? 7 : 11) + Math.random() * 10, color: colors[(i + k) % colors.length]
      })));
      lens.r = mobile() ? 62 : 96;
      if (!lens.mouse) { lens.x = lens.tx = w * (mobile() ? .58 : .73); lens.y = lens.ty = trackY(3); }
      if (reduce || !finePointer) paint(born);
    }

    const mobile = () => w < 700;
    const trackY = i => h * (mobile() ? .62 : .36) + i * (mobile() ? 26 : 44);
    const left = () => mobile() ? 0 : w * .5;
    const playhead = () => reduce ? w * .73 : left() + ((performance.now() * .045) % (w - left() + 120)) - 60;
    function diamond(x, y, r) { ctx.beginPath(); ctx.moveTo(x, y - r); ctx.lineTo(x + r, y); ctx.lineTo(x, y + r); ctx.lineTo(x - r, y); ctx.closePath(); ctx.fill(); }

    // Profit keeps climbing while cash stays flat: the pattern this product is built to catch.
    function curves(alpha) {
      if (mobile()) return;
      const x0 = w * .56, x1 = w * .88, base = h * .1, span = h * .17;
      const t = reduce ? 1 : Math.min(1, (performance.now() - born) / 3200);
      const draw = (fn, color, label) => {
        ctx.strokeStyle = color; ctx.globalAlpha = .85 * alpha; ctx.lineWidth = 1.6;
        ctx.beginPath();
        for (let s = 0; s <= t + 1e-9; s += .01) { const x = x0 + (x1 - x0) * s, y = fn(s); s ? ctx.lineTo(x, y) : ctx.moveTo(x, y); }
        ctx.stroke();
        if (t >= 1) { ctx.fillStyle = color; ctx.font = `13px "Microsoft YaHei UI", sans-serif`; ctx.fillText(label, x1 + 10, fn(1) + 4); }
        ctx.globalAlpha = 1; ctx.lineWidth = 1;
      };
      draw(s => base + span - span * Math.pow(s, 1.6) * 1.05 + Math.sin(s * 9) * 4, "#efe8dc", "利润");
      draw(s => base + span - span * .3 * Math.sin(s * 2.4) + s * 10, "#d4552f", "现金");
    }

    function scene(alpha, focus) {
      ctx.lineWidth = 1;
      ctx.strokeStyle = `rgba(239,232,220,${.04 * alpha})`;
      for (let x = -80; x < w + 120; x += 84) { ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x - 46, h); ctx.stroke(); }
      for (let i = 0; i < TRACKS.length; i++) {
        ctx.strokeStyle = `rgba(239,232,220,${.08 * alpha})`;
        ctx.beginPath(); ctx.moveTo(left(), trackY(i)); ctx.lineTo(w, trackY(i)); ctx.stroke();
      }
      const play = playhead();
      ctx.font = `12px "Microsoft YaHei UI", sans-serif`;
      ctx.save(); ctx.beginPath(); ctx.rect(left(), 0, w, h); ctx.clip();
      for (const b of bars) {
        const y = trackY(b.track);
        const hit = play > b.x && play < b.x + b.w;
        ctx.globalAlpha = focus ? 1 : (hit ? .4 : .2) * alpha;
        ctx.fillStyle = b.color;
        ctx.fillRect(b.x, y - 4, b.w, 8);
        diamond(b.x, y, 5); diamond(b.x + b.w, y, 5);
        if (focus) {
          ctx.strokeStyle = "#fff2d9";
          ctx.lineWidth = 1.2;
          ctx.strokeRect(b.x, y - 5, b.w, 10);
          ctx.lineWidth = 1;
        }
        if (b.label) { ctx.globalAlpha = (focus ? .95 : .4) * Math.min(1, alpha); ctx.fillStyle = "#efe8dc"; ctx.fillText(b.label, b.x + 2, y - 11); }
        ctx.globalAlpha = 1;
      }
      ctx.restore();
      ctx.strokeStyle = `rgba(212,85,47,${.7 * Math.min(1, alpha)})`;
      ctx.beginPath(); ctx.moveTo(play, trackY(0) - 34); ctx.lineTo(play, trackY(TRACKS.length - 1) + 22); ctx.stroke();
      ctx.fillStyle = "#d4552f"; diamond(play, trackY(0) - 34, 6);
      curves(Math.min(1, alpha));
    }

    function paint(now) {
      ctx.clearRect(0, 0, w, h);
      scene(1, false);
      // The lens: a magnified, fully lit copy of the scene clipped to a circle.
      const r = lens.r;
      ctx.save();
      ctx.beginPath(); ctx.arc(lens.x, lens.y, r, 0, Math.PI * 2); ctx.clip();
      ctx.fillStyle = "rgba(14,12,10,.6)"; ctx.fillRect(lens.x - r, lens.y - r, r * 2, r * 2);
      ctx.translate(lens.x, lens.y); ctx.scale(1.3, 1.3); ctx.translate(-lens.x, -lens.y);
      scene(1.5, true);
      ctx.restore();
      // Read only intersecting bars; the opening uses illustrative data, never report facts.
      const visible = bars.filter(b => {
        const dx = Math.max(b.x - lens.x, 0, lens.x - b.x - b.w) * 1.3;
        const dy = (trackY(b.track) - lens.y) * 1.3;
        return dx * dx + dy * dy < (r - 10) ** 2;
      }).sort((a, b) => Math.abs(trackY(a.track) - lens.y) - Math.abs(trackY(b.track) - lens.y));
      const selected = visible[0];
      canvas.dataset.lensReading = selected ? `${TRACKS[selected.track]} ${DEMO_VALUES[selected.track]}` : "";
      if (selected) {
        ctx.save();
        ctx.beginPath(); ctx.arc(lens.x, lens.y, r - 2, 0, Math.PI * 2); ctx.clip();
        ctx.fillStyle = "rgba(20,17,14,.94)";
        ctx.fillRect(lens.x - r, lens.y + r * .22, r * 2, r * .8);
        ctx.textAlign = "center";
        ctx.fillStyle = "#d6ccbb"; ctx.font = '11px "Microsoft YaHei UI", sans-serif';
        ctx.fillText(`示意 · ${TRACKS[selected.track]}`, lens.x, lens.y + r * .43);
        ctx.fillStyle = "#fff2d9"; ctx.font = '600 17px "Microsoft YaHei UI", sans-serif';
        ctx.fillText(DEMO_VALUES[selected.track], lens.x, lens.y + r * .68);
        ctx.restore();
      }
      ctx.strokeStyle = "rgba(239,232,220,.5)"; ctx.beginPath(); ctx.arc(lens.x, lens.y, r, 0, Math.PI * 2); ctx.stroke();
      ctx.setLineDash([2, 6]); ctx.strokeStyle = "rgba(212,85,47,.8)";
      ctx.beginPath(); ctx.arc(lens.x, lens.y, r + 9, now / 2400, now / 2400 + Math.PI * 1.4); ctx.stroke(); ctx.setLineDash([]);
    }

    function frame(now) {
      if (now - last < 1000 / 30) { raf = requestAnimationFrame(frame); return; }
      const dt = Math.min(64, now - last) / 1000; last = now;
      for (const b of bars) { b.x += b.speed * dt; if (b.x > w + 40) b.x = left() - b.w - Math.random() * 160; }
      if (!lens.mouse && finePointer) { const t = now / 1000; lens.tx = w * (.73 + .11 * Math.sin(t * .22)); lens.ty = trackY(3) + 60 * Math.sin(t * .33); }
      const follow = 1 - Math.exp(-dt * 14);
      lens.x += (lens.tx - lens.x) * follow; lens.y += (lens.ty - lens.y) * follow;
      paint(now);
      raf = requestAnimationFrame(frame);
    }

    function onVisibility() {
      cancelAnimationFrame(raf);
      if (!document.hidden && !reduce && finePointer && !intro.classList.contains("leaving")) {
        last = performance.now();
        raf = requestAnimationFrame(frame);
      }
    }

    function enter(x = innerWidth / 2, y = innerHeight / 2) {
      if (intro.classList.contains("leaving")) return;
      try { sessionStorage.setItem("hy-entered-original", "1"); } catch { /* storage may be blocked */ }
      intro.style.setProperty("--ox", `${x}px`); intro.style.setProperty("--oy", `${y}px`);
      intro.classList.add("leaving");
      root.classList.remove("intro-open");
      document.body.classList.add("app-arrive");
      const done = () => {
        cancelAnimationFrame(raf); removeEventListener("resize", resize);
        document.removeEventListener("keydown", onKey, true);
        document.removeEventListener("visibilitychange", onVisibility);
        background.forEach(el => { el.inert = false; });
        intro.remove(); document.getElementById("main-content")?.focus({ preventScroll: true });
      };
      reduce ? done() : setTimeout(done, 1050);
      setTimeout(() => document.body.classList.remove("app-arrive"), 1900);
    }

    intro.addEventListener("pointermove", e => { if (finePointer && !reduce && e.pointerType === "mouse") { lens.mouse = true; lens.tx = e.clientX; lens.ty = e.clientY; } });
    intro.addEventListener("pointerleave", () => { lens.mouse = false; });
    intro.addEventListener("click", e => {
      if (e.target.closest("[data-intro-enter]")) enter(e.clientX || innerWidth / 2, e.clientY || innerHeight / 2);
    });
    function onKey(e) {
      if (!intro.isConnected || intro.classList.contains("leaving")) return;
      if (e.isComposing || e.repeat) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      enter();
    }
    document.addEventListener("keydown", onKey, true);
    document.addEventListener("visibilitychange", onVisibility);
    addEventListener("resize", resize);
    resize();
    splitChars(intro.querySelector("#intro-title"));
    intro.querySelector("#intro-sub")?.classList.add("in");
    if (!reduce && finePointer) raf = requestAnimationFrame(frame);
    else paint(born);
    intro.querySelector(".intro-cta")?.focus({ preventScroll: true, focusVisible: false });
  }

  /* ---------- Command palette (Ctrl/Cmd + K): local navigation only ---------- */
  const palette = document.createElement("dialog");
  palette.id = "palette";
  palette.setAttribute("aria-label", "查找报告和操作");
  palette.innerHTML = `<div class="pal-head"><svg aria-hidden="true"><use href="#i-search"/></svg><input id="pal-input" type="search" autocomplete="off" placeholder="公司、首字母、代码、年份或功能" aria-label="查找"><kbd>Esc</kbd></div><div id="pal-list" role="listbox"></div><p class="pal-hint">↑ ↓ 选择 · Enter 打开 · 只做本地跳转</p>`;
  document.body.append(palette);
  let palIndex = 0, palItems = [], palReturn = null;
  const escape = v => String(v ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

  // Reuse the app's delegated click handler instead of duplicating its logic.
  function dispatch(attrs) {
    const b = document.createElement("button");
    b.hidden = true;
    Object.entries(attrs).forEach(([k, v]) => { b.dataset[k] = v; });
    document.body.append(b); b.click(); b.remove();
  }

  function paletteItems(q) {
    q = normalizeReportQuery(q);
    const reports = state.reports.filter(r => matchesSavedReport(r, q)).map(r => {
      const {name, code, year} = reportTitle(r);
      return { label: `${name}${r.interim ? ` · ${periodLabel(r.interim)}` : year ? ` · ${year} 年报` : ""}`,
        sub: code || "报告", go: () => dispatch({ action: "open-report", id: r.id }) };
    });
    const actions = [
      ["报告资料库", "页面", () => dispatch({ view: "library" })],
      ["并排对比", "页面", () => dispatch({ view: "compare" })],
      ["年报经营坐标", "页面", () => dispatch({ view: "statistics" })],
      ["规则与方法", "页面", () => dispatch({ view: "rules" })],
      ["运行状态", "页面", () => dispatch({ view: "status" })],
      ["上传财报", "操作", () => dispatch({ action: "upload" })],
      ["重看开场", "操作", () => document.querySelector(".brand")?.click()]
    ].map(([label, sub, go]) => ({ label, sub, key: label, go }));
    return [...reports, ...actions.filter(i => !q || i.key.includes(q))];
  }

  function renderPalette() {
    palItems = paletteItems(palette.querySelector("#pal-input").value);
    palIndex = Math.min(palIndex, Math.max(0, palItems.length - 1));
    palette.querySelector("#pal-list").innerHTML = palItems.length
      ? palItems.map((it, i) => `<button type="button" role="option" class="pal-item" aria-selected="${i === palIndex}" data-pal="${i}"><span>${escape(it.label)}</span><small>${escape(it.sub)}</small></button>`).join("")
      : `<p class="pal-empty">没有匹配的报告或操作</p>`;
  }

  function openPalette() {
    if (palette.open || document.getElementById("intro")) return;
    palReturn = document.activeElement;
    palIndex = 0;
    palette.querySelector("#pal-input").value = "";
    renderPalette();
    palette.showModal();
    palette.querySelector("#pal-input").focus();
  }
  function runPalette(i) { const it = palItems[i]; if (!it) return; palette.close(); it.go(); }

  palette.addEventListener("input", () => { palIndex = 0; renderPalette(); });
  palette.addEventListener("click", e => {
    const b = e.target.closest("[data-pal]");
    if (b) runPalette(Number(b.dataset.pal));
    else if (e.target === palette) palette.close();
  });
  palette.addEventListener("keydown", e => {
    if ((e.key === "ArrowDown" || e.key === "ArrowUp") && palItems.length) {
      e.preventDefault();
      palIndex = (palIndex + (e.key === "ArrowDown" ? 1 : -1) + palItems.length) % palItems.length;
      renderPalette();
      palette.querySelector(`[data-pal="${palIndex}"]`)?.scrollIntoView({ block: "nearest" });
    } else if (e.key === "Enter") { e.preventDefault(); runPalette(palIndex); }
  });
  palette.addEventListener("close", () => palReturn?.focus?.());
  document.addEventListener("keydown", e => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); palette.open ? palette.close() : openPalette(); }
  });
  document.addEventListener("click", e => { if (e.target.closest("[data-palette]")) openPalette(); });

  /* ---------- Card spotlight: light follows the pointer instead of lifting cards ---------- */
  let cardFrame = 0, cardPointer;
  document.addEventListener("pointermove", e => {
    if (reduce || !finePointer) return;
    cardPointer = { card: e.target.closest?.(".lib-card, .an-card, .upload-card, .kpi"), x: e.clientX, y: e.clientY };
    if (cardFrame) return;
    cardFrame = requestAnimationFrame(() => {
      cardFrame = 0;
      const { card, x, y } = cardPointer;
      if (!card?.isConnected) return;
      const r = card.getBoundingClientRect();
      card.style.setProperty("--mx", `${x - r.left}px`);
      card.style.setProperty("--my", `${y - r.top}px`);
    });
  }, { passive: true });

  /* ---------- Desk light: a warm glow trails the pointer on the ink desk ---------- */
  if (!reduce && matchMedia("(pointer: fine)").matches) {
    let pending = false, lx = 0, ly = 0;
    document.addEventListener("pointermove", e => {
      lx = e.clientX; ly = e.clientY;
      if (pending) return;
      pending = true;
      requestAnimationFrame(() => { pending = false; root.style.setProperty("--lx", `${lx}px`); root.style.setProperty("--ly", `${ly}px`); });
    }, { passive: true });
  }

  /* ---------- Scroll reveal for freshly rendered cards ---------- */
  const main = document.getElementById("main-content");
  if (!reduce && "IntersectionObserver" in window && main) {
    root.classList.add("has-reveal");
    const io = new IntersectionObserver(entries => entries.forEach(en => {
      if (en.isIntersecting) { en.target.classList.add("is-in"); io.unobserve(en.target); }
    }), { rootMargin: "0px 0px -4% 0px" });
    const tag = () => { main.querySelectorAll(".home-head h1, .library-heading h1, .subpage-heading h1, .methods-hero h1").forEach(splitChars); main.querySelectorAll(".lib-card, .an-card, .methods-topic, .service, .diagnosis-card, .methods-checks article").forEach((el, i) => {
      if (el.dataset.rv) return;
      el.dataset.rv = "1";
      el.style.setProperty("--rv", `${Math.min(i, 8) * 45}ms`);
      io.observe(el);
    }); };
    new MutationObserver(tag).observe(main, { childList: true, subtree: true });
    tag();
  }

  /* ---------- Analysis stages: click a stage to read what it actually found; one open at a time ---------- */
  document.addEventListener("click", e => {
    const btn = e.target.closest?.("[data-stage]");
    if (!btn) return;
    const line = btn.closest(".stage-line");
    const open = btn.getAttribute("aria-expanded") !== "true";
    line.querySelectorAll("[data-stage]").forEach(b => {
      const on = b === btn && open;
      b.setAttribute("aria-expanded", String(on));
      b.parentElement.classList.toggle("open", on);
      b.nextElementSibling.hidden = !on;
    });
  });

  /* ---------- Profit / cash lens: hovering one figure brings its counterpart forward ---------- */
  const pairOn = (el, on) => {
    const grid = el.closest(".kpi-grid");
    if (!grid) return;
    grid.classList.toggle("pairing", on);
    grid.querySelectorAll(`[data-pair="${el.dataset.pair}"]`).forEach(k => k.classList.toggle("paired", on));
  };
  document.addEventListener("pointerover", e => { const k = e.target.closest?.(".kpi[data-pair]"); if (k && !k.contains(e.relatedTarget)) pairOn(k, true); });
  document.addEventListener("pointerout", e => { const k = e.target.closest?.(".kpi[data-pair]"); if (k && !k.contains(e.relatedTarget)) pairOn(k, false); });
  document.addEventListener("focusin", e => { const k = e.target.closest?.(".kpi[data-pair]"); if (k) pairOn(k, true); });
  document.addEventListener("focusout", e => { const k = e.target.closest?.(".kpi[data-pair]"); if (k) pairOn(k, false); });

  startIntro();
})();
