"""The browser preview and the exported file must agree: run raster.js in Node and compare."""

import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from ebsd_phasefix.demo import truth_session
from ebsd_phasefix.regions import apply_session, phase_hash, polygon_spans

RASTER = Path(__file__).resolve().parents[1] / "src/ebsd_phasefix/web/static/js/raster.js"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")

RUNNER = """
import { readFileSync } from "node:fs";
const { polygonSpans, applySession, phaseHash } = await import(process.argv[2]);
const job = JSON.parse(readFileSync(0, "utf8"));
const out = { spans: [], corrected: null, hash: null, regionPixels: null };
for (const poly of job.polygons) {
  const s = [];
  polygonSpans(poly, job.width, job.height, (j, a, b) => s.push([j, a, b]));
  out.spans.push(s);
}
if (job.measured) {
  const m = Uint8Array.from(job.measured);
  const r = applySession(m, job.width, job.height, job.session);
  out.corrected = Array.from(r.phases);
  out.hash = phaseHash(r.phases);
  out.regionPixels = r.regionPixels;
}
process.stdout.write(JSON.stringify(out));
"""


def run_js(tmp_path, job):
    runner = tmp_path / "runner.mjs"
    runner.write_text(RUNNER)
    res = subprocess.run([NODE, str(runner), RASTER.as_uri()], input=json.dumps(job), capture_output=True,
                         text=True, check=True)
    return json.loads(res.stdout)


def test_random_polygon_spans_identical(tmp_path):
    rng = np.random.default_rng(42)
    polygons = []
    for _ in range(300):
        n = int(rng.integers(3, 25))
        pts = rng.uniform(-20, 140, (n, 2))
        if rng.random() < 0.3:
            pts = np.round(pts * 2) / 2  # corners exactly on pixel edges and centres
        elif rng.random() < 0.3:
            pts = np.round(pts, 3)  # as the editor stores them
        polygons.append(pts.tolist())
    js = run_js(tmp_path, {"width": 120, "height": 90, "polygons": polygons})
    for poly, spans in zip(polygons, js["spans"], strict=True):
        assert [list(s) for s in polygon_spans(poly, 120, 90)] == spans


def test_session_result_and_hash_identical(tmp_path, demo):
    s = truth_session(demo)
    rng = np.random.default_rng(5)
    # Add overlapping, restoring, unassigned and not-indexed regions on top.
    for k, ph in enumerate([1, "measured", None, 0, 2]):
        c = rng.uniform(20, 200, 2)
        pts = (c + rng.uniform(-30, 30, (7, 2))).round(3).tolist()
        s["regions"].append({"id": f"x{k}", "name": f"X{k}", "phase": ph, "points": pts})
    for opts in ({"unannotated": None, "include_unindexed": False}, {"unannotated": 2, "include_unindexed": True}):
        s["options"] = opts
        py = apply_session(demo.measured, s)
        js = run_js(tmp_path, {"width": demo.width, "height": demo.height, "polygons": [],
                               "measured": demo.measured.ravel().tolist(), "session": s})
        np.testing.assert_array_equal(np.array(js["corrected"], np.uint8).reshape(py.shape), py)
        assert js["hash"] == phase_hash(py)
        expected = {}
        apply_session(demo.measured, s, on_region=expected.__setitem__)
        assert [expected.get(n, 0) for n in range(len(s["regions"]))] == js["regionPixels"]
