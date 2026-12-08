// Application controller: loads a map, keeps the correction session with undo/redo,
// renders the phase overlay, and drives the panels, the phase picker and export.
import { MEASURED, MISSING, applySession, phaseHash, polygonArea } from "./raster.js";
import { TOOLS, Viewer } from "./viewer.js";

const $ = (id) => document.getElementById(id);
const DEFAULT_COLORS = ["#000000", "#e4572e", "#2e86de", "#3bb273", "#f3c623", "#a259d9", "#ff8fb1", "#17becf", "#bcbd22", "#8c564b"];
const UNASSIGNED_COLOR = "#ffffff";
const MEASURED_COLOR = "#b0b8c4";
const HISTORY_LIMIT = 500;
const ICONS = {
  select: '<path d="M5 3l13 8-6 1.5L9 19z"/>',
  polygon: '<path d="M4 18L6 6l9-2 5 9-7 6z"/><circle cx="4" cy="18" r="1.4"/><circle cx="6" cy="6" r="1.4"/><circle cx="15" cy="4" r="1.4"/><circle cx="20" cy="13" r="1.4"/>',
  lasso: '<path d="M7 17c-4-2-4-9 3-11s11 1 10 6-8 6-11 4"/><path d="M7 17l-1 4"/>',
  rect: '<rect x="4" y="6" width="16" height="12"/>',
  pan: '<path d="M12 3v18M3 12h18M12 3l-3 3M12 3l3 3M12 21l-3-3M12 21l3-3M3 12l3-3M3 12l3 3M21 12l-3-3M21 12l-3 3"/>',
  fit: '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>',
};

const state = {
  map: null, // server metadata
  measured: null, // Uint8Array
  session: null,
  selectedId: null,
  colors: {},
  overlayMode: "corrected",
  corrected: null,
  regionPixels: [],
  nextId: 1,
  undo: [],
  redo: [],
  savedSnapshot: null,
};

// ----------------------------------------------------------------------- utilities
function toast(msg, error = false, ms = 3500) {
  const t = $("toast");
  t.textContent = msg;
  t.className = `toast show${error ? " error" : ""}`;
  clearTimeout(toast._t);
  toast._t = setTimeout(() => (t.className = "toast"), ms);
}

async function api(path, opts = {}) {
  const res = await fetch(path, opts);
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`;
    try {
      const j = await res.json();
      if (j.detail) msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail);
    } catch { /* not JSON */ }
    throw new Error(msg);
  }
  return res;
}

function download(blob, name) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  document.body.append(a);
  a.click();
  setTimeout(() => {
    URL.revokeObjectURL(a.href);
    a.remove();
  }, 1000);
}

function fmt(n) {
  return n.toLocaleString("en-US");
}

function phaseById(id) {
  return state.map.phases.find((p) => p.id === id);
}

function phaseLabel(phase) {
  if (phase === null || phase === undefined) return "Unassigned";
  if (phase === MEASURED) return "Measured (restore)";
  if (phase === 0) return "Not indexed (0)";
  const p = phaseById(phase);
  return p ? p.name : `Phase ${phase}`;
}

function colorOf(phase) {
  if (phase === null || phase === undefined) return UNASSIGNED_COLOR;
  if (phase === MEASURED) return MEASURED_COLOR;
  return state.colors[phase] || "#ffffff";
}

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}

// ----------------------------------------------------------------------- viewer
const viewer = new Viewer($("stage"), {
  colorOf,
  onSelect: (id) => select(id),
  onClickRegion: (id, at) => openPicker(id, at),
  onRegionDrawn: (points, at) => addRegion(points, at),
  onLiveChange: () => scheduleRecompute(),
  onCommit: (label) => commit(label),
  onHover: (p) => hover(p),
  onView: (s) => ($("zoom").textContent = `${Math.round(s * 100)}%`),
  onMessage: (m) => toast(m),
});

function buildToolbar() {
  const bar = $("toolbar");
  for (const [name, t] of Object.entries(TOOLS)) {
    const b = document.createElement("button");
    b.dataset.tool = name;
    b.title = `${t.label} (${t.key})`;
    b.innerHTML = `<svg viewBox="0 0 24 24">${ICONS[name]}</svg><span class="k">${t.key === "Space" ? "␣" : t.key}</span>`;
    b.addEventListener("click", () => setTool(name));
    bar.append(b);
  }
  bar.append(document.createElement("hr"));
  const fit = document.createElement("button");
  fit.title = "Fit map to window (F)";
  fit.innerHTML = `<svg viewBox="0 0 24 24">${ICONS.fit}</svg><span class="k">F</span>`;
  fit.addEventListener("click", () => viewer.fit());
  bar.append(fit);
}

function setTool(name) {
  viewer.setTool(name);
  for (const b of $("toolbar").querySelectorAll("button[data-tool]")) b.classList.toggle("active", b.dataset.tool === name);
  $("hint").textContent = TOOLS[name].hint;
  closePicker();
}

// ----------------------------------------------------------------------- loading
async function openFile(file) {
  if (!file) return;
  if (state.session && state.undo.length && snapshot() !== state.savedSnapshot &&
      !confirm("Open another map? The current regions are autosaved in this browser and offered back when you reopen that file.")) return;
  flushAutosave();
  toast(`Reading ${file.name}…`, false, 60000);
  const fd = new FormData();
  fd.append("file", file);
  try {
    const meta = await (await api("/api/maps", { method: "POST", body: fd })).json();
    await loadMap(meta);
  } catch (e) {
    toast(`Could not open ${file.name}: ${e.message}`, true, 8000);
  }
}

async function loadMap(meta) {
  const [phBuf, layers] = await Promise.all([
    api(`/api/maps/${meta.id}/phases.bin`).then((r) => r.arrayBuffer()),
    Promise.resolve(meta.layers),
  ]);
  state.map = meta;
  state.measured = new Uint8Array(phBuf);
  if (state.measured.length !== meta.width * meta.height) throw new Error("Phase data has the wrong size.");
  state.colors = {};
  for (const id of [0, ...meta.phases.map((p) => p.id)]) state.colors[id] = DEFAULT_COLORS[id % DEFAULT_COLORS.length];
  state.session = newSession();
  state.selectedId = null;
  state.undo = [];
  state.redo = [];
  state.nextId = 1;

  // Background layer list.
  const sel = $("sel-layer");
  sel.innerHTML = "";
  for (const [k, label] of Object.entries(layers)) sel.add(new Option(label, k));
  sel.add(new Option("None (black)", "none"));
  sel.value = "bc" in layers ? "bc" : "iq" in layers ? "iq" : sel.options[0].value;

  // Rules.
  const un = $("sel-unannotated");
  un.innerHTML = "";
  un.add(new Option("Keep measured phase", ""));
  for (const p of meta.phases) un.add(new Option(`Set to ${p.id} · ${p.name}`, String(p.id)));

  viewer.overlay = document.createElement("canvas");
  viewer.overlay.width = meta.width;
  viewer.overlay.height = meta.height;
  viewer.regions = state.session.regions;
  viewer.selectedId = null;
  viewer.setMap(meta.width, meta.height);
  await setBackground(sel.value);

  $("dropzone").hidden = true;
  $("file-name").textContent = `${meta.name} — ${meta.width} × ${meta.height} points, step ${meta.xstep} × ${meta.ystep} µm, ${meta.phases.length} phases`;
  $("file-name").title = meta.source_path || meta.name;
  for (const id of ["btn-load-session", "btn-save-session", "btn-export"]) $(id).disabled = false;
  for (const w of meta.warnings || []) toast(w, false, 6000);

  restoreAutosave();
  syncControls();
  recompute();
  updateUndoButtons();
  setTool(viewer.tool);
}

function newSession() {
  return {
    format: "ebsd-phasefix-session",
    version: 1,
    ctf: { name: state.map.name, sha256: state.map.sha256, width: state.map.width, height: state.map.height },
    options: { unannotated: null, include_unindexed: false },
    regions: [],
  };
}

const references = new Map(); // option value -> HTMLImageElement (display only, never saved)

async function loadReference(file) {
  if (!file || !state.map) return;
  const img = new Image();
  const url = URL.createObjectURL(file);
  img.src = url;
  try {
    await img.decode();
  } catch {
    URL.revokeObjectURL(url);
    return toast(`${file.name} is not an image the browser can show (use PNG, JPEG, BMP or WebP).`, true, 6000);
  }
  const key = `ref:${references.size + 1}`;
  references.set(key, img);
  const sel = $("sel-layer");
  sel.add(new Option(`Reference: ${file.name}`, key));
  sel.value = key;
  await setBackground(key);
  const { width, height } = state.map;
  const msg = img.naturalWidth === width && img.naturalHeight === height
    ? `${file.name} matches the map grid (${width} × ${height}).`
    : `${file.name} is ${img.naturalWidth} × ${img.naturalHeight}; it is stretched over the ${width} × ${height} map. It must cover exactly the mapped area to line up.`;
  const aspect = Math.abs(img.naturalWidth / img.naturalHeight - width / height) > 0.02 * (width / height);
  toast(aspect ? `${msg}\nWarning: its aspect ratio differs from the map's.` : msg, aspect, 7000);
}

async function setBackground(layer) {
  if (references.has(layer)) {
    viewer.background = references.get(layer);
    viewer.requestDraw();
    return;
  }
  if (layer === "none") {
    viewer.background = null;
    viewer.requestDraw();
    return;
  }
  const img = new Image();
  img.src = `/api/maps/${state.map.id}/layers/${layer}.png`;
  try {
    await img.decode();
    viewer.background = img;
  } catch {
    toast(`The ${layer} image could not be loaded.`, true);
  }
  viewer.requestDraw();
}

// ----------------------------------------------------------------------- session & history
function snapshot() {
  return JSON.stringify({ session: state.session, selectedId: state.selectedId });
}

function commit(label) {
  const snap = snapshot();
  const prev = state.undo.length ? state.undo[state.undo.length - 1].after : state.baseline;
  if (snap === prev) return;
  state.undo.push({ label, before: prev, after: snap });
  if (state.undo.length > HISTORY_LIMIT) state.undo.shift();
  state.redo = [];
  afterChange();
}

function restore(snap) {
  const s = JSON.parse(snap);
  state.session = s.session;
  state.selectedId = s.selectedId;
  viewer.regions = state.session.regions;
  viewer.selectedId = state.selectedId;
  viewer.cancelDrawing();
  syncControls();
  recompute();
}

function undo() {
  const step = state.undo.pop();
  if (!step) return toast("Nothing to undo.");
  state.redo.push(step);
  restore(step.before);
  afterChange(false);
  toast(`Undid: ${step.label}`, false, 1600);
}

function redo() {
  const step = state.redo.pop();
  if (!step) return toast("Nothing to redo.");
  state.undo.push(step);
  restore(step.after);
  afterChange(false);
  toast(`Redid: ${step.label}`, false, 1600);
}

function afterChange(recomputeNow = true) {
  if (recomputeNow) recompute();
  updateUndoButtons();
  scheduleAutosave();
}

function updateUndoButtons() {
  const u = state.undo[state.undo.length - 1], r = state.redo[state.redo.length - 1];
  $("btn-undo").disabled = !u;
  $("btn-redo").disabled = !r;
  $("btn-undo").title = u ? `Undo ${u.label} (Ctrl+Z)` : "Undo (Ctrl+Z)";
  $("btn-redo").title = r ? `Redo ${r.label} (Ctrl+Y)` : "Redo (Ctrl+Y)";
}

function autosaveKey() {
  return `ebsd-phasefix:${state.map.sha256}`;
}

// Autosave is debounced; flushAutosave() writes a pending save at once (before leaving the
// page or opening another map), so the last edit of a sitting is never lost.
let autosavePending = false;

function writeAutosave() {
  clearTimeout(scheduleAutosave._t);
  autosavePending = false;
  if (!state.map || !state.session) return;
  try {
    localStorage.setItem(autosaveKey(), JSON.stringify({ session: state.session, colors: state.colors, savedAt: new Date().toISOString() }));
  } catch { /* storage full or disabled: the session can still be saved to a file */ }
}

function scheduleAutosave() {
  clearTimeout(scheduleAutosave._t);
  autosavePending = true;
  scheduleAutosave._t = setTimeout(writeAutosave, 400);
}

function flushAutosave() {
  if (autosavePending) writeAutosave();
}

function restoreAutosave() {
  state.baseline = snapshot();
  let saved = null;
  try {
    saved = JSON.parse(localStorage.getItem(autosaveKey()) || "null");
  } catch { /* ignore */ }
  if (!saved || !saved.session || !saved.session.regions) return;
  const n = saved.session.regions.length;
  const optsChanged = saved.session.options && saved.session.options.unannotated !== null && saved.session.options.unannotated !== undefined;
  if (!n && !optsChanged) return;
  const when = saved.savedAt ? new Date(saved.savedAt).toLocaleString() : "earlier";
  if (!confirm(`This file was corrected before in this browser (${n} region${n === 1 ? "" : "s"}, ${when}).\n\nRestore that work?`)) return;
  if (saved.colors) Object.assign(state.colors, saved.colors);
  applyLoadedSession(saved.session, "restore autosave");
}

function applyLoadedSession(s, label) {
  const ids = new Set([0, ...state.map.phases.map((p) => p.id)]);
  for (const r of s.regions) {
    if (r.phase !== null && r.phase !== MEASURED && !ids.has(r.phase)) throw new Error(`Region "${r.name}" uses phase ${r.phase}, which this map does not define.`);
    if (!Array.isArray(r.points) || r.points.length < 3) throw new Error(`Region "${r.name}" has fewer than three corners.`);
  }
  const session = newSession();
  session.options = { unannotated: s.options?.unannotated ?? null, include_unindexed: !!s.options?.include_unindexed };
  // Keep the saved ids and names (so autosave and session files round-trip exactly);
  // new ids continue after the highest one in use.
  const seen = new Set();
  let maxId = 0;
  session.regions = s.regions.map((r, k) => {
    let id = typeof r.id === "string" && /^r\d+$/.test(r.id) && !seen.has(r.id) ? r.id : null;
    if (!id) id = `r${1000 + k}`;
    seen.add(id);
    maxId = Math.max(maxId, +id.slice(1));
    return { id, name: String(r.name || `R${k + 1}`).slice(0, 60), phase: r.phase ?? null, points: r.points.map(([x, y]) => [+x, +y]) };
  });
  state.session = session;
  state.nextId = maxId + 1;
  state.selectedId = null;
  viewer.regions = session.regions;
  viewer.selectedId = null;
  syncControls();
  commit(label);
}

// ----------------------------------------------------------------------- regions
function addRegion(points, at) {
  const id = `r${state.nextId}`;
  const region = { id, name: `R${state.nextId}`, phase: null, points };
  state.nextId++;
  state.session.regions.push(region);
  state.selectedId = id;
  viewer.selectedId = id;
  commit("draw region");
  openPicker(id, at, true);
}

function regionById(id) {
  return state.session.regions.find((r) => r.id === id);
}

function select(id) {
  state.selectedId = id;
  viewer.selectedId = id;
  if (!id) closePicker();
  renderRegionList();
  viewer.requestDraw();
}

function assign(id, phase) {
  const r = regionById(id);
  if (!r) return;
  if (phase !== null && phase !== MEASURED && phase !== 0 && !phaseById(phase)) {
    toast(`This map has no phase ${phase}.`, true);
    return;
  }
  r.phase = phase;
  commit(`assign ${r.name} → ${phaseLabel(phase)}`);
}

function deleteRegion(id) {
  const k = state.session.regions.findIndex((r) => r.id === id);
  if (k < 0) return;
  const [r] = state.session.regions.splice(k, 1);
  if (state.selectedId === id) select(null);
  commit(`delete ${r.name}`);
}

function moveRegion(id, delta) {
  const list = state.session.regions;
  const k = list.findIndex((r) => r.id === id);
  const j = k + delta;
  if (k < 0 || j < 0 || j >= list.length) return;
  [list[k], list[j]] = [list[j], list[k]];
  commit(delta > 0 ? "raise region" : "lower region");
}

function nudge(id, dx, dy) {
  const r = regionById(id);
  if (!r) return;
  r.points = r.points.map(([x, y]) => [x + dx, y + dy]);
  clearTimeout(nudge._t);
  scheduleRecompute();
  // Group a burst of arrow presses into one undo step.
  nudge._t = setTimeout(() => commit("nudge region"), 350);
}

// ----------------------------------------------------------------------- phase picker
function openPicker(id, at, fresh = false) {
  const r = regionById(id);
  if (!r) return;
  const pk = $("picker");
  const opts = [
    ...state.map.phases.map((p) => ({ phase: p.id, key: p.id <= 9 ? String(p.id) : "", label: `${p.id} · ${p.name}` })),
    { phase: 0, key: "0", label: "Not indexed (0)" },
    { phase: MEASURED, key: "K", label: "Measured (restore)" },
    { phase: null, key: "U", label: "Unassigned (no effect)" },
  ];
  pk.innerHTML = `<h4>${fresh ? "New region" : escapeHtml(r.name)} — which phase is it?</h4>`;
  for (const o of opts) {
    const b = document.createElement("button");
    if (o.phase === r.phase) b.className = "current";
    const dashed = o.phase === null || o.phase === MEASURED ? " dashed" : "";
    b.innerHTML = `<span class="swatch${dashed}" style="background:${colorOf(o.phase)}"></span>${escapeHtml(o.label)}<span class="key">${o.key}</span>`;
    b.addEventListener("click", () => {
      closePicker();
      assign(id, o.phase);
    });
    pk.append(b);
  }
  pk.append(document.createElement("hr"));
  const del = document.createElement("button");
  del.className = "danger";
  del.innerHTML = 'Delete region<span class="key">Del</span>';
  del.addEventListener("click", () => {
    closePicker();
    deleteRegion(id);
  });
  pk.append(del);
  pk.hidden = false;
  pk.dataset.region = id;
  const stage = $("stage").getBoundingClientRect();
  const w = pk.offsetWidth, h = pk.offsetHeight;
  pk.style.left = `${Math.max(6, Math.min(stage.width - w - 6, at.sx + 14))}px`;
  pk.style.top = `${Math.max(6, Math.min(stage.height - h - 6, at.sy - 20))}px`;
}

function closePicker() {
  $("picker").hidden = true;
  delete $("picker").dataset.region;
}

// ----------------------------------------------------------------------- recompute & render
let recomputeFrame = 0;
// While a corner or region is being dragged only the map is refreshed (once per frame);
// the tables follow when the edit is committed.
function scheduleRecompute() {
  if (recomputeFrame) return;
  recomputeFrame = requestAnimationFrame(() => {
    recomputeFrame = 0;
    recompute(true);
  });
}

function recompute(live = false) {
  if (!state.map) return;
  const { width, height } = state.map;
  const res = applySession(state.measured, width, height, state.session);
  state.corrected = res.phases;
  state.regionPixels = res.regionPixels;
  renderOverlay();
  if (!live) {
    renderPhaseTable();
    renderRegionList();
  }
  viewer.requestDraw();
}

function renderOverlay() {
  const { width, height } = state.map;
  const src = state.overlayMode === "measured" ? state.measured : state.corrected;
  viewer.showOverlay = state.overlayMode !== "off";
  const ctx = viewer.overlay.getContext("2d");
  const img = ctx.createImageData(width, height);
  const out = new Uint32Array(img.data.buffer);
  const lut = new Uint32Array(256);
  for (const [id, hex] of Object.entries(state.colors)) {
    const v = parseInt(hex.slice(1), 16);
    lut[+id] = (255 << 24) | ((v & 255) << 16) | (((v >> 8) & 255) << 8) | ((v >> 16) & 255); // little-endian RGBA
  }
  lut[MISSING] = 0;
  for (let i = 0; i < src.length; i++) out[i] = lut[src[i]];
  ctx.putImageData(img, 0, 0);
}

function counts(arr) {
  const h = new Uint32Array(256);
  for (let i = 0; i < arr.length; i++) h[arr[i]]++;
  return { get: (v) => h[v] };
}

function renderPhaseTable() {
  const m = counts(state.measured), c = counts(state.corrected);
  const total = state.map.rows;
  const t = $("phase-table");
  t.innerHTML = "";
  const rows = [{ id: 0, name: "Not indexed" }, ...state.map.phases];
  for (const p of rows) {
    const tr = document.createElement("tr");
    const mv = m.get(p.id) || 0, cv = c.get(p.id) || 0;
    const pct = (v) => (total ? ((100 * v) / total).toFixed(1) : "0");
    tr.innerHTML = `<td><input type="color" value="${state.colors[p.id]}" title="Colour of ${escapeHtml(p.name)}"></td>
      <td class="pid">${p.id}</td><td class="pname" title="${escapeHtml(p.name)}${p.lattice ? ` — a = ${escapeHtml(p.lattice)} Å, ${state.map.format === "ang" ? "symmetry" : "Laue"} ${escapeHtml(p.laue_group)}` : ""}">${escapeHtml(p.name)}</td>
      <td class="num">${pct(mv)}% → <b>${pct(cv)}%</b></td>`;
    tr.querySelector("input").addEventListener("input", (e) => {
      state.colors[p.id] = e.target.value;
      renderOverlay();
      renderRegionList();
      viewer.requestDraw();
      scheduleAutosave();
    });
    t.append(tr);
  }
  const changed = countChanged();
  const tr = document.createElement("tr");
  tr.innerHTML = `<td colspan="4" class="num">${fmt(changed)} of ${fmt(total)} points will change phase</td>`;
  t.append(tr);
}

function countChanged() {
  let n = 0;
  const a = state.measured, b = state.corrected;
  for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) n++;
  return n;
}

function renderRegionList() {
  if (!state.session) return;
  const ol = $("region-list");
  ol.innerHTML = "";
  const regions = state.session.regions;
  $("region-count").textContent = regions.length ? `(${regions.length})` : "";
  if (!regions.length) {
    const li = document.createElement("li");
    li.className = "empty";
    li.textContent = "No regions yet. Draw one with the Polygon (P), Freehand (L) or Rectangle (R) tool.";
    ol.append(li);
    return;
  }
  regions.forEach((r, k) => {
    const li = document.createElement("li");
    if (r.id === state.selectedId) li.className = "selected";
    const dashed = r.phase === null || r.phase === MEASURED ? " dashed" : "";
    li.innerHTML = `<span class="swatch${dashed}" style="background:${colorOf(r.phase)}"></span>
      <span class="rname" title="Double-click to rename">${escapeHtml(r.name)}</span>
      <span class="rphase">${escapeHtml(phaseLabel(r.phase))}</span>
      <span class="rpx" title="Points this region sets (after overlaps and rules)">${fmt(state.regionPixels[k] || 0)}</span>
      <button data-a="down" title="Lower priority ([)">▼</button><button data-a="up" title="Higher priority (])">▲</button><button data-a="del" title="Delete (Del)">✕</button>`;
    li.addEventListener("click", (e) => {
      const a = e.target.dataset.a;
      if (a === "up") return moveRegion(r.id, 1);
      if (a === "down") return moveRegion(r.id, -1);
      if (a === "del") return deleteRegion(r.id);
      select(r.id);
    });
    li.querySelector(".rname").addEventListener("dblclick", () => {
      const name = prompt("Region name", r.name);
      if (name && name.trim() && name.trim() !== r.name) {
        r.name = name.trim().slice(0, 60);
        commit("rename region");
      }
    });
    li.addEventListener("contextmenu", (e) => {
      e.preventDefault();
      select(r.id);
      const st = $("stage").getBoundingClientRect();
      openPicker(r.id, { sx: st.width - 250, sy: e.clientY - st.top });
    });
    ol.prepend(li); // top of the list = highest priority, matching what you see on top
  });
}

function syncControls() {
  const o = state.session.options;
  $("sel-unannotated").value = o.unannotated === null || o.unannotated === undefined ? "" : String(o.unannotated);
  $("chk-unindexed").checked = !!o.include_unindexed;
}

// ----------------------------------------------------------------------- readout
let pixelTimer = 0;
function hover(p) {
  if (!p || !state.map) {
    $("readout").textContent = "";
    return;
  }
  const x = Math.floor(p.x), y = Math.floor(p.y);
  const { width, height, xstep, ystep } = state.map;
  if (x < 0 || y < 0 || x >= width || y >= height) {
    $("readout").textContent = "";
    return;
  }
  const i = y * width + x;
  const m = state.measured[i], c = state.corrected[i];
  const name = (v) => (v === MISSING ? "no data" : v === 0 ? "not indexed" : phaseById(v)?.name || v);
  const base = `x ${x}, y ${y} (${(x * xstep).toFixed(2)}, ${(y * ystep).toFixed(2)} µm) · measured: ${name(m)} · corrected: ${name(c)}`;
  $("readout").textContent = base;
  clearTimeout(pixelTimer);
  pixelTimer = setTimeout(async () => {
    try {
      const info = await (await api(`/api/maps/${state.map.id}/pixel?x=${x}&y=${y}`)).json();
      const f = info.fields || {};
      const extra = ["BC", "MAD", "Bands", "IQ", "CI", "Fit"].filter((k) => k in f).map((k) => `${k} ${f[k]}`).join(" · ");
      if ($("readout").textContent === base && extra) $("readout").textContent = `${base} · ${extra}`;
    } catch { /* readout only */ }
  }, 150);
}

// ----------------------------------------------------------------------- save / load / export
function sessionForFile() {
  return { ...state.session, display: { colors: state.colors }, saved_at: new Date().toISOString() };
}

function saveSession() {
  if (!state.map) return;
  const stem = state.map.name.replace(/\.(ctf|ang)$/i, "");
  download(new Blob([JSON.stringify(sessionForFile(), null, 1)], { type: "application/json" }), `${stem}.phasefix.json`);
  state.savedSnapshot = snapshot();
  flushAutosave();
  toast("Session saved. Load it again with “Load session…”, or apply it from the command line with `ebsd-phasefix apply`.");
}

async function loadSessionFile(file) {
  if (!file) return;
  try {
    const s = JSON.parse(await file.text());
    if (s.format !== "ebsd-phasefix-session" || !Array.isArray(s.regions)) throw new Error("This is not a session file of this tool.");
    const c = s.ctf || {};
    if (c.width !== undefined && (c.width !== state.map.width || c.height !== state.map.height)) {
      throw new Error(`The session was drawn on a ${c.width} × ${c.height} map; this map is ${state.map.width} × ${state.map.height}.`);
    }
    if (c.sha256 && c.sha256 !== state.map.sha256 &&
        !confirm(`This session was drawn on a different file (${c.name || "unknown"}). Apply its regions to ${state.map.name} anyway?`)) return;
    if (s.display && s.display.colors) Object.assign(state.colors, s.display.colors);
    applyLoadedSession(s, "load session");
    toast(`Loaded ${s.regions.length} regions. Undo (Ctrl+Z) returns to the previous state.`);
  } catch (e) {
    toast(`Could not load the session: ${e.message}`, true, 7000);
  }
}

async function exportCtf() {
  if (!state.map) return;
  const unassigned = state.session.regions.filter((r) => r.phase === null).length;
  if (unassigned && !confirm(`${unassigned} region${unassigned === 1 ? " has" : "s have"} no phase yet and will be ignored. Export anyway?`)) return;
  toast("Writing the corrected file…", false, 60000);
  try {
    const res = await api(`/api/maps/${state.map.id}/export`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session: state.session, client_hash: phaseHash(state.corrected) }),
    });
    const report = JSON.parse(decodeURIComponent(res.headers.get("X-Phasefix-Report") || "%7B%7D"));
    const name = decodeURIComponent(res.headers.get("X-Phasefix-Filename") || "corrected.ctf");
    download(await res.blob(), name);
    const tr = Object.entries(report.transitions || {}).map(([k, v]) => {
      const [a, b] = k.split("->").map(Number);
      return `${phaseLabel(a)} → ${phaseLabel(b)}: ${fmt(v)}`;
    });
    toast(`Exported ${name}\n${fmt(report.rows_changed)} rows changed${tr.length ? `\n${tr.join("\n")}` : ""}\nTip: also save the session (Ctrl+S) to keep the regions.`, false, 9000);
  } catch (e) {
    toast(`Export failed: ${e.message}`, true, 10000);
  }
}

// ----------------------------------------------------------------------- events
function bindUi() {
  $("btn-open").addEventListener("click", () => $("file-ctf").click());
  $("file-ctf").addEventListener("change", (e) => {
    openFile(e.target.files[0]);
    e.target.value = "";
  });
  $("btn-load-session").addEventListener("click", () => $("file-session").click());
  $("file-session").addEventListener("change", (e) => {
    loadSessionFile(e.target.files[0]);
    e.target.value = "";
  });
  $("btn-save-session").addEventListener("click", saveSession);
  $("btn-export").addEventListener("click", exportCtf);
  $("btn-undo").addEventListener("click", undo);
  $("btn-redo").addEventListener("click", redo);
  $("btn-help").addEventListener("click", () => $("help-dialog").showModal());

  $("sel-layer").addEventListener("change", (e) => setBackground(e.target.value));
  $("btn-ref").addEventListener("click", () => $("file-ref").click());
  $("file-ref").addEventListener("change", (e) => {
    loadReference(e.target.files[0]);
    e.target.value = "";
  });
  for (const r of document.querySelectorAll('input[name="ov"]')) {
    r.addEventListener("change", () => setOverlayMode(r.value));
  }
  $("rng-opacity").addEventListener("input", (e) => {
    viewer.overlayAlpha = e.target.value / 100;
    $("lbl-opacity").textContent = `${e.target.value}%`;
    viewer.requestDraw();
  });
  $("rng-bright").addEventListener("input", (e) => {
    viewer.filter.brightness = +e.target.value;
    viewer.requestDraw();
  });
  $("rng-contrast").addEventListener("input", (e) => {
    viewer.filter.contrast = +e.target.value;
    viewer.requestDraw();
  });
  $("chk-outlines").addEventListener("change", (e) => {
    viewer.showOutlines = e.target.checked;
    viewer.requestDraw();
  });
  $("sel-unannotated").addEventListener("change", (e) => {
    state.session.options.unannotated = e.target.value === "" ? null : +e.target.value;
    commit("change outside-region rule");
  });
  $("chk-unindexed").addEventListener("change", (e) => {
    state.session.options.include_unindexed = e.target.checked;
    commit("change non-indexed rule");
  });

  // Drag and drop a .ctf / .ang (or a session .json) anywhere.
  const dz = $("dropzone");
  window.addEventListener("dragover", (e) => {
    e.preventDefault();
    dz.classList.add("over");
  });
  window.addEventListener("dragleave", () => dz.classList.remove("over"));
  window.addEventListener("drop", (e) => {
    e.preventDefault();
    dz.classList.remove("over");
    const f = e.dataTransfer.files[0];
    if (!f) return;
    if (/\.json$/i.test(f.name) && state.map) loadSessionFile(f);
    else openFile(f);
  });

  window.addEventListener("keydown", onKey);
  window.addEventListener("keyup", (e) => {
    if (e.code === "Space") {
      viewer.spaceDown = false;
      viewer._cursor();
    }
  });
  window.addEventListener("pagehide", flushAutosave);
  window.addEventListener("beforeunload", (e) => {
    flushAutosave();
    if (state.undo.length && snapshot() !== state.savedSnapshot) {
      // Work is autosaved, but warn so the session file is not forgotten.
      e.preventDefault();
    }
  });
  document.addEventListener("pointerdown", (e) => {
    const pk = $("picker");
    if (!pk.hidden && !pk.contains(e.target)) closePicker();
  }, true); // capture: runs before the canvas handler, which may open a new picker
}

function setOverlayMode(mode) {
  state.overlayMode = mode;
  for (const r of document.querySelectorAll('input[name="ov"]')) r.checked = r.value === mode;
  if (state.map) renderOverlay();
  viewer.requestDraw();
}

function onKey(e) {
  const tag = (e.target.tagName || "").toLowerCase();
  if (tag === "input" && e.target.type !== "range" && e.target.type !== "checkbox" && e.target.type !== "radio") return;
  if (tag === "select" || tag === "textarea" || $("help-dialog").open) return;
  const ctrl = e.ctrlKey || e.metaKey;
  const k = e.key;
  if (ctrl && (k === "z" || k === "Z")) {
    e.preventDefault();
    if (viewer.isDrawing()) viewer.cancelDrawing();
    return e.shiftKey ? redo() : undo();
  }
  if (ctrl && (k === "y" || k === "Y")) {
    e.preventDefault();
    return redo();
  }
  if (ctrl && (k === "s" || k === "S")) {
    e.preventDefault();
    return saveSession();
  }
  if (ctrl && (k === "e" || k === "E")) {
    e.preventDefault();
    return exportCtf();
  }
  if (k === "?") return $("help-dialog").showModal();
  if (!state.map || ctrl || e.altKey) return;

  const pickerOpen = !$("picker").hidden;
  const sel = state.selectedId;
  if (k === "Escape") {
    if (pickerOpen) return closePicker();
    if (viewer.cancelDrawing()) return;
    return select(null);
  }
  if (k === "Enter" && viewer.draft) return viewer.closeDraft();
  if (k === "Enter" && sel && !pickerOpen) {
    const st = $("stage").getBoundingClientRect();
    return openPicker(sel, { sx: st.width / 2, sy: st.height / 2 });
  }
  if (k === "Backspace" && viewer.draft) {
    e.preventDefault();
    return viewer.popDraftPoint();
  }
  if (e.code === "Space") {
    e.preventDefault();
    viewer.spaceDown = true;
    viewer._cursor();
    return;
  }
  // Phase assignment for the selected region.
  if (sel && !viewer.isDrawing()) {
    if (/^[0-9]$/.test(k)) {
      const ph = +k;
      if (ph !== 0 && !phaseById(ph)) return toast(`This map has no phase ${ph}.`);
      closePicker();
      return assign(sel, ph);
    }
    if (k === "u" || k === "U") { closePicker(); return assign(sel, null); }
    if (k === "k" || k === "K") { closePicker(); return assign(sel, MEASURED); }
    if (k === "Delete" || k === "Backspace") { e.preventDefault(); closePicker(); return deleteRegion(sel); }
    if (k === "[") return moveRegion(sel, -1);
    if (k === "]") return moveRegion(sel, 1);
    const step = e.shiftKey ? 10 : 1;
    const arrows = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] };
    if (arrows[k]) {
      e.preventDefault();
      return nudge(sel, ...arrows[k]);
    }
  }
  if (k === "Tab") {
    e.preventDefault();
    const list = state.session.regions;
    if (!list.length) return;
    const i = list.findIndex((r) => r.id === sel);
    const next = list[(i + (e.shiftKey ? -1 : 1) + list.length) % list.length];
    select(next.id);
    const xs = next.points.map((p) => p[0]), ys = next.points.map((p) => p[1]);
    if (polygonArea(next.points) > 0) viewer.centerOn((Math.min(...xs) + Math.max(...xs)) / 2, (Math.min(...ys) + Math.max(...ys)) / 2);
    return;
  }
  const lower = k.toLowerCase();
  if (lower === "v") return setTool("select");
  if (lower === "p") return setTool("polygon");
  if (lower === "l") return setTool("lasso");
  if (lower === "r") return setTool("rect");
  if (lower === "f") return viewer.fit();
  if (k === "+" || k === "=") return viewer.zoomAt(1.25);
  if (k === "-" || k === "_") return viewer.zoomAt(0.8);
  if (lower === "m") return setOverlayMode(state.overlayMode === "measured" ? "corrected" : "measured");
  if (lower === "o") return setOverlayMode(state.overlayMode === "off" ? "corrected" : "off");
  if (lower === "h") {
    viewer.showOutlines = !viewer.showOutlines;
    $("chk-outlines").checked = viewer.showOutlines;
    viewer.requestDraw();
  }
}

// ----------------------------------------------------------------------- start
async function start() {
  buildToolbar();
  bindUi();
  setTool("polygon");
  try {
    const maps = await (await api("/api/maps")).json();
    if (maps.length) {
      const meta = await (await api(`/api/maps/${maps[maps.length - 1].id}`)).json();
      await loadMap(meta);
    }
  } catch (e) {
    toast(`Could not reach the server: ${e.message}`, true, 8000);
  }
}

start();
window.__phasefix = { state, viewer }; // for tests and debugging
