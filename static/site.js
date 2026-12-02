// Sortable tables, filter bars and chart tooltips. No dependencies.
// A table with class "sortable" sorts on th[data-sort] by each item's data-s-<key>. Items are the rows of the first
// tbody, or, for table.grouped, the tbodies themselves (one per text, so a row and its details move together).
// A .filters[data-for=<table id>] bar filters items by data-<filter>, data-flags and text, and keeps its state in
// the address bar so a filtered view can be shared.
(() => {
  const num = v => (v === null || v === "" || isNaN(+v) ? null : +v);

  function setup(table) {
    const grouped = table.classList.contains("grouped");
    const items = grouped ? [...table.tBodies] : [...table.tBodies[0].rows];
    const parent = grouped ? table : table.tBodies[0];
    const bar = table.id ? document.querySelector(`.filters[data-for="${table.id}"]`) : null;
    const ths = [...table.querySelectorAll("th[data-sort]")];
    let key = null, dir = 1;

    function sort() {
      if (!key) return;
      const val = el => { const v = el.getAttribute("data-s-" + key); const n = num(v); return n === null ? (v || "") : n; };
      items.sort((a, b) => {
        const x = val(a), y = val(b);
        return (typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y))) * dir;
      });
      items.forEach(el => parent.appendChild(el));
      ths.forEach(th => th.setAttribute("aria-sort", th.dataset.sort === key ? (dir > 0 ? "ascending" : "descending") : "none"));
    }

    function apply() {
      if (!bar) return;
      const sel = [...bar.querySelectorAll("select[data-filter]")].filter(s => s.value).map(s => [s.dataset.filter, s.value]);
      const flags = [...bar.querySelectorAll("input[data-flag]:checked")].map(i => i.dataset.flag);
      const q = (bar.querySelector("input[type=search]")?.value || "").trim().toLowerCase();
      let shown = 0;
      items.forEach(el => {
        if (q && el._q === undefined) el._q = el.textContent.toLowerCase();
        const f = " " + (el.dataset.flags || "") + " ";
        const ok = sel.every(([k, v]) => el.getAttribute("data-" + k) === v) && flags.every(x => f.includes(" " + x + " ")) && (!q || el._q.includes(q));
        el.hidden = !ok;
        if (ok) shown++;
      });
      const count = bar.querySelector(".count");
      if (count) count.textContent = `${shown} of ${items.length} shown`;
    }

    function save() {
      if (!bar) return;
      const p = new URLSearchParams();
      bar.querySelectorAll("select[data-filter]").forEach(s => s.value && p.set(s.dataset.filter, s.value));
      const f = [...bar.querySelectorAll("input[data-flag]:checked")].map(i => i.dataset.flag);
      if (f.length) p.set("only", f.join(","));
      const q = bar.querySelector("input[type=search]")?.value.trim();
      if (q) p.set("q", q);
      if (key) p.set("sort", (dir < 0 ? "-" : "") + key);
      const qs = p.toString();
      history.replaceState(null, "", (qs ? "?" + qs : location.pathname) + location.hash);
    }

    function load() {
      if (!bar) return;
      const p = new URLSearchParams(location.search);
      bar.querySelectorAll("select[data-filter]").forEach(s => { if (p.has(s.dataset.filter)) s.value = p.get(s.dataset.filter); });
      const f = (p.get("only") || "").split(",");
      bar.querySelectorAll("input[data-flag]").forEach(i => { i.checked = f.includes(i.dataset.flag); });
      const s = bar.querySelector("input[type=search]");
      if (s && p.has("q")) s.value = p.get("q");
      const so = p.get("sort");
      if (so) { dir = so.startsWith("-") ? -1 : 1; key = so.replace(/^-/, ""); }
    }

    ths.forEach(th => {
      th.tabIndex = 0;
      const go = () => {
        if (key === th.dataset.sort) dir = -dir;
        else { key = th.dataset.sort; dir = th.dataset.dir === "asc" ? 1 : -1; }
        sort(); save();
      };
      th.addEventListener("click", go);
      th.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(); } });
    });
    if (bar) {
      bar.addEventListener("input", () => { apply(); save(); });
      bar.querySelector(".reset")?.addEventListener("click", () => {
        bar.querySelectorAll("select").forEach(s => { s.value = ""; });
        bar.querySelectorAll("input[type=checkbox]").forEach(i => { i.checked = false; });
        const s = bar.querySelector("input[type=search]"); if (s) s.value = "";
        apply(); save();
      });
    }
    load(); sort(); apply();
  }

  document.querySelectorAll("table.sortable").forEach(setup);

  // Open the text a link points at (#t-<sample id>), even if a filter hid it.
  const target = location.hash.startsWith("#t-") && document.getElementById(location.hash.slice(1));
  if (target) {
    target.hidden = false;
    target.classList.add("target");
    const d = target.querySelector("details"); if (d) d.open = true;
    target.scrollIntoView({ block: "start" });
  }

  // Tabs: [data-tabs] buttons switch the [data-panel] siblings. Without JS every panel stays visible.
  document.querySelectorAll("[data-tabs]").forEach(list => {
    const box = list.parentElement;
    const panels = [...box.querySelectorAll("[data-panel]")];
    const show = i => {
      list.querySelectorAll("[data-tab]").forEach(b => b.setAttribute("aria-selected", b.dataset.tab === String(i)));
      panels.forEach(p => { p.hidden = p.dataset.panel !== String(i); });
    };
    list.addEventListener("click", e => { const b = e.target.closest("[data-tab]"); if (b) show(b.dataset.tab); });
    show(0);
  });

  // Leaderboard view switch: one pre-rendered table per text type.
  document.querySelectorAll("[data-board]").forEach(b => {
    const sel = b.querySelector("[data-view-select]");
    if (!sel) return;
    const note = b.querySelector("[data-view-note]");
    sel.addEventListener("change", () => {
      b.querySelectorAll("[data-view]").forEach(v => { v.hidden = v.dataset.view !== sel.value; });
      if (note) note.hidden = sel.value === "all";
    });
  });

  // Theme toggle: remembers the choice; without one the system setting applies.
  const tt = document.querySelector(".theme-toggle");
  if (tt) tt.addEventListener("click", () => {
    const cur = document.documentElement.getAttribute("data-theme") || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
    const next = cur === "dark" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    try { localStorage.setItem("theme", next); } catch (e) {}
  });

  // Announcement bar: shown until dismissed, once per month.
  const an = document.querySelector(".announce");
  if (an) {
    const key = "announce:" + an.dataset.announce;
    let seen = false;
    try { seen = localStorage.getItem(key) === "1"; } catch (e) {}
    an.hidden = seen;
    an.querySelector(".announce-x").addEventListener("click", () => { an.hidden = true; try { localStorage.setItem(key, "1"); } catch (e) {} });
  }

  // Chart tooltips: any element with data-tip.
  const tip = document.createElement("div");
  tip.className = "tip"; tip.hidden = true; tip.setAttribute("role", "tooltip");
  document.body.appendChild(tip);
  let active = null;
  document.addEventListener("pointerover", e => {
    const el = e.target.closest("[data-tip]");
    if (el === active) return;
    active = el;
    if (!el) { tip.hidden = true; return; }
    tip.textContent = el.dataset.tip; tip.hidden = false;
  });
  document.addEventListener("pointermove", e => {
    if (tip.hidden) return;
    const x = Math.max(8, Math.min(e.clientX + 14, innerWidth - tip.offsetWidth - 8));
    const y = e.clientY + 18 + tip.offsetHeight > innerHeight ? e.clientY - tip.offsetHeight - 12 : e.clientY + 18;
    tip.style.left = x + "px"; tip.style.top = y + "px";
  });
  document.addEventListener("scroll", () => { tip.hidden = true; active = null; }, { passive: true });
})();
