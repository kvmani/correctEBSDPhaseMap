// Region geometry and the corrected phase map. This file mirrors src/ebsd_phasefix/regions.py
// operation for operation: a pixel belongs to a polygon when its centre (i+0.5, j+0.5) is
// inside by the even-odd rule. Keep the two in step; tests/test_js_parity.py checks it.

export const MISSING = 255;
export const MEASURED = "measured";

// Calls cb(row, firstColumn, lastColumn) for each run of pixels inside the polygon.
export function polygonSpans(points, width, height, cb) {
  const n = points.length;
  if (n < 3) return;
  let ymin = Infinity, ymax = -Infinity;
  for (const p of points) {
    if (p[1] < ymin) ymin = p[1];
    if (p[1] > ymax) ymax = p[1];
  }
  const jStart = Math.max(0, Math.ceil(ymin - 0.5));
  const jEnd = Math.min(height - 1, Math.ceil(ymax - 0.5) - 1);
  const xs = [];
  for (let j = jStart; j <= jEnd; j++) {
    const yc = j + 0.5;
    xs.length = 0;
    for (let k = 0; k < n; k++) {
      const [a, b] = points[k];
      const [c, d] = points[(k + 1) % n];
      if ((b <= yc) !== (d <= yc)) xs.push(a + (yc - b) * (c - a) / (d - b));
    }
    if (!xs.length) continue;
    xs.sort((u, v) => u - v);
    for (let k = 0; k + 1 < xs.length; k += 2) {
      const i0 = Math.max(0, Math.ceil(xs[k] - 0.5));
      const i1 = Math.min(width - 1, Math.ceil(xs[k + 1] - 0.5) - 1);
      if (i0 <= i1) cb(j, i0, i1);
    }
  }
}

// Corrected phases from the measured ones (Uint8Array, 255 = no data) and a session.
// Returns { phases, regionPixels } where regionPixels[k] counts the pixels region k wrote.
export function applySession(measured, width, height, session) {
  const out = measured.slice();
  const opts = session.options || {};
  const includeUnindexed = !!opts.include_unindexed;
  const eligible = (v) => v !== MISSING && (includeUnindexed || v !== 0);
  const un = opts.unannotated;
  if (un !== null && un !== undefined) {
    for (let i = 0; i < out.length; i++) if (eligible(measured[i])) out[i] = un;
  }
  const regionPixels = [];
  for (const region of session.regions) {
    let count = 0;
    const phase = region.phase;
    if (phase !== null && phase !== undefined) {
      const restore = phase === MEASURED;
      polygonSpans(region.points, width, height, (j, i0, i1) => {
        const row = j * width;
        for (let i = row + i0; i <= row + i1; i++) {
          const v = measured[i];
          if (v !== MISSING && (includeUnindexed || v !== 0)) {
            out[i] = restore ? v : phase;
            count++;
          }
        }
      });
    }
    regionPixels.push(count);
  }
  return { phases: out, regionPixels };
}

// h = sum(v_i * 31^(n-1-i)) mod 2^32, identical to regions.phase_hash.
export function phaseHash(phases) {
  let h = 0;
  for (let i = 0; i < phases.length; i++) h = (Math.imul(h, 31) + phases[i]) >>> 0;
  return h;
}

export function pointInPolygon(x, y, points) {
  let inside = false;
  for (let k = 0, m = points.length - 1; k < points.length; m = k++) {
    const [a, b] = points[k];
    const [c, d] = points[m];
    if ((b <= y) !== (d <= y) && x < a + (y - b) * (c - a) / (d - b)) inside = !inside;
  }
  return inside;
}

export function polygonArea(points) {
  let s = 0;
  for (let k = 0, m = points.length - 1; k < points.length; m = k++) s += (points[m][0] + points[k][0]) * (points[m][1] - points[k][1]);
  return Math.abs(s) / 2;
}

// Distance from p to segment ab, and the parameter t of the closest point.
export function segmentDistance(p, a, b) {
  const dx = b[0] - a[0], dy = b[1] - a[1];
  const len2 = dx * dx + dy * dy;
  let t = len2 ? ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / len2 : 0;
  t = Math.max(0, Math.min(1, t));
  const x = a[0] + t * dx, y = a[1] + t * dy;
  return { d: Math.hypot(p[0] - x, p[1] - y), t, x, y };
}

// Ramer-Douglas-Peucker simplification of an open path.
export function simplify(points, tolerance) {
  if (points.length < 3) return points.slice();
  const keep = new Uint8Array(points.length);
  keep[0] = keep[points.length - 1] = 1;
  const stack = [[0, points.length - 1]];
  while (stack.length) {
    const [s, e] = stack.pop();
    let best = -1, bestD = tolerance;
    for (let k = s + 1; k < e; k++) {
      const { d } = segmentDistance(points[k], points[s], points[e]);
      if (d > bestD) { bestD = d; best = k; }
    }
    if (best >= 0) {
      keep[best] = 1;
      stack.push([s, best], [best, e]);
    }
  }
  return points.filter((_, k) => keep[k]);
}
