// Small helpers: disable a button while its form submits.
document.addEventListener("submit", (e) => {
  if (e.target.matches("[data-scan], [data-island]")) return;  // these forms are handled by the island below
  const btn = e.target.querySelector("button[data-busy]");
  if (btn) { btn.dataset.idle = btn.textContent; btn.disabled = true; btn.classList.add("is-busy"); btn.textContent = btn.dataset.busy; }
});
// Back button restores the page from cache: undo the busy state so the button works again.
addEventListener("pageshow", (e) => {
  if (!e.persisted) return;
  document.querySelectorAll("button.is-busy").forEach((b) => { b.disabled = false; b.classList.remove("is-busy"); b.textContent = b.dataset.idle; });
});

// Scan island: shows the background scan on every page. Scan buttons start it without leaving the page.
(function () {
  const el = document.getElementById("scan-island");
  if (!el) return;
  const $ = (sel) => el.querySelector(sel);
  const title = $(".island-title"), sub = $(".island-sub"), bar = $(".island-bar span"), close = $(".island-close");
  const toggle = $(".island-toggle"), drop = $(".island-drop"), list = $(".island-sites");
  const icons = Object.fromEntries([...$("#island-icons").content.querySelectorAll("[data-icon]")].map((n) => [n.dataset.icon, n]));
  const taskForms = "form[data-scan], form[data-island]";
  const WORD = { scan: "Scanning…", careers: "Checking…" };
  let timer = null;
  const plural = (n, w) => n + " " + w + (n === 1 ? "" : "s");

  // Sites list: one <li> per site, rebuilt only when its status changes (so the spinner does not restart on every poll)
  const rows = new Map();
  function renderSites(sites) {
    sites.forEach((src, i) => {
      let li = rows.get(src.id);
      if (!li) { li = document.createElement("li"); rows.set(src.id, li); }
      if (list.children[i] !== li) list.insertBefore(li, list.children[i] || null);
      const key = [src.status, src.new, src.count, src.reason, src.backlog, src.note].join("|");
      if (li.dataset.key === key) return;
      li.dataset.key = key; li.dataset.status = src.status;
      const state = document.createElement("span"); state.className = "isl-state";
      if (src.status === "pending") {
        state.innerHTML = '<span class="dots" aria-hidden="true"><i></i><i></i><i></i></span>';
      } else {
        state.append(icons[src.status === "error" ? "error" : src.status === "done" ? "done" : "running"].firstElementChild.cloneNode(true));
      }
      const name = document.createElement("span"); name.className = "isl-name"; name.textContent = src.name;
      const note = document.createElement("span"); note.className = "isl-note";
      const label = { pending: "waiting", running: "checking…" }[src.status];
      if (label) note.textContent = label;
      else if (src.note != null) { note.textContent = src.note; if (src.flag === "changed") note.style.fontWeight = "700"; }   // career check: the text comes ready
      else if (src.status === "error") note.textContent = src.reason || "failed";
      else if (src.new > 0) note.innerHTML = "<b>" + src.new + " new</b> · " + plural(src.count, "ad");
      else note.textContent = "nothing new · " + plural(src.count, "ad");
      if (src.backlog > 0 && !label && src.status !== "error") {
        note.append(" · ");
        const cap = document.createElement("span"); cap.className = "isl-cap";
        cap.title = "This scan's limit was reached. The rest is read on the next scan.";
        cap.textContent = "cap reached, " + src.backlog + " more waiting";
        note.append(cap);
      }
      li.replaceChildren(state, name, note);
    });
    while (list.children.length > sites.length) list.lastChild.remove();
  }

  // Open: hover (mouse), tap/click on the arrow (touch, keyboard), or keyboard focus inside. Escape closes.
  let pinned = false, hovered = false, focused = false;
  function syncOpen() {
    const open = !el.hidden && (pinned || hovered || focused);
    el.classList.toggle("open", open);
    toggle.setAttribute("aria-expanded", open);
    toggle.setAttribute("aria-label", open ? "Hide sites" : "Show sites");
    drop.setAttribute("aria-hidden", !open);
    list.querySelectorAll("a, button").forEach((n) => { n.tabIndex = open ? 0 : -1; });
  }
  const canHover = matchMedia("(hover: hover)");
  el.addEventListener("mouseenter", () => { if (canHover.matches) { hovered = true; syncOpen(); } });
  el.addEventListener("mouseleave", () => { hovered = false; syncOpen(); });
  el.addEventListener("focusin", (e) => { if (e.target.matches(":focus-visible")) { focused = true; syncOpen(); } });
  el.addEventListener("focusout", (e) => { if (!el.contains(e.relatedTarget)) { focused = false; syncOpen(); } });
  toggle.addEventListener("click", () => { if (pinned || hovered) { pinned = false; hovered = false; } else pinned = true; syncOpen(); });
  document.addEventListener("click", (e) => { if (pinned && !el.contains(e.target)) { pinned = false; syncOpen(); } });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && el.classList.contains("open")) { pinned = hovered = focused = false; syncOpen(); toggle.blur(); } });

  function render(st) {
    const running = st.state === "running", finished = st.state === "finished";
    el.hidden = !(running || finished);
    if (el.hidden) { pinned = hovered = focused = false; }
    renderSites(st.sources || []);
    syncOpen();
    const kind = st.kind || "scan";
    document.querySelectorAll(taskForms).forEach((f) => {
      const mine = (f.dataset.islandKind || "scan") === kind;
      f.querySelectorAll("[type=submit]").forEach((b) => {
        if (!b.dataset.label) b.dataset.label = b.textContent;
        b.textContent = running && mine ? WORD[kind] : b.dataset.label;
        if (f.matches("[data-island]")) b.disabled = running || b.dataset.never === "1";
      });
    });
    document.dispatchEvent(new CustomEvent("scan:state", { detail: { running } }));
    if (!running && !finished) return;
    const broken = st.broken || [];
    el.classList.toggle("is-careers", (st.kind || "scan") === "careers");
    el.classList.toggle("is-running", running);
    el.classList.toggle("is-done", finished);
    el.classList.toggle("has-errors", finished && (broken.length > 0 || !!st.error));
    close.hidden = !finished;
    if (kind === "careers") return renderCareers(st, running, finished);
    if (running) {
      title.textContent = "Scanning job sites";
      sub.textContent = (st.current ? st.current + " · " : "") + st.done + " of " + st.total + " sites";
      bar.style.width = (st.total ? Math.round(100 * st.done / st.total) : 0) + "%";
    } else {
      bar.style.width = "100%";
      title.textContent = st.error ? "Scan stopped" : "Scan finished";
      sub.textContent = st.error ? st.error : st.new + " new ad" + (st.new === 1 ? "" : "s");
      if (broken.length) {
        const f = document.createElement("span"); f.className = "island-fail"; f.textContent = broken.length + " failed";
        sub.append(" · ", f);
      }
      const runUrl = st.run_id ? el.dataset.runsUrl + "/" + st.run_id : el.dataset.runsUrl;
      const details = document.createElement("a"); details.href = runUrl; details.textContent = "Details";
      sub.append(" · ", details);
      // Pages that list ads are out of date now: offer a refresh there
      const path = location.pathname.replace(/\/$/, "");
      if (!st.error && st.new > 0 && (path === "" || path === new URL(el.dataset.jobsUrl, location.href).pathname.replace(/\/$/, ""))) {
        const r = document.createElement("a"); r.href = location.href; r.textContent = "Refresh"; sub.append(" · ", r);
      }
    }
  }

  // Career-page check: same island, its own wording. A first check only saves a starting point; the text says so plainly.
  function renderCareers(st, running, finished) {
    (st.sources || []).forEach((src) => {     // "+N" on the employer cards as results come in
      const badge = src.plus > 0 && document.querySelector('[data-employer="' + src.id + '"] .emp-plus');
      if (badge) { badge.textContent = "+" + src.plus; badge.hidden = false; }
    });
    const n = (k) => (st[k] || []).length;
    bar.style.width = running ? (st.total ? Math.round(100 * st.done / st.total) : 0) + "%" : "100%";
    if (running) {
      title.textContent = "Checking career pages";
      sub.textContent = (st.current ? st.current + " · " : "") + st.done + " of " + st.total + " pages";
      return;
    }
    el.classList.toggle("has-errors", !!st.error || n("broken") > 0);
    const parts = [];
    if (st.error) { title.textContent = "Check stopped"; parts.push(st.error); }
    else if (n("baseline") > 0 && !n("changed") && !n("unchanged")) {   // nothing to compare against yet
      title.textContent = "First check done";
      parts.push("Starting point saved for " + plural(n("baseline"), "page") + ". Changes show from the next check.");
    } else {
      title.textContent = "Check finished";
      parts.push(n("changed") ? n("changed") + " changed" : "Nothing changed");
      if (n("unchanged")) parts.push(n("unchanged") + " no change");
      if (n("baseline")) parts.push(n("baseline") + " first check");
    }
    sub.textContent = parts.join(" · "); sub.title = sub.textContent;
    if (n("broken")) { const f = document.createElement("span"); f.className = "island-fail"; f.textContent = n("broken") + " did not open"; sub.append(" · ", f); }
    if (st.page_url) { const a = document.createElement("a"); a.href = st.page_url; a.textContent = "Show"; sub.append(" · ", a); }
  }

  async function poll() {
    clearTimeout(timer);
    try {
      const st = await (await fetch(el.dataset.statusUrl, { cache: "no-store" })).json();
      render(st);
      if (st.state === "running") timer = setTimeout(poll, 1200);
    } catch (err) { timer = setTimeout(poll, 4000); }
  }

  document.addEventListener("submit", async (e) => {
    const form = e.target.closest(taskForms);
    if (!form) return;
    e.preventDefault();
    document.dispatchEvent(new CustomEvent("scan:state", { detail: { running: true } }));
    form.querySelectorAll("[type=submit]").forEach((b) => { b.disabled = true; });
    try {
      const st = await (await fetch(form.action, { method: "POST", headers: { "X-Requested-With": "fetch" }, body: new FormData(form) })).json();
      render(st);
    } catch (err) { /* the next poll shows the real state */ }
    poll();
  });

  close.addEventListener("click", async () => {
    el.hidden = true; pinned = hovered = focused = false; syncOpen();
    try { render(await (await fetch(el.dataset.dismissUrl, { method: "POST" })).json()); } catch (err) { /* ignore */ }
  });

  render(JSON.parse(el.dataset.state));
  if (JSON.parse(el.dataset.state).state === "running") poll();
})();

// "Show ad in English": translate the full ad text on this PC (first time takes a few seconds), then toggle it.
document.addEventListener("click", async (e) => {
  const btn = e.target.closest(".js-translate");
  if (!btn) return;
  const box = (btn.closest(".card") || btn.parentElement).querySelector(".translated");
  if (box.dataset.loaded) {
    box.hidden = !box.hidden;
    btn.textContent = box.hidden ? "Show ad in English" : "Hide English text";
    return;
  }
  btn.disabled = true; btn.textContent = "Translating…";
  try {
    const r = await fetch(btn.dataset.url, { method: "POST" });
    const data = await r.json();
    box.textContent = data.text || data.error || "No text.";
    box.dataset.loaded = data.text ? "1" : "";
    box.hidden = false;
    btn.textContent = data.text ? "Hide English text" : "Show ad in English";
  } catch (err) {
    box.textContent = "Translation failed: " + err; box.hidden = false; btn.textContent = "Show ad in English";
  }
  btn.disabled = false;
});

// A link to a collapsed <details> (e.g. "#add-employer") opens it.
function openHashTarget() {
  const el = location.hash && document.getElementById(location.hash.slice(1));
  if (el && el.tagName === "DETAILS") el.open = true;
  // A link to one place inside a job's place list opens that list.
  const inner = el && el.closest && el.closest("details");
  if (inner) { inner.open = true; el.scrollIntoView({ block: "center" }); }
}
addEventListener("hashchange", openHashTarget);
openHashTarget();

// Info popover (.info): tap (i) to open, tap outside / Esc / another (i) to close. No hover-only tooltips.
(function () {
  const open = () => document.querySelectorAll(".info-pop:not([hidden])");
  function close(except) {
    open().forEach((p) => {
      if (p === except) return;
      p.hidden = true; p.previousElementSibling.setAttribute("aria-expanded", "false");
    });
  }
  function place(btn, pop) {
    pop.style.setProperty("--shift", "0px");
    const gap = 8, r = pop.getBoundingClientRect(), vw = document.documentElement.clientWidth;
    let shift = 0;
    if (r.right > vw - gap) shift = vw - gap - r.right;
    if (r.left + shift < gap) shift = gap - r.left;
    pop.style.setProperty("--shift", shift + "px");
    const b = btn.getBoundingClientRect();
    pop.style.setProperty("--arrow", (b.left + b.width / 2 - pop.getBoundingClientRect().left) + "px");
  }
  document.addEventListener("click", (e) => {
    const btn = e.target.closest(".info-btn");
    if (!btn) { if (!e.target.closest(".info-pop")) close(); return; }
    e.preventDefault();
    const pop = btn.nextElementSibling, show = pop.hidden;
    close(pop);
    pop.hidden = !show; btn.setAttribute("aria-expanded", String(show));
    if (show) place(btn, pop);
  });
  addEventListener("keydown", (e) => { if (e.key === "Escape") { close(); document.querySelectorAll("details.menu-more[open]").forEach((d) => d.open = false); } });
  addEventListener("resize", () => close());
})();

// ⋯ menus close when you tap elsewhere.
document.addEventListener("click", (e) => {
  document.querySelectorAll("details.menu-more[open]").forEach((d) => { if (!d.contains(e.target)) d.open = false; });
});

document.addEventListener("toggle", (e) => {
  const d = e.target, list = d.matches && d.matches("details.menu-more") && d.querySelector(".menu-more-list");
  if (!list || !d.open) return;
  list.style.setProperty("--shift", "0px");
  const r = list.getBoundingClientRect(), vw = document.documentElement.clientWidth;
  list.style.setProperty("--shift", Math.max(8 - r.left, 0) + Math.min(vw - 8 - r.right, 0) + "px");
}, true);

// Tab rows that scroll sideways: bring the active tab into view and show a fade where more tabs hide.
(function () {
  document.querySelectorAll(".tabs").forEach((row) => {
    const active = row.querySelector(".active");
    if (active) row.scrollLeft = Math.max(0, active.offsetLeft - (row.clientWidth - active.offsetWidth) / 2);
    const wrap = row.parentElement && row.parentElement.classList.contains("tabs-wrap") ? row.parentElement : null;
    if (!wrap) return;
    const upd = () => {
      wrap.classList.toggle("fade-l", row.scrollLeft > 4);
      wrap.classList.toggle("fade-r", row.scrollLeft + row.clientWidth < row.scrollWidth - 4);
    };
    row.addEventListener("scroll", upd, { passive: true }); addEventListener("resize", upd); upd();
  });
})();

// Flash messages: success/info fade out after 3.5 s (paused while hovered or focused); errors stay until dismissed.
(function () {
  document.querySelectorAll(".flash-close").forEach((b) => b.addEventListener("click", () => b.closest(".flash").remove()));
  document.querySelectorAll(".flash[data-autoclose]").forEach((el) => {
    let timer = null;
    const leave = () => {
      el.style.height = el.offsetHeight + "px";      // fixed start height so it can collapse smoothly
      void el.offsetHeight;
      el.classList.add("is-leaving");
      setTimeout(() => { el.classList.add("is-gone"); el.remove(); }, 450);
    };
    const start = () => { clearTimeout(timer); timer = setTimeout(leave, 3500); };
    const stop = () => clearTimeout(timer);
    el.addEventListener("mouseenter", stop); el.addEventListener("mouseleave", start);
    el.addEventListener("focusin", stop); el.addEventListener("focusout", start);
    start();
  });
})();

// Scan menu (split button): the arrow opens a list of sites grouped by type; the ticked sites are what a scan reads.
(function () {
  const forms = document.querySelectorAll("form.split");
  if (!forms.length) return;
  let running = false;

  forms.forEach((form) => {
    const toggle = form.querySelector(".split-toggle"), menu = form.querySelector(".scan-menu");
    const sites = () => [...form.querySelectorAll("input[name=sources]")];
    const count = form.querySelector(".scan-count");

    function sync() {
      const all = sites(), on = all.filter((i) => i.checked).length;
      form.querySelectorAll(".scan-group").forEach((g) => {
        const boxes = [...g.querySelectorAll("input[name=sources]")], n = boxes.filter((i) => i.checked).length;
        const gb = g.querySelector(".js-group");
        gb.checked = n === boxes.length; gb.indeterminate = n > 0 && n < boxes.length;
      });
      count.textContent = on + " of " + all.length + " selected";
      form.querySelectorAll("[type=submit]").forEach((b) => { b.disabled = running || on === 0; });
      toggle.disabled = running;
    }
    function setOpen(open) {
      if (open) {
        const r = toggle.getBoundingClientRect();
        menu.style.setProperty("--menu-top", Math.round(r.bottom + 8) + "px");   // phones: the menu is fixed and full width
      }
      form.classList.toggle("open", open);
      toggle.setAttribute("aria-expanded", open);
    }
    toggle.addEventListener("click", () => setOpen(!form.classList.contains("open")));
    form.addEventListener("change", (e) => {
      if (e.target.matches(".js-group")) {
        e.target.closest(".scan-group").querySelectorAll("input[name=sources]").forEach((i) => { i.checked = e.target.checked; });
      }
      sync();
    });
    form.addEventListener("submit", () => setOpen(false));
    document.addEventListener("click", (e) => { if (form.classList.contains("open") && !form.contains(e.target)) setOpen(false); });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && form.classList.contains("open")) { setOpen(false); toggle.focus(); } });
    document.addEventListener("scan:state", (e) => { running = e.detail.running; sync(); });
    sync();
  });
})();
