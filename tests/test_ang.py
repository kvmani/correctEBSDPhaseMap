"""EDAX/TSL .ang input: same guarantees as .ctf (only the phase field changes, refuse rather than guess)."""

import numpy as np
import pytest

from ebsd_phasefix.ang import read_ang
from ebsd_phasefix.ctf import CtfError
from ebsd_phasefix.imaging import available_layers, render_layer
from ebsd_phasefix.mapfile import read_map
from ebsd_phasefix.regions import correct_ctf

from .conftest import ang_from_ctf


@pytest.fixture(scope="module")
def ang_bytes(demo):
    from ebsd_phasefix.ctf import read_ctf

    return ang_from_ctf(read_ctf(demo.ctf_bytes))


@pytest.fixture()
def ang(ang_bytes):
    return read_ang(ang_bytes, "simulated.ang")


def test_reads_the_same_map_as_the_ctf(ang, ctf, demo):
    assert ang.format == "ang" and ang.extension == ".ang" and ang.euler_unit == "rad"
    assert (ang.width, ang.height, ang.n_rows) == (ctf.width, ctf.height, ctf.n_rows)
    assert ang.xstep == ang.ystep == 0.5
    assert ang.columns[:10] == ["Euler1", "Euler2", "Euler3", "X", "Y", "IQ", "CI", "Phase", "SEM", "Fit"]
    assert ang.columns[10:] == ["Col11", "Col12", "Col13", "Col14"]
    # Phase blocks appear as 2 then 1 in the header; ids come from '# Phase N', not order.
    assert [(p.id, p.name) for p in ang.phases] == [(1, "Austenite"), (2, "Cu-rich FCC")]
    assert ang.phases[1].lattice == "3.620;3.620;3.620" and ang.phases[0].angles == "90.000;90.000;90.000"
    np.testing.assert_array_equal(ang.phase_grid(), demo.measured)
    assert not ang.warnings


def test_unchanged_write_is_byte_identical(ang, ang_bytes):
    data, changed = ang.write_bytes(ang.phase_grid())
    assert changed == 0 and data == ang_bytes


def test_correction_changes_only_the_phase_field_in_place(ang, ang_bytes, ctf, demo):
    from ebsd_phasefix.demo import truth_session

    session = truth_session(demo, "simulated.ang")
    data, report = correct_ctf(ang, session)
    _, report_ctf = correct_ctf(ctf, truth_session(demo, "simulated_two_fcc.ctf"))
    assert report["rows_changed"] == report_ctf["rows_changed"] > 1000
    assert report["transitions"] == report_ctf["transitions"]
    np.testing.assert_array_equal(read_ang(data).phase_grid(), read_map(ctf.write_bytes(
        np.where(demo.measured == 0, 0, demo.truth))[0]).phase_grid())
    old = ang_bytes.decode("latin-1").splitlines(keepends=True)
    new = data.decode("latin-1").splitlines(keepends=True)
    assert len(old) == len(new)
    diff = [(a, b) for a, b in zip(old, new, strict=True) if a != b]
    assert len(diff) == report["rows_changed"]
    for a, b in diff:
        assert len(a) == len(b)  # columns stay aligned
        fa, fb = a.split(), b.split()
        assert fa[:7] == fb[:7] and fa[8:] == fb[8:] and fa[7] != fb[7]
        assert a.endswith("\r\n") and b.endswith("\r\n")


def test_two_digit_phase_ids_take_the_padding_and_refuse_without_room():
    from ebsd_phasefix.ctf import _replace_aligned

    line = "  1.00000  0.50000      0.00000  176.0  1.000  1      0  0.326 \r\n"
    out = _replace_aligned(line, 5, "12")
    assert out == "  1.00000  0.50000      0.00000  176.0  1.000 12      0  0.326 \r\n"
    assert _replace_aligned(out, 5, "3") == line.replace("  1 ", "  3 ")
    with pytest.raises(CtfError, match="does not fit"):
        _replace_aligned("1.0 2.0 1 0\n", 2, "12")


def test_lf_endings_and_dispatch_by_content(ctf):
    raw = ang_from_ctf(ctf, newline="\n")
    m = read_map(raw, name="whatever.txt")
    assert m.format == "ang" and m.write_bytes(m.phase_grid())[0] == raw
    assert read_map(ctf.write_bytes(ctf.phase_grid())[0]).format == "ctf"
    with pytest.raises(CtfError, match="Not a map this tool can read"):
        read_map(b"\x89PNG\r\n\x1a\n....")


def test_short_rows_and_missing_cells(ctf):
    # 8-column rows (no SEM / Fit), and a file with one row removed.
    raw = ang_from_ctf(ctf).decode("latin-1").splitlines(keepends=True)
    head = [ln for ln in raw if ln.startswith("#")]
    data = [ln for ln in raw if not ln.startswith("#")]
    short = ["  ".join(ln.split()[:8]) + "\r\n" for ln in data]
    m = read_ang("".join(head + short).encode("latin-1"))
    assert m.columns == ["Euler1", "Euler2", "Euler3", "X", "Y", "IQ", "CI", "Phase"]
    assert set(available_layers(m)) == {"iq", "ci", "ipf", "euler"}
    gap = "".join(head + data[:100] + data[101:]).encode("latin-1")
    g = read_ang(gap)
    assert g.n_rows == ctf.n_rows - 1 and "1 grid cells have no data row" in g.warnings[0]


def _mutate(raw: bytes, old: str, new: str) -> bytes:
    s = raw.decode("latin-1")
    assert old in s
    return s.replace(old, new, 1).encode("latin-1")


@pytest.mark.parametrize("change, message", [
    (lambda r: _mutate(r, "# GRID: SqrGrid", "# GRID: HexGrid"), "only square grids"),
    (lambda r: _mutate(r, "# Phase 2\r\n", "# Phase 7\r\n"), "phase ids \\[2\\]"),
    (lambda r: _mutate(r, "# Phase 1\r\n", "# Phase 2\r\n"), "defines phase 2 twice"),
    (lambda r: _mutate(r, "  0.917  1  ", "  0.917  x  "), "non-numeric"),
    (lambda r: r.split(b"\r\n# GRID")[0] + b"\r\n", "no data rows"),
    (lambda r: b"  1.0 2.0 3.0\r\n", "header lines should start with '#'"),
])
def test_bad_files_are_refused_with_a_reason(ang_bytes, change, message):
    with pytest.raises(CtfError, match=message):
        read_ang(change(ang_bytes))


def test_single_phase_file_with_phase_zero_is_refused():
    raw = (b"# Phase 1\r\n# MaterialName  \tNickel\r\n# GRID: SqrGrid\r\n# XSTEP: 1.0\r\n# YSTEP: 1.0\r\n"
           b"  0.1 0.2 0.3  0.0 0.0  100.0  0.900  0  0  0.5\r\n"
           b"  0.1 0.2 0.3  1.0 0.0  100.0  0.900  0  0  0.5\r\n")
    with pytest.raises(CtfError, match="single-phase"):
        read_ang(raw)


def test_phase_zero_with_confidence_is_reported(ctf):
    raw = ang_from_ctf(ctf).decode("latin-1").replace(" -1.000  0 ", "  0.500  0 ", 1).encode("latin-1")
    assert any("positive confidence index" in w for w in read_ang(raw).warnings)


def test_ipf_from_radians_matches_ctf_degrees(ang, ctf):
    # radians are written with 5 decimals, so colours may differ by one level of 255
    diff = np.abs(render_layer(ang, "ipf").astype(int) - render_layer(ctf, "ipf").astype(int))
    assert diff.max() <= 1
    np.testing.assert_array_equal(render_layer(ang, "iq"), render_layer(ctf, "bc"))
    assert set(available_layers(ang)) == {"iq", "ci", "fit", "ipf", "euler"}
