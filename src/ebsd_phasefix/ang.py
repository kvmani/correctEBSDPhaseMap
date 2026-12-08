"""Read EDAX/TSL OIM ``.ang`` files into the same ``CtfFile`` form as ``.ctf`` maps.

Writing is shared with ``.ctf`` (``CtfFile.write_bytes``): only the phase field of changed
rows is replaced, right-aligned in its column, so every other byte of the file is kept.

Layout read here::

    # Phase 1                      header lines start with '#'
    # MaterialName  	Silicon
    # Symmetry              43
    # LatticeConstants      5.431 5.431 5.431  90.000  90.000  90.000
    # GRID: SqrGrid
    # XSTEP: 0.500000   YSTEP / NCOLS_ODD / NCOLS_EVEN / NROWS
    phi1 PHI phi2 x y IQ CI Phase [SEM Fit [more]]   one row per point, Euler angles in radians

Phase ids are the header's ``# Phase N`` numbers. Phase 0 is read as "not indexed".
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import numpy as np

from .ctf import ENCODING, CtfError, CtfFile, PhaseInfo, build_map

# Column names: the first ten match the .ctf names where the meaning is the same.
BASE_COLUMNS = ["Euler1", "Euler2", "Euler3", "X", "Y", "IQ", "CI", "Phase", "SEM", "Fit"]
_PHASE = re.compile(r"^#\s*Phase\s+(\d+)\s*$")
_KEYVAL = re.compile(r"^#\s*([A-Za-z_][\w-]*)\s*:?\s*(.*?)\s*$")


def looks_like_ang(raw: bytes) -> bool:
    head = raw[:4096].decode(ENCODING).lstrip()
    return head.startswith("#")


def read_ang(source: str | Path | bytes, name: str | None = None) -> CtfFile:
    """Parse an ``.ang`` file from a path or from its bytes."""
    if isinstance(source, (str, Path)):
        path = Path(source)
        raw = path.read_bytes()
        name = name or path.name
    else:
        raw = bytes(source)
        name = name or "map.ang"
    sha = hashlib.sha256(raw).hexdigest()
    lines = raw.decode(ENCODING).splitlines(keepends=True)
    if not lines or not lines[0].lstrip().startswith("#"):
        raise CtfError("Not an .ang file: the header lines should start with '#'.")

    header: dict[str, str] = {}
    phases: dict[int, PhaseInfo] = {}
    current: PhaseInfo | None = None
    data_start = len(lines)
    for i, line in enumerate(lines):
        text = line.rstrip("\r\n")
        if not text.lstrip().startswith("#"):
            if text.strip():
                data_start = i
                break
            continue
        m = _PHASE.match(text.strip())
        if m:
            pid = int(m.group(1))
            if pid in phases:
                raise CtfError(f"The header defines phase {pid} twice.")
            current = phases[pid] = PhaseInfo(id=pid, name=f"Phase {pid}", raw=line)
            continue
        m = _KEYVAL.match(text.strip())
        if not m:
            continue
        key, value = m.group(1), m.group(2)
        if current is not None and key in ("MaterialName", "Formula", "Info", "Symmetry", "LatticeConstants",
                                           "NumberFamilies", "hklFamilies", "ElasticConstants", "Categories1",
                                           "Categories"):
            if key == "MaterialName" and value:
                current.name = value
            elif key == "Symmetry":
                current.laue_group = f"TSL {value}"
            elif key == "LatticeConstants":
                nums = value.split()
                current.lattice = ";".join(nums[:3])
                current.angles = ";".join(nums[3:6])
            continue
        if key.isupper() or key in ("TEM_PIXperUM", "x-star", "y-star", "z-star", "WorkingDistance"):
            current = None  # the phase blocks are over
            header.setdefault(key, value)

    if data_start == len(lines):
        raise CtfError("The file has no data rows.")
    grid = header.get("GRID", "SqrGrid")
    if grid.lower() != "sqrgrid":
        raise CtfError(f"The map was measured on a '{grid}' grid; only square grids (SqrGrid) are supported.")
    if not phases:
        raise CtfError("The header defines no phases ('# Phase N' blocks).")
    if len(phases) > 254 or max(phases) > 254:
        raise CtfError("More than 254 phases are not supported.")

    first = lines[data_start].split()
    if len(first) < 8:
        raise CtfError(f"Line {data_start + 1} has {len(first)} fields; an .ang row needs at least 8 "
                       "(phi1 PHI phi2 x y IQ CI Phase).")
    columns = BASE_COLUMNS[: len(first)] + [f"Col{k + 1}" for k in range(len(BASE_COLUMNS), len(first))]

    def number(key: str) -> float | None:
        try:
            return float(header[key])
        except (KeyError, ValueError):
            return None

    ncols, nrows = header.get("NCOLS_ODD"), header.get("NROWS")
    ctf = build_map(name, sha, lines, header, sorted(phases.values(), key=lambda p: p.id), columns, data_start,
                    header_steps=(number("XSTEP"), number("YSTEP")), header_size=(ncols, nrows),
                    skip_prefix="#", fmt="ang", euler_unit="rad")
    phase = ctf.column("Phase")
    zero = phase == 0
    if zero.any():
        if len(phases) == 1:
            raise CtfError("This single-phase .ang file uses phase 0, which OIM also writes for the one "
                           "defined phase; it is not clear which points are indexed. Nothing to correct here.")
        ci = ctf.column("CI")
        if ci is not None and np.any(ci[zero] > 0):
            ctf.warnings.append(f"{int(np.count_nonzero(ci[zero] > 0))} points with phase 0 have a positive "
                                "confidence index; this tool treats phase 0 as not indexed.")
    return ctf
