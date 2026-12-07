"""Correction sessions: user-drawn polygons, each assigned to a phase, applied to a map.

A pixel (i, j) covers the square [i, i+1] x [j, j+1] in image coordinates. It belongs to a
polygon when its centre (i + 0.5, j + 0.5) lies inside the polygon by the even-odd rule.
The browser (``web/static/js/raster.js``) uses the identical scanline algorithm with the
same floating-point operations, so the preview and the exported file always agree; the
server additionally verifies that on every export.

Session JSON (version 1)::

    {
      "format": "ebsd-phasefix-session", "version": 1,
      "ctf": {"name": ..., "sha256": ..., "width": ..., "height": ...},
      "options": {"unannotated": null | <phase id>, "include_unindexed": false},
      "regions": [{"id": "r1", "name": "...", "phase": <id> | null | "measured",
                    "points": [[x, y], ...]}, ...]
    }

Regions are applied in list order, so a later region overrides an earlier one where they
overlap. ``phase`` is a phase id (0 = not indexed), ``null`` (unassigned: no effect) or
``"measured"`` (restore the measured phase, e.g. to cut a hole in a larger region).
Pixels outside every region keep the measured phase, or get ``options.unannotated`` if
that is a phase id. Non-indexed pixels (measured phase 0) are only changed when
``options.include_unindexed`` is true. Grid cells without a data row are never changed.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterator

import numpy as np

from .ctf import MISSING, CtfFile

SESSION_FORMAT = "ebsd-phasefix-session"
SESSION_VERSION = 1
MEASURED = "measured"


class SessionError(ValueError):
    """The session cannot be applied to this map."""


def polygon_spans(points, width: int, height: int) -> Iterator[tuple[int, int, int]]:
    """Yield (row, first column, last column) runs of pixels whose centres are inside."""
    pts = np.asarray(points, dtype=np.float64)
    if pts.ndim != 2 or pts.shape[0] < 3 or pts.shape[1] != 2:
        return
    x0, y0 = pts[:, 0], pts[:, 1]
    x1, y1 = np.roll(x0, -1), np.roll(y0, -1)
    ymin, ymax = float(y0.min()), float(y0.max())
    j_start = max(0, math.ceil(ymin - 0.5))
    j_end = min(height - 1, math.ceil(ymax - 0.5) - 1)
    for j in range(j_start, j_end + 1):
        yc = j + 0.5
        cross = (y0 <= yc) != (y1 <= yc)
        if not cross.any():
            continue
        a, b, c, d = x0[cross], y0[cross], x1[cross], y1[cross]
        xs = np.sort(a + (yc - b) * (c - a) / (d - b))
        for k in range(0, xs.size - 1, 2):
            i0 = max(0, math.ceil(xs[k] - 0.5))
            i1 = min(width - 1, math.ceil(xs[k + 1] - 0.5) - 1)
            if i0 <= i1:
                yield j, i0, i1


def polygon_mask(points, width: int, height: int) -> np.ndarray:
    mask = np.zeros((height, width), dtype=bool)
    for j, i0, i1 in polygon_spans(points, width, height):
        mask[j, i0 : i1 + 1] = True
    return mask


def validate_session(session: dict, ctf: CtfFile | None = None, *, check_sha: bool = False) -> dict:
    """Check a session's structure (and, given a map, its phases and size). Returns it."""
    if not isinstance(session, dict):
        raise SessionError("The session must be a JSON object.")
    if session.get("format", SESSION_FORMAT) != SESSION_FORMAT:
        raise SessionError("This is not an EBSD phase-correction session file.")
    if int(session.get("version", SESSION_VERSION)) > SESSION_VERSION:
        raise SessionError("The session was written by a newer version of this tool.")
    allowed = None if ctf is None else {0, *ctf.phase_ids}
    opts = session.get("options") or {}
    un = opts.get("unannotated")
    if un is not None and (not isinstance(un, int) or isinstance(un, bool) or (allowed and un not in allowed)):
        raise SessionError(f"options.unannotated = {un!r} is not a phase of this map.")
    regions = session.get("regions")
    if not isinstance(regions, list):
        raise SessionError("The session has no 'regions' list.")
    for n, r in enumerate(regions, 1):
        if not isinstance(r, dict):
            raise SessionError(f"Region {n} is not an object.")
        ph = r.get("phase")
        if ph is not None and ph != MEASURED:
            if not isinstance(ph, int) or isinstance(ph, bool) or (allowed is not None and ph not in allowed):
                raise SessionError(
                    f"Region {n} ({r.get('name', '')}) has phase {ph!r}, which this map does not define.")
        pts = r.get("points")
        if not isinstance(pts, list) or len(pts) < 3:
            raise SessionError(f"Region {n} needs at least three corners.")
        for p in pts:
            if (not isinstance(p, (list, tuple)) or len(p) != 2
                    or not all(isinstance(v, (int, float)) and math.isfinite(v) for v in p)):
                raise SessionError(f"Region {n} has an invalid corner {p!r}.")
    if ctf is not None:
        meta = session.get("ctf") or {}
        w, h = meta.get("width"), meta.get("height")
        if w is not None and h is not None and (w, h) != (ctf.width, ctf.height):
            raise SessionError(f"The session was drawn on a {w} x {h} map; this map is {ctf.width} x {ctf.height}.")
        if check_sha and meta.get("sha256") and meta["sha256"] != ctf.sha256:
            raise SessionError("The session was drawn on a different file (SHA-256 differs).")
    return session


def apply_session(measured: np.ndarray, session: dict,
                  on_region: Callable[[int, int], None] | None = None) -> np.ndarray:
    """Corrected phases for a measured (height, width) uint8 phase grid (255 = no data)."""
    measured = np.asarray(measured, dtype=np.uint8)
    h, w = measured.shape
    opts = session.get("options") or {}
    include_unindexed = bool(opts.get("include_unindexed", False))
    eligible = measured != MISSING
    if not include_unindexed:
        eligible &= measured != 0
    out = measured.copy()
    un = opts.get("unannotated")
    if un is not None:
        out[eligible] = un
    for n, region in enumerate(session.get("regions", [])):
        phase = region.get("phase")
        if phase is None:
            continue
        mask = polygon_mask(region["points"], w, h) & eligible
        out[mask] = measured[mask] if phase == MEASURED else phase
        if on_region:
            on_region(n, int(mask.sum()))
    return out


def phase_hash(phases: np.ndarray) -> int:
    """32-bit polynomial hash h = sum(v_i * 31^(n-1-i)) mod 2^32, as computed in the browser."""
    v = np.asarray(phases, dtype=np.uint64).reshape(-1)
    n = v.size
    if n == 0:
        return 0
    powers = np.full(n, 31, dtype=np.uint64)
    powers[-1] = 1
    powers = np.cumprod(powers[::-1])[::-1]  # 31^(n-1-i), wrapping mod 2^64
    with np.errstate(over="ignore"):
        return int(np.sum(v * powers, dtype=np.uint64) & np.uint64(0xFFFFFFFF))


def correct_ctf(ctf: CtfFile, session: dict, *, check_sha: bool = False) -> tuple[bytes, dict]:
    """Apply a session to a CTF file. Returns the new file bytes and a change report."""
    validate_session(session, ctf, check_sha=check_sha)
    measured = ctf.phase_grid()
    corrected = apply_session(measured, session)
    data, changed = ctf.write_bytes(corrected)
    valid = measured != MISSING
    transitions: dict[str, int] = {}
    diff = valid & (measured != corrected)
    if diff.any():
        pairs, counts = np.unique(np.stack([measured[diff], corrected[diff]], axis=1), axis=0, return_counts=True)
        for (a, b), c in zip(pairs.tolist(), counts.tolist(), strict=True):
            transitions[f"{a}->{b}"] = int(c)
    ids = [0, *ctf.phase_ids]
    report = {
        "source": ctf.name,
        "source_sha256": ctf.sha256,
        "rows_changed": changed,
        "transitions": transitions,
        "measured_counts": {str(p): int(np.count_nonzero(measured[valid] == p)) for p in ids},
        "corrected_counts": {str(p): int(np.count_nonzero(corrected[valid] == p)) for p in ids},
        "phase_hash": phase_hash(corrected),
    }
    return data, report
