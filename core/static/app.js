// Small helpers: disable a button while its form submits (scans can take a minute).
document.addEventListener("submit", (e) => {
  const btn = e.target.querySelector("button[data-busy]");
  if (btn) { btn.disabled = true; btn.textContent = btn.dataset.busy; }
});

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
}
addEventListener("hashchange", openHashTarget);
openHashTarget();
