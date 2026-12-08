"""Measured data from the owner: a Si + 3C-SiC map, as Oxford .ctf and as an EDAX/TSL OIM .ang of the same area.

See tests/data/real/README.md for provenance. There is no ground truth: the session in that folder is an
assumed annotation. The tests pin how the tool reads, round-trips and corrects real vendor files.
"""

import json
from pathlib import Path

import numpy as np
import pytest

from ebsd_phasefix.mapfile import read_map
from ebsd_phasefix.regions import correct_ctf

DATA = Path(__file__).parent / "data" / "real"
CTF, ANG = DATA / "si_sic_crop.ctf", DATA / "si_sic_crop.ang"
SESSION = DATA / "si_sic_crop.assumed.phasefix.json"


@pytest.fixture(scope="module")
def maps():
    return read_map(CTF), read_map(ANG)


def test_both_files_read_as_expected(maps):
    c, a = maps
    assert (c.format, c.width, c.height, c.n_rows) == ("ctf", 76, 83, 6308)
    # OIM wrote NROWS 84 but 83 rows of data: the missing row is reported, shown empty, never written.
    assert (a.format, a.width, a.height, a.n_rows) == ("ang", 76, 84, 6308)
    assert not c.warnings and "76 grid cells have no data row" in a.warnings[0]
    assert [p.name for p in c.phases] == ["Silicon", "SiC [3C]"]
    assert [p.name for p in a.phases] == ["Silicon", "SiC ["]  # OIM's own truncation, kept as written
    for m in (c, a):
        g = m.phase_grid()
        assert [int((g == k).sum()) for k in (0, 1, 2)] == [54, 5697, 557]


@pytest.mark.parametrize("path", [CTF, ANG], ids=["ctf", "ang"])
def test_unedited_export_is_byte_identical(path):
    raw = path.read_bytes()
    m = read_map(raw, path.name)
    data, changed = m.write_bytes(m.phase_grid())
    assert changed == 0 and data == raw


def test_ctf_and_ang_describe_the_same_points(maps):
    c, a = maps
    # Both crops start at (0, 0) and give every point the same X, Y.
    for m in (c, a):
        assert m.column("X").min() == 0 and m.column("Y").min() == 0
    np.testing.assert_array_equal(a.grid("X")[: c.height], c.grid("X"))
    np.testing.assert_array_equal(a.grid("Y")[: c.height], c.grid("Y"))
    h, ok = c.height, c.phase_grid() > 0
    np.testing.assert_array_equal(a.phase_grid()[:h], c.phase_grid())
    np.testing.assert_array_equal(a.grid("IQ")[:h], c.grid("BC"))
    for ea, ec in zip(a.euler_degrees(), c.euler_degrees(), strict=True):
        assert np.abs((ea[:h] - ec)[ok]).max() < 1e-3  # radians (5 decimals) vs degrees (4 decimals)
    assert np.abs((a.grid("Fit")[:h] - c.grid("MAD"))[ok]).max() < 1e-3


@pytest.mark.parametrize("path", [CTF, ANG], ids=["ctf", "ang"])
def test_assumed_session_changes_only_phase_fields(path):
    raw = path.read_bytes()
    m = read_map(raw, path.name)
    data, report = correct_ctf(m, json.loads(SESSION.read_text()))
    assert report["rows_changed"] == 1691 and report["transitions"] == {"1->2": 1569, "2->1": 122}
    assert report["corrected_counts"] == {"0": 54, "1": 4250, "2": 2004}
    old = raw.decode("latin-1").splitlines(keepends=True)
    new = data.decode("latin-1").splitlines(keepends=True)
    assert len(old) == len(new) and len(raw) == len(data)
    phase_col = m.phase_column
    diff = [(x, y) for x, y in zip(old, new, strict=True) if x != y]
    assert len(diff) == 1691
    for x, y in diff:
        fx, fy = x.split(), y.split()
        assert fx[:phase_col] + fx[phase_col + 1:] == fy[:phase_col] + fy[phase_col + 1:]
        assert len(x) == len(y) and x[-2:] == y[-2:] == "\r\n"


def test_same_correction_in_both_formats(maps):
    c, a = maps
    s = json.loads(SESSION.read_text())
    out_c = read_map(correct_ctf(c, s)[0])
    out_a = read_map(correct_ctf(a, s)[0])
    np.testing.assert_array_equal(out_a.phase_grid()[: c.height], out_c.phase_grid())


def test_session_file_matches_the_schema():
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads((Path(__file__).parents[1] / "docs" / "session.schema.json").read_text())
    jsonschema.validate(json.loads(SESSION.read_text()), schema)
