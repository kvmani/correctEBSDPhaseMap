"""Simulated two-phase FCC EBSD map, written as an Oxford-style .ctf file.

The microstructure is a Voronoi grain structure. Some grains belong to a second FCC phase
whose lattice parameter differs by under 1 %, so EBSD cannot tell the two apart: the
"measured" phase of every indexed point is a coin toss biased per grain, exactly the
problem this tool fixes. Grain boundaries, a few random points and a surface-contamination
patch are not indexed (phase 0). Band contrast is lower at boundaries and slightly higher
in the second phase, as a faint visual clue.

The ground truth is returned too, both as a per-pixel phase grid and as exact Voronoi-cell
polygons, so tests can check that a correct annotation reproduces it.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

PHASE_LINES = [
    "3.590;3.590;3.590\t90.000;90.000;90.000\tAustenite\t11\t225\t\t\tSimulated matrix",
    "3.620;3.620;3.620\t90.000;90.000;90.000\tCu-rich FCC\t11\t225\t\t\tSimulated second phase",
]


@dataclass
class DemoMap:
    ctf_bytes: bytes
    truth: np.ndarray  # (h, w) true phase (1 or 2) for every pixel, indexed or not
    measured: np.ndarray  # (h, w) phase written in the file (0 = not indexed)
    grain_id: np.ndarray  # (h, w)
    grain_phase: np.ndarray  # true phase of each grain
    grain_polygons: list[list[list[float]]]  # Voronoi cell of each grain, image pixel coordinates
    width: int
    height: int


def _clip(poly: list[tuple[float, float]], a: np.ndarray, c: float) -> list[tuple[float, float]]:
    """Keep the part of a convex polygon with a . p <= c (Sutherland-Hodgman)."""
    out: list[tuple[float, float]] = []
    n = len(poly)
    for k in range(n):
        p, q = poly[k], poly[(k + 1) % n]
        fp, fq = a[0] * p[0] + a[1] * p[1] - c, a[0] * q[0] + a[1] * q[1] - c
        if fp <= 0:
            out.append(p)
        if (fp < 0 < fq) or (fq < 0 < fp):
            t = fp / (fp - fq)
            out.append((p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])))
    return out


def voronoi_cells(seeds: np.ndarray, width: int, height: int) -> list[list[list[float]]]:
    box = [(0.0, 0.0), (float(width), 0.0), (float(width), float(height)), (0.0, float(height))]
    cells = []
    for k, s in enumerate(seeds):
        poly = box
        for m, t in enumerate(seeds):
            if m == k:
                continue
            a = t - s  # closer to s than t  <=>  a . p <= (|t|^2 - |s|^2) / 2
            poly = _clip(poly, a, (t @ t - s @ s) / 2.0)
            if not poly:
                break
        cells.append([[float(x), float(y)] for x, y in poly])
    return cells


def _smooth_noise(rng: np.random.Generator, h: int, w: int, cell: int) -> np.ndarray:
    gh, gw = h // cell + 2, w // cell + 2
    g = rng.random((gh, gw))
    yy, xx = np.mgrid[0:h, 0:w] / cell
    y0, x0 = yy.astype(int), xx.astype(int)
    fy, fx = yy - y0, xx - x0
    fy, fx = fy * fy * (3 - 2 * fy), fx * fx * (3 - 2 * fx)
    top = g[y0, x0] * (1 - fx) + g[y0, x0 + 1] * fx
    bot = g[y0 + 1, x0] * (1 - fx) + g[y0 + 1, x0 + 1] * fx
    return top * (1 - fy) + bot * fy


def make_demo(width: int = 240, height: int = 180, grains: int = 110, step: float = 0.5,
              seed: int = 7) -> DemoMap:
    rng = np.random.default_rng(seed)
    seeds = np.column_stack([rng.uniform(0, width, grains), rng.uniform(0, height, grains)])

    # Grain of every pixel = nearest seed to the pixel centre (same rule as the polygons).
    yy, xx = np.mgrid[0:height, 0:width]
    cx, cy = (xx + 0.5).ravel(), (yy + 0.5).ravel()
    gid = np.empty(cx.size, dtype=np.int64)
    chunk = max(1, 4_000_000 // grains)
    for s in range(0, cx.size, chunk):
        d = (cx[s:s + chunk, None] - seeds[None, :, 0]) ** 2 + (cy[s:s + chunk, None] - seeds[None, :, 1]) ** 2
        gid[s:s + chunk] = np.argmin(d, axis=1)
    gid = gid.reshape(height, width)

    # Second-phase colonies: grains whose seed falls in a smooth-noise blob.
    blob = _smooth_noise(rng, height, width, 60)
    sx = np.clip(seeds[:, 0].astype(int), 0, width - 1)
    sy = np.clip(seeds[:, 1].astype(int), 0, height - 1)
    grain_phase = np.where(blob[sy, sx] > 0.58, 2, 1).astype(np.uint8)
    if not (grain_phase == 2).any():
        grain_phase[0] = 2
    truth = grain_phase[gid]

    # Orientations: one per grain, plus a small per-pixel scatter.
    e1 = rng.uniform(0, 360, grains)
    e2 = np.degrees(np.arccos(rng.uniform(-1, 1, grains)))
    e3 = rng.uniform(0, 360, grains)
    scatter = rng.normal(0, 0.4, (3, height, width))
    eul1 = np.mod(e1[gid] + scatter[0], 360)
    eul2 = np.clip(e2[gid] + scatter[1], 0, 180)
    eul3 = np.mod(e3[gid] + scatter[2], 360)

    # Measured phase: indistinguishable FCC phases, so each point is a biased coin toss.
    p_correct = rng.uniform(0.35, 0.8, grains)[gid]
    patchy = _smooth_noise(rng, height, width, 6)
    correct = rng.random((height, width)) < np.clip(p_correct + 0.5 * (patchy - 0.5), 0.05, 0.95)
    measured = np.where(correct, truth, 3 - truth).astype(np.uint8)

    # Not indexed: grain boundaries (often), random points and a contamination patch.
    boundary = np.zeros((height, width), bool)
    boundary[:, 1:] |= gid[:, 1:] != gid[:, :-1]
    boundary[:, :-1] |= gid[:, 1:] != gid[:, :-1]
    boundary[1:, :] |= gid[1:, :] != gid[:-1, :]
    boundary[:-1, :] |= gid[1:, :] != gid[:-1, :]
    blob2 = _smooth_noise(rng, height, width, 25)
    unindexed = (boundary & (rng.random((height, width)) < 0.45)) | (rng.random((height, width)) < 0.02)
    unindexed |= blob2 > 0.9
    measured[unindexed] = 0

    # Pattern quality.
    grain_bc = rng.uniform(110, 170, grains)
    bc = grain_bc[gid] + np.where(truth == 2, 14, 0) + rng.normal(0, 6, (height, width))
    bc -= np.where(boundary, 45, 0)
    bc[unindexed] -= 25
    bc = np.clip(np.rint(bc), 5, 255).astype(int)
    bs = np.clip(np.rint(bc * 1.05 + rng.normal(0, 5, (height, width))), 5, 255).astype(int)
    mad = np.clip(rng.normal(0.45, 0.12, (height, width)) + np.where(boundary, 0.3, 0), 0.08, 1.8)
    bands = np.clip(rng.integers(6, 11, (height, width)) - boundary * 2, 3, 12)
    error = np.zeros((height, width), int)

    eul1[unindexed] = eul2[unindexed] = eul3[unindexed] = 0
    mad[unindexed] = 0
    bands[unindexed] = 0
    error[unindexed] = rng.choice([3, 4, 6], size=int(unindexed.sum()))

    header = [
        "Channel Text File",
        "Prj\tsimulated_two_fcc.cpr",
        "Author\t[Unknown]",
        "JobMode\tGrid",
        f"XCells\t{width}",
        f"YCells\t{height}",
        f"XStep\t{step:.4f}",
        f"YStep\t{step:.4f}",
        "AcqE1\t0.0000",
        "AcqE2\t0.0000",
        "AcqE3\t0.0000",
        "Euler angles refer to Sample Coordinate system (CS0)!\tMag\t2000.0000\tCoverage\t100\tDevice\t0"
        "\tKV\t20.0000\tTiltAngle\t70.0000\tTiltAxis\t0\tDetectorOrientationE1\t0.0000"
        "\tDetectorOrientationE2\t0.0000\tDetectorOrientationE3\t0.0000\tWorkingDistance\t15.0000"
        "\tInsertionDistance\t185.0000",
        f"Phases\t{len(PHASE_LINES)}",
        *PHASE_LINES,
        "Phase\tX\tY\tBands\tError\tEuler1\tEuler2\tEuler3\tMAD\tBC\tBS",
    ]
    rows = []
    for j in range(height):
        for i in range(width):
            rows.append(
                f"{measured[j, i]}\t{i * step:.4f}\t{j * step:.4f}\t{bands[j, i]}\t{error[j, i]}\t"
                f"{eul1[j, i]:.4f}\t{eul2[j, i]:.4f}\t{eul3[j, i]:.4f}\t{mad[j, i]:.4f}\t{bc[j, i]}\t{bs[j, i]}"
            )
    text = "\r\n".join(header + rows) + "\r\n"
    return DemoMap(
        ctf_bytes=text.encode("latin-1"),
        truth=truth.astype(np.uint8),
        measured=measured,
        grain_id=gid,
        grain_phase=grain_phase,
        grain_polygons=voronoi_cells(seeds, width, height),
        width=width,
        height=height,
    )


def truth_session(demo: DemoMap, name: str = "simulated_two_fcc.ctf") -> dict:
    """A session that assigns every Voronoi grain to its true phase."""
    return {
        "format": "ebsd-phasefix-session",
        "version": 1,
        "ctf": {"name": name, "width": demo.width, "height": demo.height},
        "options": {"unannotated": None, "include_unindexed": False},
        "regions": [
            {"id": f"g{k}", "name": f"Grain {k}", "phase": int(demo.grain_phase[k]), "points": poly}
            for k, poly in enumerate(demo.grain_polygons)
        ],
    }


def simulated_eds(demo: DemoMap, seed: int = 11) -> np.ndarray:
    """A noisy, slightly blurred Cu EDS map (uint8) of the same area: bright = Cu-rich phase."""
    rng = np.random.default_rng(seed)
    signal = np.where(demo.truth == 2, 150.0, 70.0)
    # Interaction-volume blur: a few passes of a 3 x 3 box filter.
    for _ in range(2):
        p = np.pad(signal, 1, mode="edge")
        signal = sum(p[dy:dy + demo.height, dx:dx + demo.width] for dy in range(3) for dx in range(3)) / 9.0
    counts = rng.poisson(signal / 6.0) * 6.0  # counting noise
    return np.clip(counts, 0, 255).astype(np.uint8)


def write_demo(path: str | Path, **kwargs) -> DemoMap:
    """Write the simulated map, plus ``<stem>_truth.png`` (true phase, grey 100 / 200) and
    ``<stem>_eds_Cu.png`` (a simulated EDS map to load as a reference image)."""
    demo = make_demo(**kwargs)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(demo.ctf_bytes)
    try:
        from PIL import Image

        Image.fromarray((demo.truth * 100).astype(np.uint8)).save(path.with_name(path.stem + "_truth.png"))
        Image.fromarray(simulated_eds(demo)).save(path.with_name(path.stem + "_eds_Cu.png"))
    except ImportError:  # pragma: no cover
        pass
    return demo
