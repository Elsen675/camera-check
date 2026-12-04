/* Kamera Nəzarət Sistemi — dashboard (vanilla JS, no build step) */
"use strict";

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const mediaUrl = (rel) => "/media/" + rel.split("/").map(encodeURIComponent).join("/");

async function api(path, opts = {}) {
  const init = { ...opts, headers: { ...(opts.headers || {}) } };
  if (opts.json !== undefined) {
    init.body = JSON.stringify(opts.json);
    init.headers["Content-Type"] = "application/json";
    delete init.json;
  }
  const res = await fetch(path, init);
  let data = null;
  try { data = await res.json(); } catch (_) { /* not JSON */ }
  if (!res.ok) {
    const d = data && data.detail;
    const errors = (d && d.errors) || (typeof d === "string" ? [d] : [`HTTP ${res.status}`]);
    const err = new Error(errors.join("\n"));
    err.errors = errors;
    throw err;
  }
  return data;
}

function showMsg(el, text, ok = true) {
  el.textContent = text;
  el.className = "msg " + (ok ? "ok" : "err");
}

let CONFIG = null;
const STATE_TEXT = {
  starting: "Başlayır…", loading_model: "Model yüklənir…", running: "", error: "Xəta", stopped: "Dayandırılıb",
};

/* ---------------------------------------------------------------- tabs */
let currentTab = "live";
function setTab(name) {
  currentTab = name;
  $$("#tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
  $$(".tab").forEach((t) => t.classList.toggle("active", t.id === "tab-" + name));
  updateStream();
  if (name === "events") loadEvents(true);
  if (name === "gallery") loadGallery();
  if (name === "zones") initZones();
  if (name === "settings") loadSettings();
  history.replaceState(null, "", "#" + name);
}
$$("#tabs button").forEach((b) => b.addEventListener("click", () => setTab(b.dataset.tab)));

/* ---------------------------------------------------------------- live stream */
const liveImg = $("#live-img");
const BLANK = "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7";
let streaming = false;
function updateStream() {
  // only stream while the live tab is visible (saves phone data/battery)
  const want = currentTab === "live" && !document.hidden;
  if (want && !streaming) { streaming = true; liveImg.src = "/video_feed?t=" + Date.now(); }
  if (!want && streaming) { streaming = false; liveImg.src = BLANK; }
}
liveImg.addEventListener("error", () => {
  if (!streaming) return;
  streaming = false;
  setTimeout(updateStream, 2000);
});
document.addEventListener("visibilitychange", updateStream);

/* ---------------------------------------------------------------- status */
async function refreshStatus() {
  try {
    const s = await api("/api/status");
    const conn = $("#st-conn");
    conn.className = "pill " + (s.connected ? "ok" : "bad");
    conn.lastElementChild.textContent = s.connected ? "Qoşulub" : (s.video_ended ? "Video bitdi" : "Bağlantı yoxdur");
    $("#st-fps").textContent = `FPS ${s.fps.toFixed(1)}`;
    $("#st-model").textContent = `${s.model}${s.device ? " · " + s.device : ""}`;
    $("#st-source").textContent = s.source;
    $("#st-source").title = s.source;
    const msg = [STATE_TEXT[s.state] ?? s.state, s.error].filter(Boolean).join(" — ");
    const stateEl = $("#state-msg");
    stateEl.textContent = msg;
    stateEl.classList.toggle("show", !!msg);
    $("#today-events").textContent = s.events_today;
    $("#today-alerts").textContent = s.alerts_today;
    const entries = Object.entries(s.counts);
    $("#counters").innerHTML = entries.length
      ? entries.map(([k, n]) => `<div class="counter"><b>${n}</b><span>${esc(s.counts_labels[k] || k)}</span></div>`).join("")
      : '<span class="muted">Heç nə yoxdur</span>';
  } catch (e) {
    const conn = $("#st-conn");
    conn.className = "pill bad";
    conn.lastElementChild.textContent = "Server cavab vermir";
  }
}

/* ---------------------------------------------------------------- events */
const EVENTS_PAGE = 30;
let eventsOffset = 0;

function eventHtml(ev) {
  const thumb = ev.thumbnail
    ? `<img class="thumb" loading="lazy" src="${mediaUrl(ev.thumbnail)}" data-full="${ev.snapshot ? mediaUrl(ev.snapshot) : mediaUrl(ev.thumbnail)}" alt="">`
    : '<div class="noimg"></div>';
  const kind = ev.kind === "rule" ? `<span class="badge rule">⚠ ${esc(ev.rule)}</span>` : "";
  const conf = ev.confidence != null ? ` ${Math.round(ev.confidence * 100)}%` : "";
  const links = [];
  if (ev.snapshot) links.push(`<a href="#" data-open="${mediaUrl(ev.snapshot)}" data-type="img">📷 şəkil</a>`);
  if (ev.clip) links.push(`<a href="#" data-open="${mediaUrl(ev.clip)}" data-type="video">🎬 video</a>`);
  return `<div class="event ${ev.kind}">
    ${thumb}
    <div class="info">
      <div class="title">${esc(ev.label || ev.class_name)}${conf}${ev.track_id != null ? ` <span class="muted">#${ev.track_id}</span>` : ""} ${kind}</div>
      <div class="meta">${esc(ev.time)}${ev.zone ? " · zona: " + esc(ev.zone) : ""}</div>
      ${links.length ? `<div class="links">${links.join("")}</div>` : ""}
    </div>
  </div>`;
}

async function loadRecent() {
  try {
    const data = await api("/api/events?limit=8");
    $("#recent").innerHTML = data.items.length ? data.items.map(eventHtml).join("") : '<span class="muted">Hələ hadisə yoxdur</span>';
  } catch (_) { /* ignore */ }
}

async function loadEvents(reset) {
  if (reset) eventsOffset = 0;
  const p = new URLSearchParams({ limit: EVENTS_PAGE, offset: eventsOffset });
  if ($("#f-class").value) p.set("class_name", $("#f-class").value);
  if ($("#f-date").value) p.set("date", $("#f-date").value);
  if ($("#f-kind").value) p.set("kind", $("#f-kind").value);
  const data = await api("/api/events?" + p);
  const html = data.items.map(eventHtml).join("");
  if (reset) $("#events").innerHTML = html || '<span class="muted">Hadisə tapılmadı</span>';
  else $("#events").insertAdjacentHTML("beforeend", html);
  eventsOffset += data.items.length;
  $("#events-total").textContent = `Cəmi: ${data.total}`;
  $("#events-more").hidden = eventsOffset >= data.total;
}
["#f-class", "#f-date", "#f-kind"].forEach((s) => $(s).addEventListener("change", () => loadEvents(true)));
$("#f-clear").addEventListener("click", () => { $("#f-class").value = ""; $("#f-date").value = ""; $("#f-kind").value = ""; loadEvents(true); });
$("#events-more").addEventListener("click", () => loadEvents(false));

/* ---------------------------------------------------------------- modal */
function openModal(url, type) {
  $("#modal-content").innerHTML = type === "video"
    ? `<video src="${url}" controls autoplay playsinline></video><div class="row"><a href="${url}" download>⬇ Yüklə</a></div>`
    : `<img src="${url}" alt=""><div class="row"><a href="${url}" download>⬇ Yüklə</a></div>`;
  $("#modal").hidden = false;
}
function closeModal() { $("#modal").hidden = true; $("#modal-content").innerHTML = ""; }
$("#modal-close").addEventListener("click", closeModal);
$("#modal").addEventListener("click", (e) => { if (e.target.id === "modal") closeModal(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeModal(); });
document.addEventListener("click", (e) => {
  const a = e.target.closest("[data-open]");
  if (a) { e.preventDefault(); openModal(a.dataset.open, a.dataset.type); return; }
  const t = e.target.closest("img.thumb");
  if (t) openModal(t.dataset.full, "img");
});

/* ---------------------------------------------------------------- gallery */
let galKind = "snapshots";
$$("#gal-seg button").forEach((b) => b.addEventListener("click", () => {
  galKind = b.dataset.kind;
  $$("#gal-seg button").forEach((x) => x.classList.toggle("active", x === b));
  loadGallery();
}));

async function loadGallery() {
  const data = await api(`/api/media/${galKind}?limit=200`);
  if (!data.items.length) {
    $("#gallery").innerHTML = `<span class="muted">${galKind === "clips" ? "Video yoxdur" : "Şəkil yoxdur"}</span>`;
    return;
  }
  $("#gallery").innerHTML = data.items.map((m) => {
    const url = mediaUrl(m.path);
    const media = galKind === "clips"
      ? `<video src="${url}#t=0.5" preload="metadata" muted playsinline data-open="${url}" data-type="video"></video>`
      : `<img src="${url}" loading="lazy" data-open="${url}" data-type="img" alt="">`;
    return `<div class="gitem">${media}<div class="cap"><span>${esc(m.time)}</span>
      <button class="ghost danger" data-del="${esc(m.name)}" title="Sil">🗑</button></div></div>`;
  }).join("");
}
$("#gallery").addEventListener("click", async (e) => {
  const b = e.target.closest("[data-del]");
  if (!b) return;
  if (!confirm("Bu fayl silinsin?")) return;
  await api(`/api/media/${galKind}/${encodeURIComponent(b.dataset.del)}`, { method: "DELETE" });
  loadGallery();
});

/* ---------------------------------------------------------------- zones */
const zImg = $("#zone-img");
const zCanvas = $("#zone-canvas");
let zPoints = [];
let zZones = [];
let zonesInit = false;

function freezeFrame() {
  zImg.src = "/api/frame.jpg?raw=1&t=" + Date.now();
}
zImg.addEventListener("load", drawZones);
zImg.addEventListener("error", () => showMsg($("#z-msg"), "Kadr hələ yoxdur — kameranın qoşulmasını gözləyin.", false));

async function loadZones() {
  const data = await api("/api/zones");
  zZones = data.items;
  $("#zone-list").innerHTML = zZones.length ? zZones.map((z) => `<div class="zone-row">
      <span><span class="swatch" style="background:${esc(z.color)}"></span>${esc(z.name)} <span class="muted small">(${z.points.length} nöqtə)</span></span>
      <span><button class="ghost" data-zedit="${esc(z.name)}" title="Redaktə">✎</button>
      <button class="ghost danger" data-zdel="${esc(z.name)}" title="Sil">🗑</button></span></div>`).join("")
    : '<span class="muted small">Zona yoxdur</span>';
  drawZones();
}

function initZones() {
  freezeFrame();
  loadZones();
  if (zonesInit) return;
  zonesInit = true;
  window.addEventListener("resize", drawZones);
}

function drawZones() {
  const r = zCanvas.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;
  zCanvas.width = Math.round(r.width * dpr);
  zCanvas.height = Math.round(r.height * dpr);
  const ctx = zCanvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, r.width, r.height);
  const poly = (pts, color, fill, closed = true) => {
    if (!pts.length) return;
    ctx.beginPath();
    pts.forEach(([x, y], i) => (i ? ctx.lineTo(x * r.width, y * r.height) : ctx.moveTo(x * r.width, y * r.height)));
    if (closed) ctx.closePath();
    if (fill) { ctx.globalAlpha = 0.25; ctx.fillStyle = color; ctx.fill(); ctx.globalAlpha = 1; }
    ctx.strokeStyle = color; ctx.lineWidth = 2; ctx.stroke();
  };
  for (const z of zZones) {
    poly(z.points, z.color, true);
    const top = z.points.reduce((a, b) => (b[1] < a[1] ? b : a));
    ctx.fillStyle = z.color; ctx.font = "14px system-ui, sans-serif";
    ctx.fillText(z.name, top[0] * r.width, Math.max(top[1] * r.height - 4, 12));
  }
  const color = $("#z-color").value;
  poly(zPoints, color, zPoints.length >= 3, zPoints.length >= 3);
  for (const [x, y] of zPoints) {
    ctx.beginPath(); ctx.arc(x * r.width, y * r.height, 5, 0, Math.PI * 2);
    ctx.fillStyle = "#fff"; ctx.fill(); ctx.strokeStyle = color; ctx.stroke();
  }
}

zCanvas.addEventListener("pointerdown", (e) => {
  const r = zCanvas.getBoundingClientRect();
  const x = Math.min(Math.max((e.clientX - r.left) / r.width, 0), 1);
  const y = Math.min(Math.max((e.clientY - r.top) / r.height, 0), 1);
  zPoints.push([+x.toFixed(4), +y.toFixed(4)]);
  drawZones();
});
$("#z-color").addEventListener("input", drawZones);
$("#z-freeze").addEventListener("click", freezeFrame);
$("#z-undo").addEventListener("click", () => { zPoints.pop(); drawZones(); });
$("#z-reset").addEventListener("click", () => { zPoints = []; drawZones(); });
$("#z-save").addEventListener("click", async () => {
  const name = $("#z-name").value.trim();
  if (!name) return showMsg($("#z-msg"), "Zonaya ad verin.", false);
  if (zPoints.length < 3) return showMsg($("#z-msg"), "Ən azı 3 nöqtə seçin.", false);
  try {
    await api("/api/zones", { method: "POST", json: { name, points: zPoints, color: $("#z-color").value } });
    zPoints = [];
    showMsg($("#z-msg"), `“${name}” yadda saxlanıldı.`);
    loadZones();
  } catch (e) { showMsg($("#z-msg"), e.message, false); }
});
$("#zone-list").addEventListener("click", async (e) => {
  const del = e.target.closest("[data-zdel]");
  const edit = e.target.closest("[data-zedit]");
  if (edit) {
    const z = zZones.find((x) => x.name === edit.dataset.zedit);
    if (z) { zPoints = z.points.map((p) => [...p]); $("#z-name").value = z.name; $("#z-color").value = z.color; drawZones(); }
  }
  if (del) {
    if (!confirm(`“${del.dataset.zdel}” zonası silinsin?`)) return;
    try {
      await api("/api/zones/" + encodeURIComponent(del.dataset.zdel), { method: "DELETE" });
      showMsg($("#z-msg"), "Silindi.");
      loadZones();
    } catch (err) { showMsg($("#z-msg"), err.message, false); }
  }
});

/* ---------------------------------------------------------------- settings */
function classLabel(c) { return (CONFIG.config.class_names_az[c] || c) + (CONFIG.config.class_names_az[c] ? ` (${c})` : ""); }

async function loadConfig() {
  CONFIG = await api("/api/config");
  const sel = $("#f-class");
  const cur = sel.value;
  sel.innerHTML = '<option value="">Hamısı</option>' + CONFIG.config.classes_of_interest
    .map((c) => `<option value="${esc(c)}">${esc(CONFIG.config.class_names_az[c] || c)}</option>`).join("");
  sel.value = cur;
  return CONFIG;
}

async function loadSettings() {
  await loadConfig();
  const c = CONFIG.config;
  $("#s-source").value = c.source;
  $("#s-model").value = c.model;
  $("#s-conf").value = c.confidence;
  $("#s-conf-val").textContent = Math.round(c.confidence * 100) + "%";
  $("#s-fps").value = c.fps_limit;
  $("#s-width").value = c.frame_width;
  const main = ["person", "car", "truck", "bus", "motorcycle", "bicycle", "dog", "cat", "bird"];
  const extra = Array.from(new Set([...c.classes_of_interest.filter((x) => !main.includes(x))]));
  const box = (cls) => `<label><input type="checkbox" value="${esc(cls)}" ${c.classes_of_interest.includes(cls) ? "checked" : ""}> ${esc(classLabel(cls))}</label>`;
  $("#s-classes").innerHTML = [...main, ...extra].map(box).join("");
  $("#s-classes-all").innerHTML = CONFIG.coco_classes.filter((x) => !main.includes(x) && !extra.includes(x)).map(box).join("");
  $("#rules-yaml").value = CONFIG.rules_yaml;
  $("#action-names").textContent = CONFIG.actions.join(", ");
  $("#tg-state").textContent = CONFIG.telegram_configured
    ? "Telegram quraşdırılıb (.env)."
    : "Telegram quraşdırılmayıb: .env faylında TELEGRAM_BOT_TOKEN və TELEGRAM_CHAT_ID yazın və proqramı yenidən başladın.";
}
$("#s-conf").addEventListener("input", (e) => { $("#s-conf-val").textContent = Math.round(e.target.value * 100) + "%"; });

$("#s-save").addEventListener("click", async () => {
  const classes = $$("#tab-settings .class-grid input:checked").map((i) => i.value);
  const body = {
    source: $("#s-source").value.trim(),
    model: $("#s-model").value.trim(),
    confidence: parseFloat($("#s-conf").value),
    fps_limit: parseFloat($("#s-fps").value),
    frame_width: parseInt($("#s-width").value, 10),
    classes_of_interest: classes,
  };
  try {
    await api("/api/settings", { method: "PUT", json: body });
    showMsg($("#s-msg"), "Yadda saxlanıldı. Dəyişikliklər tətbiq olunur…");
    loadSettings();
  } catch (e) { showMsg($("#s-msg"), e.message, false); }
});

$("#r-validate").addEventListener("click", async () => {
  const r = await api("/api/rules/validate", { method: "POST", json: { yaml: $("#rules-yaml").value } });
  if (r.ok) showMsg($("#r-msg"), `Düzgündür ✔ (${r.count} qayda)`);
  else showMsg($("#r-msg"), r.errors.join("\n"), false);
});
$("#r-save").addEventListener("click", async () => {
  try {
    const r = await api("/api/rules", { method: "PUT", json: { yaml: $("#rules-yaml").value } });
    $("#rules-yaml").value = r.rules_yaml;
    showMsg($("#r-msg"), "Qaydalar yadda saxlanıldı ✔");
  } catch (e) { showMsg($("#r-msg"), e.message, false); }
});

$$("[data-test]").forEach((b) => b.addEventListener("click", async () => {
  const name = b.dataset.test;
  showMsg($("#t-msg"), "Göndərilir…");
  try {
    const r = await api("/api/test/" + name, { method: "POST" });
    showMsg($("#t-msg"), r.ok ? `${name}: uğurlu ✔` : `${name}: alınmadı (${JSON.stringify(r.result)}) — loqlara baxın (data/app.log)`, r.ok);
  } catch (e) { showMsg($("#t-msg"), e.message, false); }
}));

/* ---------------------------------------------------------------- boot */
(async function boot() {
  try { await loadConfig(); } catch (_) { /* status bar shows the problem */ }
  const start = (location.hash || "#live").slice(1);
  setTab(["live", "events", "gallery", "zones", "settings"].includes(start) ? start : "live");
  refreshStatus();
  loadRecent();
  setInterval(refreshStatus, 1500);
  setInterval(() => { if (currentTab === "live" && !document.hidden) loadRecent(); }, 4000);
})();
