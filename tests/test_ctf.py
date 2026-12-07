import numpy as np
import pytest

from ebsd_phasefix.ctf import MISSING, CtfError, read_ctf

from .conftest import tiny_ctf


def test_reads_simulated_map(ctf, demo):
    assert (ctf.width, ctf.height) == (240, 180)
    assert ctf.xstep == ctf.ystep == 0.5
    assert [p.name for p in ctf.phases] == ["Austenite", "Cu-rich FCC"]
    assert [p.id for p in ctf.phases] == [1, 2]
    assert ctf.phases[1].lattice == "3.620;3.620;3.620"
    assert ctf.phases[0].laue_group == "11" and ctf.phases[0].space_group == "225"
    assert ctf.columns == ["Phase", "X", "Y", "Bands", "Error", "Euler1", "Euler2", "Euler3", "MAD", "BC", "BS"]
    assert ctf.n_rows == 240 * 180
    np.testing.assert_array_equal(ctf.phase_grid(), demo.measured)
    assert set(np.unique(ctf.phase_grid()).tolist()) == {0, 1, 2}
    assert ctf.header["XCells"] == "240" and ctf.header["Prj"] == "simulated_two_fcc.cpr"
    assert not ctf.warnings


def test_unchanged_write_is_byte_identical(ctf, demo):
    data, changed = ctf.write_bytes(ctf.phase_grid())
    assert changed == 0
    assert data == demo.ctf_bytes


def test_write_changes_only_the_phase_field_of_changed_rows(ctf, demo):
    new = ctf.phase_grid().copy()
    rng = np.random.default_rng(0)
    indexed = np.argwhere(new != 0)
    pick = indexed[rng.choice(len(indexed), 500, replace=False)]
    for y, x in pick:
        new[y, x] = 3 - new[y, x]
    data, changed = ctf.write_bytes(new)
    assert changed == 500
    old_lines = demo.ctf_bytes.decode("latin-1").splitlines(keepends=True)
    new_lines = data.decode("latin-1").splitlines(keepends=True)
    assert len(old_lines) == len(new_lines)
    diff = [k for k, (a, b) in enumerate(zip(old_lines, new_lines, strict=True)) if a != b]
    assert len(diff) == 500
    for k in diff:
        a, b = old_lines[k].split("\t"), new_lines[k].split("\t")
        assert a[1:] == b[1:], "only the first (Phase) field may differ"
        assert {a[0], b[0]} == {"1", "2"}
        assert b[-1].endswith("\r\n")
    # Re-reading the written file gives exactly the requested phases.
    again = read_ctf(data)
    np.testing.assert_array_equal(again.phase_grid(), new)
    for col in ("X", "Y", "Euler1", "Euler2", "Euler3", "MAD", "BC", "BS", "Bands", "Error"):
        np.testing.assert_array_equal(again.column(col), ctf.column(col))


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
@pytest.mark.parametrize("sep", ["\t", " "])
def test_roundtrip_line_endings_and_separators(newline, sep):
    raw = tiny_ctf([(1, 0, 0), (2, 1, 0), (0, 0, 1), (1, 1, 1)], newline=newline, sep=sep)
    c = read_ctf(raw)
    assert (c.width, c.height) == (2, 2)
    assert c.write_bytes(c.phase_grid())[0] == raw
    g = c.phase_grid().copy()
    g[0, 0] = 2
    out, n = c.write_bytes(g)
    assert n == 1
    assert out.count(newline.encode()) == raw.count(newline.encode())
    assert read_ctf(out).phase_grid()[0, 0] == 2


def test_rows_in_any_order_map_to_their_coordinates():
    rows = [(1, 0, 0), (2, 1, 0), (1, 2, 0), (2, 0, 1), (1, 1, 1), (2, 2, 1)]
    raw = tiny_ctf(list(reversed(rows)))
    c = read_ctf(raw)
    expect = np.array([[1, 2, 1], [2, 1, 2]], dtype=np.uint8)
    np.testing.assert_array_equal(c.phase_grid(), expect)
    flipped = 3 - expect
    out, n = c.write_bytes(flipped)
    assert n == 6
    np.testing.assert_array_equal(read_ctf(out).phase_grid(), flipped)


def test_missing_rows_are_reported_and_never_written():
    raw = tiny_ctf([(1, 0, 0), (2, 1, 0), (1, 0, 1)], width=2, height=2)  # (1, 1) has no row
    c = read_ctf(raw)
    assert c.phase_grid()[1, 1] == MISSING
    assert not c.valid_grid()[1, 1]
    assert c.warnings and "no data row" in c.warnings[0]
    g = c.phase_grid().copy()
    g[g != MISSING] = 2
    out, n = c.write_bytes(g)
    assert n == 2
    assert len(out.decode("latin-1").splitlines()) == len(raw.decode("latin-1").splitlines())


def test_non_ascii_bytes_survive():
    raw = tiny_ctf([(1, 0, 0), (2, 1, 0)]).replace(b"[Unknown]", "Müller µm".encode("latin-1"))
    c = read_ctf(raw)
    assert c.write_bytes(c.phase_grid())[0] == raw
    assert c.write_bytes(np.array([[2, 1]], dtype=np.uint8))[0].count("Müller µm".encode("latin-1")) == 1


def test_three_phases():
    raw = tiny_ctf([(1, 0, 0), (2, 1, 0), (3, 2, 0)], phases=("A", "B", "C"))
    c = read_ctf(raw)
    assert c.phase_ids == [1, 2, 3]
    out, n = c.write_bytes(np.array([[3, 2, 1]], dtype=np.uint8))
    assert n == 2
    np.testing.assert_array_equal(read_ctf(out).phase_grid(), [[3, 2, 1]])


def test_write_rejects_undefined_phase(ctf):
    g = ctf.phase_grid().copy()
    g[5, 5] = 7
    with pytest.raises(ValueError, match="not defined"):
        ctf.write_bytes(g)
    with pytest.raises(ValueError, match="pixels"):
        ctf.write_bytes(g[:10])


@pytest.mark.parametrize(
    "mutate, message",
    [
        (lambda b: b.replace(b"Channel Text File", b"Something else"), "Channel Text File"),
        (lambda b: b.replace(b"Phase\tX\tY", b"Foo\tX\tY"), "column header"),
        (lambda b: b.replace(b"\r\n2\t1.0000\t0.0000", b"\r\n5\t1.0000\t0.0000"), "does not define"),
        (lambda b: b.replace(b"\r\n2\t1.0000\t0.0000", b"\r\n2\t0.0000\t0.0000"), "same X, Y"),
        (lambda b: b.replace(b"\r\n2\t1.0000\t0.0000\t8", b"\r\n2\t1.0000\t0.0000\tabc"), "non-numeric"),
        (lambda b: b.replace(b"\r\n2\t1.0000\t0.0000\t8\t", b"\r\n2\t1.0000\t0.0000\t"), "fields"),
        (lambda b: b.replace(b"\r\n2\t1.0000\t0.0000", b"\r\n2\t0.7000\t0.0000"), "square grid"),
    ],
)
def test_bad_files_are_refused_with_a_reason(mutate, message):
    raw = tiny_ctf([(1, 0, 0), (2, 1, 0), (1, 0, 1), (2, 1, 1)])
    with pytest.raises(CtfError, match=message):
        read_ctf(mutate(raw))


def test_row_text(ctf):
    f = ctf.row_text(0)
    assert f["Phase"] in {"0", "1", "2"} and f["X"] == "0.0000" and "BC" in f
