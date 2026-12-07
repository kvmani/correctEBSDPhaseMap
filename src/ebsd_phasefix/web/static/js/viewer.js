// Canvas viewer: pan/zoom, background + phase overlay, and the region tools.
// Regions are vector polygons in image pixel coordinates; the viewer edits their points in
// place while dragging and reports each finished edit through callbacks so the caller can
// record it in the undo history. Pan/zoom design adapted from OnlineAnnotator's editor.
import { pointInPolygon, segmentDistance, simplify } from "./raster.js";

export const TOOLS = {
  select: { key: "V", label: "Select / edit", hint: "Click a region to choose its phase. Drag a region to move it, drag a corner to reshape it, drag an edge to add a corner. Right-click (or Alt+click) a corner to remove it. Arrows nudge, Del deletes. Drag empty space to pan." },
  polygon: { key: "P", label: "Polygon", hint: "Click to place corners, or hold the button and trace. Double-click, Enter or click the first corner to close. Backspace removes the last corner, Esc cancels." },
  lasso: { key: "L", label: "Freehand", hint: "Hold the mouse button and draw around a region; releasing closes it. The outline becomes editable corners." },
  rect: { key: "R", label: "Rectangle", hint: "Drag a box. It becomes a four-corner polygon you can reshape with the Select tool." },
  pan: { key: "Space", label: "Pan", hint: "Drag to move the map. Scroll to zoom. In any tool, hold Space or drag with the middle button to pan." },
};

const MIN_SCALE = 0.02;
const MAX_SCALE = 64;
const VERTEX_HIT = 8;
const EDGE_HIT = 6;
const CLOSE_HIT = 9;

export class Viewer {
  constructor(host, cb) {
    this.host = host;
    this.cb = cb; // colorOf, onSelect, onClickRegion, onRegionDrawn, onLiveChange, onCommit, onHover, onView, onMessage
    this.canvas = document.createElement("canvas");
    this.canvas.className = "viewer-canvas";
    this.canvas.tabIndex = 0;
    host.append(this.canvas);
    this.ctx = this.canvas.getContext("2d");
    this.tool = "select";
    this.regions = [];
    this.selectedId = null;
    this.background = null;
    this.overlay = null;
    this.overlayAlpha = 0.45;
    this.showOverlay = true;
    this.showOutlines = true;
    this.filter = { brightness: 100, contrast: 100 };
    this.scale = 1;
    this.ox = 0;
    this.oy = 0;
    this.draft = null; // points of a polygon being drawn
    this.drag = null;
    this.hover = null;
    this.spaceDown = false;
    this._frame = 0;
    this._bind();
    new ResizeObserver(() => this.resize()).observe(host);
  }

  setMap(width, height) {
    this.width = width;
    this.height = height;
    this.draft = null;
    this.drag = null;
    this.resize();
    this.fit();
  }

  // ------------------------------------------------------------------ view
  resize() {
    const r = this.host.getBoundingClientRect();
    this.dpr = window.devicePixelRatio || 1;
    this.viewW = Math.max(1, r.width);
    this.viewH = Math.max(1, r.height);
    this.canvas.width = Math.round(this.viewW * this.dpr);
    this.canvas.height = Math.round(this.viewH * this.dpr);
    this.canvas.style.width = `${this.viewW}px`;
    this.canvas.style.height = `${this.viewH}px`;
    this.requestDraw();
  }

  fit() {
    if (!this.width) return;
    const pad = 20;
    this.scale = Math.max(MIN_SCALE, Math.min(MAX_SCALE, Math.min((this.viewW - 2 * pad) / this.width, (this.viewH - 2 * pad) / this.height)));
    this.ox = (this.viewW - this.width * this.scale) / 2;
    this.oy = (this.viewH - this.height * this.scale) / 2;
    this._viewChanged();
  }

  zoomAt(factor, sx = this.viewW / 2, sy = this.viewH / 2) {
    const next = Math.max(MIN_SCALE, Math.min(MAX_SCALE, this.scale * factor));
    this.ox = sx - ((sx - this.ox) * next) / this.scale;
    this.oy = sy - ((sy - this.oy) * next) / this.scale;
    this.scale = next;
    this._viewChanged();
  }

  centerOn(x, y) {
    this.ox = this.viewW / 2 - x * this.scale;
    this.oy = this.viewH / 2 - y * this.scale;
    this._viewChanged();
  }

  _viewChanged() {
    this.requestDraw();
    this.cb.onView?.(this.scale);
  }

  toImage(e) {
    const r = this.canvas.getBoundingClientRect();
    const sx = e.clientX - r.left, sy = e.clientY - r.top;
    return { x: (sx - this.ox) / this.scale, y: (sy - this.oy) / this.scale, sx, sy };
  }

  toScreen([x, y]) {
    return [this.ox + x * this.scale, this.oy + y * this.scale];
  }

  // ------------------------------------------------------------------ drawing
  requestDraw() {
    if (this._frame) return;
    this._frame = requestAnimationFrame(() => {
      this._frame = 0;
      this.draw();
    });
  }

  draw() {
    const ctx = this.ctx;
    ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
    ctx.clearRect(0, 0, this.viewW, this.viewH);
    if (!this.width) return;
    ctx.save();
    ctx.translate(this.ox, this.oy);
    ctx.scale(this.scale, this.scale);
    ctx.imageSmoothingEnabled = this.scale < 1;
    ctx.fillStyle = "#000";
    ctx.fillRect(0, 0, this.width, this.height);
    if (this.background) {
      const { brightness, contrast } = this.filter;
      if (brightness !== 100 || contrast !== 100) ctx.filter = `brightness(${brightness}%) contrast(${contrast}%)`;
      ctx.drawImage(this.background, 0, 0, this.width, this.height);
      ctx.filter = "none";
    }
    if (this.overlay && this.showOverlay && this.overlayAlpha > 0) {
      ctx.imageSmoothingEnabled = false;
      ctx.globalAlpha = this.overlayAlpha;
      ctx.drawImage(this.overlay, 0, 0);
      ctx.globalAlpha = 1;
    }
    ctx.restore();
    this._drawRegions(ctx);
    this._drawDraft(ctx);
  }

  _path(ctx, points, close = true) {
    ctx.beginPath();
    points.forEach((p, k) => {
      const [x, y] = this.toScreen(p);
      if (k) ctx.lineTo(x, y);
      else ctx.moveTo(x, y);
    });
    if (close) ctx.closePath();
  }

  _drawRegions(ctx) {
    const sel = this.selected();
    if (this.showOutlines) {
      for (const r of this.regions) {
        if (r === sel) continue;
        this._strokeRegion(ctx, r, false);
      }
    }
    if (!sel) return;
    this._path(ctx, sel.points);
    ctx.fillStyle = "rgba(255,255,255,0.10)";
    ctx.fill("evenodd");
    this._strokeRegion(ctx, sel, true);
    // Corner handles.
    const hv = this.hover && this.hover.vertex;
    sel.points.forEach((p, k) => {
      const [x, y] = this.toScreen(p);
      const s = hv && hv.index === k ? 5 : 3.5;
      ctx.fillStyle = "#fff";
      ctx.strokeStyle = "#000";
      ctx.lineWidth = 1;
      ctx.fillRect(x - s, y - s, 2 * s, 2 * s);
      ctx.strokeRect(x - s, y - s, 2 * s, 2 * s);
    });
    // Where a drag on the edge would add a corner.
    if (this.hover && this.hover.edge && !hv && !this.drag) {
      const [x, y] = this.toScreen([this.hover.edge.x, this.hover.edge.y]);
      ctx.beginPath();
      ctx.arc(x, y, 4.5, 0, Math.PI * 2);
      ctx.fillStyle = "#ffd54a";
      ctx.fill();
      ctx.strokeStyle = "#000";
      ctx.stroke();
    }
  }

  _strokeRegion(ctx, r, selected) {
    const color = this.cb.colorOf(r.phase);
    this._path(ctx, r.points);
    ctx.lineJoin = "round";
    ctx.strokeStyle = "rgba(0,0,0,0.85)";
    ctx.lineWidth = selected ? 4.5 : 3;
    ctx.setLineDash([]);
    ctx.stroke();
    ctx.strokeStyle = color;
    ctx.lineWidth = selected ? 2.5 : 1.5;
    if (r.phase === null || r.phase === undefined || r.phase === "measured") ctx.setLineDash([6, 4]);
    ctx.stroke();
    ctx.setLineDash([]);
    if (this.showOutlines && r.points.length) {
      let cx = 0, cy = 0;
      for (const p of r.points) { cx += p[0]; cy += p[1]; }
      const [x, y] = this.toScreen([cx / r.points.length, cy / r.points.length]);
      const label = r.name;
      ctx.font = "11px system-ui, sans-serif";
      const w = ctx.measureText(label).width + 8;
      ctx.fillStyle = "rgba(0,0,0,0.65)";
      ctx.fillRect(x - w / 2, y - 8, w, 16);
      ctx.fillStyle = color;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(label, x, y);
      ctx.textAlign = "start";
    }
  }

  _drawDraft(ctx) {
    const d = this.drag;
    if (d && d.kind === "rect") {
      const [x0, y0] = this.toScreen([d.start.x, d.start.y]);
      const [x1, y1] = this.toScreen([d.cur.x, d.cur.y]);
      ctx.setLineDash([6, 4]);
      ctx.strokeStyle = "#ffd54a";
      ctx.lineWidth = 1.5;
      ctx.strokeRect(Math.min(x0, x1), Math.min(y0, y1), Math.abs(x1 - x0), Math.abs(y1 - y0));
      ctx.setLineDash([]);
    }
    if (d && d.kind === "lasso" && d.points.length > 1) {
      this._path(ctx, d.points, false);
      ctx.strokeStyle = "#ffd54a";
      ctx.lineWidth = 1.5;
      ctx.setLineDash([5, 3]);
      ctx.stroke();
      ctx.setLineDash([]);
    }
    if (this.draft && this.draft.length) {
      this._path(ctx, this.draft, false);
      if (this.hover) ctx.lineTo(this.hover.sx, this.hover.sy);
      ctx.strokeStyle = "#000";
      ctx.lineWidth = 3;
      ctx.stroke();
      ctx.strokeStyle = "#ffd54a";
      ctx.lineWidth = 1.5;
      ctx.stroke();
      this.draft.forEach((p, k) => {
        const [x, y] = this.toScreen(p);
        ctx.beginPath();
        ctx.arc(x, y, k === 0 ? 6 : 3, 0, Math.PI * 2);
        ctx.fillStyle = k === 0 ? "#ffd54a" : "#fff";
        ctx.fill();
        ctx.strokeStyle = "#000";
        ctx.lineWidth = 1;
        ctx.stroke();
      });
    }
  }

  // ------------------------------------------------------------------ hit testing
  selected() {
    return this.regions.find((r) => r.id === this.selectedId) || null;
  }

  _vertexAt(region, sx, sy) {
    let best = null;
    region.points.forEach((p, index) => {
      const [x, y] = this.toScreen(p);
      const d = Math.hypot(x - sx, y - sy);
      if (d <= VERTEX_HIT && (!best || d < best.d)) best = { index, d };
    });
    return best;
  }

  _edgeAt(region, sx, sy) {
    const pts = region.points.map((p) => this.toScreen(p));
    let best = null;
    for (let k = 0; k < pts.length; k++) {
      const s = segmentDistance([sx, sy], pts[k], pts[(k + 1) % pts.length]);
      if (s.d <= EDGE_HIT && (!best || s.d < best.d)) best = { index: k, d: s.d, x: (s.x - this.ox) / this.scale, y: (s.y - this.oy) / this.scale };
    }
    return best;
  }

  // Topmost region containing the point; `below` skips regions above (and including) it.
  regionAt(x, y, below = null) {
    let skipping = below !== null;
    for (let k = this.regions.length - 1; k >= 0; k--) {
      const r = this.regions[k];
      if (skipping) {
        if (r.id === below) skipping = false;
        continue;
      }
      if (pointInPolygon(x, y, r.points)) return r;
    }
    return below !== null ? this.regionAt(x, y, null) : null;
  }

  // ------------------------------------------------------------------ tools
  setTool(name) {
    if (this.draft && name !== this.tool) this.draft = null;
    this.tool = name;
    this._cursor();
    this.requestDraw();
  }

  isDrawing() {
    return !!(this.draft && this.draft.length) || !!(this.drag && ["lasso", "rect"].includes(this.drag.kind));
  }

  cancelDrawing() {
    const had = this.isDrawing();
    this.draft = null;
    if (this.drag && ["lasso", "rect"].includes(this.drag.kind)) this.drag = null;
    this.requestDraw();
    return had;
  }

  popDraftPoint() {
    if (!this.draft) return false;
    this.draft.pop();
    if (!this.draft.length) this.draft = null;
    this.requestDraw();
    return true;
  }

  closeDraft() {
    const pts = this.draft;
    this.draft = null;
    this.requestDraw();
    if (!pts || pts.length < 3) {
      if (pts) this.cb.onMessage?.("A region needs at least three corners.");
      return;
    }
    this._finish(simplify([...pts, pts[0]], Math.min(0.5, 1 / this.scale)).slice(0, -1));
  }

  _finish(points, screen = null) {
    const clean = points.filter((p, k) => k === 0 || p[0] !== points[k - 1][0] || p[1] !== points[k - 1][1]);
    if (clean.length < 3) {
      this.cb.onMessage?.("That outline is too small to be a region.");
      return;
    }
    const at = screen || this.toScreen(clean[clean.length - 1]);
    this.cb.onRegionDrawn(clean.map(([x, y]) => [round3(x), round3(y)]), { sx: at[0], sy: at[1] });
  }

  _clampPt(x, y) {
    return [Math.max(0, Math.min(this.width, x)), Math.max(0, Math.min(this.height, y))];
  }

  _cursor() {
    const d = this.drag;
    let c = "crosshair";
    if (d && d.kind === "pan") c = "grabbing";
    else if (this.tool === "pan" || this.spaceDown) c = "grab";
    else if (this.tool === "select") {
      const h = this.hover;
      c = h && (h.vertex || h.edge) ? "pointer" : h && h.region ? "move" : "default";
      if (d && (d.kind === "move" || d.kind === "vertex")) c = "grabbing";
    }
    this.canvas.style.cursor = c;
  }

  _bind() {
    const c = this.canvas;
    c.addEventListener("contextmenu", (e) => e.preventDefault());
    c.addEventListener("wheel", (e) => {
      e.preventDefault();
      const p = this.toImage(e);
      this.zoomAt(Math.exp(-e.deltaY * (e.deltaMode === 1 ? 0.05 : 0.0015)), p.sx, p.sy);
    }, { passive: false });
    c.addEventListener("pointerdown", (e) => this._down(e));
    c.addEventListener("pointermove", (e) => this._move(e));
    c.addEventListener("pointerup", (e) => this._up(e));
    c.addEventListener("pointercancel", (e) => this._up(e));
    c.addEventListener("pointerleave", () => {
      this.hover = null;
      this.cb.onHover?.(null);
      this.requestDraw();
    });
  }

  _down(e) {
    if (!this.width) return;
    c_focus(this.canvas);
    const p = this.toImage(e);
    if (e.button === 1 || (e.button === 0 && (this.tool === "pan" || this.spaceDown))) {
      this.drag = { kind: "pan", sx: p.sx, sy: p.sy, ox: this.ox, oy: this.oy };
      this.canvas.setPointerCapture(e.pointerId);
      this._cursor();
      return;
    }
    if (this.tool === "select") return this._downSelect(e, p);
    if (e.button !== 0) return;
    this.canvas.setPointerCapture(e.pointerId);
    if (this.tool === "polygon") {
      // PointerEvent.detail is not a reliable click count in every browser: detect it here.
      const last = this._lastDown;
      const now = performance.now();
      const dbl = !!last && now - last.t < 450 && Math.hypot(last.sx - p.sx, last.sy - p.sy) < 6;
      this._lastDown = dbl ? null : { t: now, sx: p.sx, sy: p.sy };
      if (this.draft && this.draft.length >= 3) {
        const [fx, fy] = this.toScreen(this.draft[0]);
        if (dbl || Math.hypot(fx - p.sx, fy - p.sy) <= CLOSE_HIT) {
          this.closeDraft();
          return;
        }
      }
      if (dbl) return;
      this.draft = this.draft || [];
      this.draft.push(this._clampPt(p.x, p.y));
      this.drag = { kind: "trace", sx: p.sx, sy: p.sy };
    } else if (this.tool === "lasso") {
      this.drag = { kind: "lasso", points: [this._clampPt(p.x, p.y)], lastS: [p.sx, p.sy] };
    } else if (this.tool === "rect") {
      this.drag = { kind: "rect", start: p, cur: p };
    }
    this.requestDraw();
  }

  _downSelect(e, p) {
    const sel = this.selected();
    const wantsDelete = e.button === 2 || (e.button === 0 && e.altKey);
    if (sel) {
      const v = this._vertexAt(sel, p.sx, p.sy);
      if (v) {
        if (wantsDelete) {
          if (sel.points.length <= 3) {
            this.cb.onMessage?.("A region needs at least three corners; delete the region instead (Del).");
          } else {
            sel.points.splice(v.index, 1);
            this.hover = null;
            this.cb.onLiveChange();
            this.cb.onCommit("remove corner");
          }
          this.requestDraw();
          return;
        }
        if (e.button !== 0) return;
        this.drag = { kind: "vertex", region: sel, index: v.index, moved: false };
        this.canvas.setPointerCapture(e.pointerId);
        this._cursor();
        return;
      }
      const edge = e.button === 0 && this._edgeAt(sel, p.sx, p.sy);
      if (edge) {
        sel.points.splice(edge.index + 1, 0, [round3(edge.x), round3(edge.y)]);
        this.drag = { kind: "vertex", region: sel, index: edge.index + 1, moved: true, label: "add corner" };
        this.canvas.setPointerCapture(e.pointerId);
        this.cb.onLiveChange();
        this.requestDraw();
        return;
      }
    }
    if (e.button !== 0) return;
    const hit = e.altKey && sel ? this.regionAt(p.x, p.y, sel.id) : this.regionAt(p.x, p.y);
    this.canvas.setPointerCapture(e.pointerId);
    if (hit) {
      const wasSelected = hit.id === this.selectedId;
      if (!wasSelected) this.cb.onSelect(hit.id);
      this.drag = { kind: "move", region: hit, start: p, last: p, moved: false, orig: hit.points.map((q) => q.slice()) };
    } else {
      this.cb.onSelect(null);
      this.drag = { kind: "pan", sx: p.sx, sy: p.sy, ox: this.ox, oy: this.oy, fromSelect: true };
    }
    this._cursor();
    this.requestDraw();
  }

  _move(e) {
    if (!this.width) return;
    const p = this.toImage(e);
    const d = this.drag;
    this.hover = { ...p, shift: e.shiftKey };
    if (d) {
      if (d.kind === "pan") {
        this.ox = d.ox + p.sx - d.sx;
        this.oy = d.oy + p.sy - d.sy;
        this._viewChanged();
      } else if (d.kind === "vertex") {
        d.region.points[d.index] = this._clampPt(round3(p.x), round3(p.y));
        d.moved = true;
        this.cb.onLiveChange();
      } else if (d.kind === "move") {
        if (!d.moved && Math.hypot(p.sx - d.start.sx, p.sy - d.start.sy) < 4) return;
        d.moved = true;
        const dx = p.x - d.start.x, dy = p.y - d.start.y;
        d.region.points = d.orig.map(([x, y]) => [round3(x + dx), round3(y + dy)]);
        this.cb.onLiveChange();
      } else if (d.kind === "trace" && this.draft) {
        const last = this.toScreen(this.draft[this.draft.length - 1]);
        if (Math.hypot(last[0] - p.sx, last[1] - p.sy) >= 5) {
          this.draft.push(this._clampPt(p.x, p.y));
          d.traced = true;
        }
      } else if (d.kind === "lasso") {
        if (Math.hypot(d.lastS[0] - p.sx, d.lastS[1] - p.sy) >= 2) {
          d.points.push(this._clampPt(p.x, p.y));
          d.lastS = [p.sx, p.sy];
        }
      } else if (d.kind === "rect") {
        d.cur = p;
      }
    } else if (this.tool === "select") {
      const sel = this.selected();
      const vertex = sel && this._vertexAt(sel, p.sx, p.sy);
      this.hover.vertex = vertex;
      this.hover.edge = sel && !vertex ? this._edgeAt(sel, p.sx, p.sy) : null;
      this.hover.region = this.regionAt(p.x, p.y);
    }
    this._cursor();
    this.cb.onHover?.(p);
    this.requestDraw();
  }

  _up(e) {
    const d = this.drag;
    this.drag = null;
    if (this.canvas.hasPointerCapture?.(e.pointerId)) this.canvas.releasePointerCapture(e.pointerId);
    if (!d) return;
    const p = this.toImage(e);
    if (d.kind === "vertex" && d.moved) this.cb.onCommit(d.label || "move corner");
    else if (d.kind === "move") {
      if (d.moved) this.cb.onCommit("move region");
      else this.cb.onClickRegion(d.region.id, { sx: p.sx, sy: p.sy });
    } else if (d.kind === "lasso") {
      if (d.points.length >= 3) this._finish(simplify([...d.points, d.points[0]], 1.5 / this.scale).slice(0, -1), [p.sx, p.sy]);
    } else if (d.kind === "rect") {
      const [x0, y0] = this._clampPt(Math.min(d.start.x, d.cur.x), Math.min(d.start.y, d.cur.y));
      const [x1, y1] = this._clampPt(Math.max(d.start.x, d.cur.x), Math.max(d.start.y, d.cur.y));
      if ((x1 - x0) * this.scale < 4 || (y1 - y0) * this.scale < 4) this.cb.onMessage?.("Drag a larger box.");
      else this._finish([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], [p.sx, p.sy]);
    }
    this._cursor();
    this.requestDraw();
  }
}

function round3(v) {
  return Math.round(v * 1000) / 1000;
}

function c_focus(el) {
  if (document.activeElement !== el) el.focus({ preventScroll: true });
}
