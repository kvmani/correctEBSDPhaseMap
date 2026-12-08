"""Read and rewrite Oxford Instruments / HKL Channel 5 ``.ctf`` files.

``CtfFile`` is also the in-memory form of an EDAX/TSL ``.ang`` map (see ``ang.py``): both
formats share the grid mapping, the checks and the writer defined here.

The reader keeps the original file text line by line. The writer changes nothing but the
``Phase`` field of the data rows whose phase actually changes: header, column order,
separators, number formatting, line endings and every other field stay byte-for-byte as
the acquisition software wrote them. Rewriting a file with unchanged phases reproduces it
exactly.

Bytes are decoded as Latin-1, which maps every byte to one character and back, so files
with non-ASCII project names or comments survive unchanged.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

ENCODING = "latin-1"
MISSING = 255  # phase value used in arrays for grid cells with no data row
_TOKEN = re.compile(r"\S+")


class CtfError(ValueError):
    """The file is not a CTF file this tool can read faithfully."""


@dataclass
class PhaseInfo:
    id: int
    name: str
    lattice: str = ""
    angles: str = ""
    laue_group: str = ""
    space_group: str = ""
    raw: str = ""

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "lattice": self.lattice,
            "angles": self.angles,
            "laue_group": self.laue_group,
            "space_group": self.space_group,
        }


@dataclass
class CtfFile:
    name: str
    sha256: str
    lines: list[str]  # Latin-1 text, each line with its own line ending
    header: dict[str, str]
    phases: list[PhaseInfo]
    columns: list[str]
    data_line_index: np.ndarray  # line number of each data row
    values: np.ndarray  # (rows, columns) float64
    width: int
    height: int
    xstep: float
    ystep: float
    row_pixel: np.ndarray  # flat pixel index (y * width + x) of each data row
    pixel_row: np.ndarray  # data row of each pixel, -1 where the grid has no row
    warnings: list[str] = field(default_factory=list)
    format: str = "ctf"  # "ctf" or "ang"
    euler_unit: str = "deg"  # "deg" (.ctf) or "rad" (.ang)

    @property
    def extension(self) -> str:
        return "." + self.format

    def euler_degrees(self) -> list[np.ndarray] | None:
        """Euler1..3 on the grid, in degrees whatever the file stores; None without Euler columns."""
        e = [self.grid(n) for n in ("Euler1", "Euler2", "Euler3")]
        if any(x is None for x in e):
            return None
        return [np.degrees(x) for x in e] if self.euler_unit == "rad" else e

    # ------------------------------------------------------------------ properties
    @property
    def phase_column(self) -> int:
        return self.columns.index("Phase")

    @property
    def n_rows(self) -> int:
        return int(self.values.shape[0])

    @property
    def phase_ids(self) -> list[int]:
        return [p.id for p in self.phases]

    def column(self, name: str) -> np.ndarray | None:
        """Per-row values of a column, or None if the file has no such column."""
        if name not in self.columns:
            return None
        return self.values[:, self.columns.index(name)]

    def grid(self, name: str, fill: float = np.nan) -> np.ndarray | None:
        """A column laid out on the (height, width) grid; cells without a row get ``fill``."""
        col = self.column(name)
        if col is None:
            return None
        out = np.full(self.width * self.height, fill, dtype=np.float64)
        out[self.row_pixel] = col
        return out.reshape(self.height, self.width)

    def phase_grid(self) -> np.ndarray:
        """Measured phase per pixel as uint8; ``MISSING`` (255) where the grid has no row."""
        out = np.full(self.width * self.height, MISSING, dtype=np.uint8)
        out[self.row_pixel] = self.column("Phase").astype(np.uint8)
        return out.reshape(self.height, self.width)

    def valid_grid(self) -> np.ndarray:
        return (self.pixel_row >= 0).reshape(self.height, self.width)

    def summary(self) -> dict:
        return {
            "name": self.name,
            "sha256": self.sha256,
            "width": self.width,
            "height": self.height,
            "xstep": self.xstep,
            "ystep": self.ystep,
            "rows": self.n_rows,
            "format": self.format,
            "missing_pixels": int(self.width * self.height - self.n_rows),
            "columns": self.columns,
            "phases": [p.to_dict() for p in self.phases],
            "header": self.header,
            "warnings": self.warnings,
        }

    def row_text(self, row: int) -> dict[str, str]:
        """The raw text fields of one data row, keyed by column name."""
        line = self.lines[int(self.data_line_index[row])]
        tokens = _TOKEN.findall(line)
        return dict(zip(self.columns, tokens, strict=False))

    # ------------------------------------------------------------------ writing
    def write_bytes(self, phase_per_pixel: np.ndarray) -> tuple[bytes, int]:
        """The file with the Phase field of each data row set from ``phase_per_pixel``.

        ``phase_per_pixel`` is a (height, width) or flat array of phase ids. Only rows whose
        phase differs from the measured one are touched. Returns the bytes and the number
        of rows changed.
        """
        flat = np.asarray(phase_per_pixel).reshape(-1)
        if flat.size != self.width * self.height:
            raise ValueError(f"Expected {self.width * self.height} pixels, got {flat.size}.")
        new = flat[self.row_pixel].astype(np.int64)
        old = self.column("Phase").astype(np.int64)
        allowed = set(self.phase_ids) | {0}
        bad = set(np.unique(new).tolist()) - allowed
        if bad:
            raise ValueError(f"Phase ids {sorted(bad)} are not defined in the file header.")
        changed = np.nonzero(new != old)[0]
        lines = list(self.lines)
        col = self.phase_column
        replace = _replace_aligned if self.format == "ang" else _replace_token
        for row in changed:
            li = int(self.data_line_index[row])
            lines[li] = replace(lines[li], col, str(int(new[row])))
        return "".join(lines).encode(ENCODING), int(changed.size)

    def write(self, path: str | Path, phase_per_pixel: np.ndarray) -> int:
        data, changed = self.write_bytes(phase_per_pixel)
        Path(path).write_bytes(data)
        return changed


def _replace_token(line: str, index: int, value: str) -> str:
    for k, m in enumerate(_TOKEN.finditer(line)):
        if k == index:
            return line[: m.start()] + value + line[m.end() :]
    raise CtfError(f"Data line has no field {index + 1}: {line!r}")


def _replace_aligned(line: str, index: int, value: str) -> str:
    """Replace a right-aligned field of a space-padded line, keeping every other column in place.

    A shorter value is padded on the left; a longer one takes the spaces before it, keeping
    at least one. If there is no room the line cannot be rewritten faithfully, so we refuse.
    """
    for k, m in enumerate(_TOKEN.finditer(line)):
        if k == index:
            start, end = m.start(), m.end()
            extra = len(value) - (end - start)
            if extra <= 0:
                return line[:start] + " " * -extra + value + line[end:]
            gap = len(line[:start]) - len(line[:start].rstrip(" "))
            keep = 1 if k > 0 else 0  # a separating space before every field but the first
            if gap - extra < keep:
                raise CtfError(f"Phase id {value} does not fit in its column without moving other fields.")
            return line[: start - extra] + value + line[end:]
    raise CtfError(f"Data line has no field {index + 1}: {line!r}")


def _float(header: dict[str, str], key: str) -> float | None:
    try:
        return float(header[key])
    except (KeyError, ValueError):
        return None


def read_ctf(source: str | Path | bytes, name: str | None = None) -> CtfFile:
    """Parse a CTF file from a path or from its bytes."""
    if isinstance(source, (str, Path)):
        path = Path(source)
        raw = path.read_bytes()
        name = name or path.name
    else:
        raw = bytes(source)
        name = name or "map.ctf"
    sha = hashlib.sha256(raw).hexdigest()
    text = raw.decode(ENCODING)
    lines = text.splitlines(keepends=True)
    if not lines or not lines[0].strip().lower().startswith("channel text file"):
        raise CtfError("Not a CTF file: the first line should read 'Channel Text File'.")

    header: dict[str, str] = {}
    phases: list[PhaseInfo] = []
    columns: list[str] | None = None
    data_start = None
    i = 1
    while i < len(lines):
        stripped = lines[i].rstrip("\r\n")
        tokens = stripped.split("\t")
        key = tokens[0].strip()
        words = stripped.split()
        if words and words[0] == "Phase" and len(words) > 3 and "X" in words:
            columns = words
            data_start = i + 1
            break
        if key == "Phases":
            try:
                n = int(tokens[1])
            except (IndexError, ValueError) as exc:
                raise CtfError(f"Unreadable 'Phases' line: {stripped!r}") from exc
            header["Phases"] = str(n)
            for k in range(n):
                i += 1
                if i >= len(lines):
                    raise CtfError("The file ends inside the phase table.")
                p = lines[i].rstrip("\r\n").split("\t")
                phases.append(
                    PhaseInfo(
                        id=k + 1,
                        name=p[2].strip() if len(p) > 2 else f"Phase {k + 1}",
                        lattice=p[0].strip() if p else "",
                        angles=p[1].strip() if len(p) > 1 else "",
                        laue_group=p[3].strip() if len(p) > 3 else "",
                        space_group=p[4].strip() if len(p) > 4 else "",
                        raw=lines[i],
                    )
                )
        elif key and len(tokens) > 1 and key not in header:
            header[key] = tokens[1].strip()
        i += 1
    if columns is None or data_start is None:
        raise CtfError("No data column header ('Phase  X  Y ...') was found.")
    for needed in ("Phase", "X", "Y"):
        if needed not in columns:
            raise CtfError(f"The data has no '{needed}' column.")

    return build_map(name, sha, lines, header, phases, columns, data_start,
                     header_steps=(_float(header, "XStep"), _float(header, "YStep")),
                     header_size=(header.get("XCells"), header.get("YCells")))


def build_map(name: str, sha: str, lines: list[str], header: dict[str, str], phases: list[PhaseInfo],
              columns: list[str], data_start: int, *, header_steps: tuple[float | None, float | None],
              header_size: tuple[str | None, str | None], skip_prefix: str | None = None,
              fmt: str = "ctf", euler_unit: str = "deg") -> CtfFile:
    """Parse the data rows (from line ``data_start``) and lay them out on the square grid.

    Shared by the ``.ctf`` and ``.ang`` readers, so both refuse the same unfaithful inputs.
    Lines starting with ``skip_prefix`` (comments) are not data.
    """
    data_idx = [k for k in range(data_start, len(lines))
                if lines[k].strip() and not (skip_prefix and lines[k].lstrip().startswith(skip_prefix))]
    ncol = len(columns)
    block = "".join(lines[k] for k in data_idx)
    try:
        values = np.fromstring(block, sep=" ") if block else np.zeros(0)
    except ValueError:
        values = np.zeros(0)
    if values.size != len(data_idx) * ncol:
        # Find the first malformed row for a useful message.
        for k in data_idx:
            toks = _TOKEN.findall(lines[k])
            if len(toks) != ncol:
                raise CtfError(f"Line {k + 1} has {len(toks)} fields, expected {ncol}: {lines[k].strip()!r}")
            try:
                [float(t) for t in toks]
            except ValueError as exc:
                raise CtfError(f"Line {k + 1} has a non-numeric field: {lines[k].strip()!r}") from exc
        raise CtfError("The data block could not be parsed as numbers.")
    values = values.reshape(len(data_idx), ncol)
    if not len(data_idx):
        raise CtfError("The file has no data rows.")

    warnings: list[str] = []
    phase_col = values[:, columns.index("Phase")]
    if np.any(phase_col != np.round(phase_col)) or phase_col.min() < 0:
        raise CtfError("The Phase column holds values that are not non-negative integers.")
    known = {p.id for p in phases} | {0}
    unknown = sorted(set(np.unique(phase_col).astype(int).tolist()) - known)
    if unknown:
        raise CtfError(f"Data rows use phase ids {unknown} that the header does not define.")
    if len(phases) > 254:
        raise CtfError("More than 254 phases are not supported.")

    xs, ys = values[:, columns.index("X")], values[:, columns.index("Y")]
    xstep = header_steps[0] or _infer_step(xs)
    ystep = header_steps[1] or _infer_step(ys)
    if not xstep or not ystep or xstep <= 0 or ystep <= 0:
        raise CtfError("The step size could not be determined from the header or the coordinates.")
    ix = np.rint((xs - xs.min()) / xstep).astype(np.int64)
    iy = np.rint((ys - ys.min()) / ystep).astype(np.int64)
    if np.max(np.abs((xs - xs.min()) / xstep - ix)) > 0.05 or np.max(np.abs((ys - ys.min()) / ystep - iy)) > 0.05:
        raise CtfError("Point coordinates are not on a square grid with the header's step size "
                       "(hexagonal grids are not supported).")
    width = int(ix.max()) + 1
    height = int(iy.max()) + 1
    xcells, ycells = header_size
    try:
        if xcells and int(xcells) >= width:
            width = int(xcells)
        if ycells and int(ycells) >= height:
            height = int(ycells)
    except ValueError:
        pass
    row_pixel = iy * width + ix
    pixel_row = np.full(width * height, -1, dtype=np.int64)
    pixel_row[row_pixel] = np.arange(row_pixel.size)
    if np.count_nonzero(pixel_row >= 0) != row_pixel.size:
        raise CtfError("Several data rows have the same X, Y position.")
    if row_pixel.size != width * height:
        warnings.append(f"{width * height - row_pixel.size} grid cells have no data row; they are shown "
                        "as empty and are never written.")
    return CtfFile(
        name=name,
        sha256=sha,
        lines=lines,
        header=header,
        phases=phases,
        columns=columns,
        data_line_index=np.asarray(data_idx, dtype=np.int64),
        values=values,
        width=width,
        height=height,
        xstep=float(xstep),
        ystep=float(ystep),
        row_pixel=row_pixel,
        pixel_row=pixel_row,
        warnings=warnings,
        format=fmt,
        euler_unit=euler_unit,
    )


def _infer_step(coords: np.ndarray) -> float | None:
    u = np.unique(coords)
    if u.size < 2:
        return 1.0
    return float(np.min(np.diff(u)))
