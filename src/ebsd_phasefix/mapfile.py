"""Open an EBSD map file of any supported format (``.ctf`` or ``.ang``)."""

from __future__ import annotations

from pathlib import Path

from .ang import looks_like_ang, read_ang
from .ctf import ENCODING, CtfError, CtfFile, read_ctf

SUFFIXES = (".ctf", ".ang")


def read_map(source: str | Path | bytes, name: str | None = None) -> CtfFile:
    """Read a ``.ctf`` or ``.ang`` map, chosen by content (the first line), not by file name."""
    if isinstance(source, (str, Path)):
        path = Path(source)
        raw = path.read_bytes()
        name = name or path.name
    else:
        raw = bytes(source)
    head = raw[:64].decode(ENCODING).strip().lower()
    if head.startswith("channel text file"):
        return read_ctf(raw, name or "map.ctf")
    if looks_like_ang(raw):
        return read_ang(raw, name or "map.ang")
    raise CtfError("Not a map this tool can read: expected an Oxford .ctf file (first line "
                   "'Channel Text File') or an EDAX/TSL .ang file (header lines starting with '#').")
