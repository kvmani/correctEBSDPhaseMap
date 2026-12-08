import numpy as np
import pytest

from ebsd_phasefix.ctf import read_ctf
from ebsd_phasefix.demo import make_demo


@pytest.fixture(scope="session")
def demo():
    return make_demo()


@pytest.fixture(scope="session")
def small_demo():
    return make_demo(width=60, height=45, grains=14, seed=3)


@pytest.fixture()
def ctf(demo):
    return read_ctf(demo.ctf_bytes, name="simulated_two_fcc.ctf")


def tiny_ctf(rows, phases=("Austenite", "Cu-rich FCC"), newline="\r\n", sep="\t", width=None, height=None,
             step=1.0) -> bytes:
    """A hand-made CTF. ``rows`` is a list of (phase, ix, iy)."""
    w = width or (max(r[1] for r in rows) + 1)
    h = height or (max(r[2] for r in rows) + 1)
    lines = ["Channel Text File", "Prj\ttiny.cpr", "Author\t[Unknown]", "JobMode\tGrid", f"XCells\t{w}",
             f"YCells\t{h}", f"XStep\t{step}", f"YStep\t{step}", "AcqE1\t0", "AcqE2\t0", "AcqE3\t0",
             "Euler angles refer to Sample Coordinate system (CS0)!\tMag\t100", f"Phases\t{len(phases)}"]
    for k, name in enumerate(phases):
        lines.append(f"3.{590 + 10 * k};3.{590 + 10 * k};3.{590 + 10 * k}\t90.000;90.000;90.000\t{name}\t11\t225")
    lines.append(sep.join(["Phase", "X", "Y", "Bands", "Error", "Euler1", "Euler2", "Euler3", "MAD", "BC", "BS"]))
    for ph, ix, iy in rows:
        e = "0.0000" if ph == 0 else "12.5000"
        lines.append(sep.join([str(ph), f"{ix * step:.4f}", f"{iy * step:.4f}", "8" if ph else "0", "0" if ph else "3",
                               e, e, e, "0.4000" if ph else "0.0000", "120", "130"]))
    return (newline.join(lines) + newline).encode("latin-1")


def ang_from_ctf(ctf, newline="\r\n", phase_order=(2, 1), hex_grid=False) -> bytes:
    """The same map written the way EDAX/TSL OIM writes an .ang file (Euler angles in radians,
    phase 0 = not indexed with Euler 4*pi and CI -1, phase blocks in ``phase_order``)."""
    lines = ["# TEM_PIXperUM          1.000000", "# x-star                240.000000",
             "# y-star                240.000000", "# z-star                240.000000",
             "# WorkingDistance       20.000000", "#"]
    for pid in phase_order:
        p = ctf.phases[pid - 1]
        a = p.lattice.replace(";", " ")
        lines += [f"# Phase {pid}", f"# MaterialName  \t{p.name}\t", "# Formula     \t", "# Info \t\t",
                  "# Symmetry              43", f"# LatticeConstants      {a}  90.000  90.000  90.000",
                  "# NumberFamilies        0", "# Categories1 1 1 1 1 ", "#"]
    lines += [f"# GRID: {'HexGrid' if hex_grid else 'SqrGrid'}", f"# XSTEP: {ctf.xstep:.6f}",
              f"# YSTEP: {ctf.ystep:.6f}", f"# NCOLS_ODD: {ctf.width}", f"# NCOLS_EVEN: {ctf.width}",
              f"# NROWS: {ctf.height}", "#", "# OPERATOR: \t", "#", "# SAMPLEID: \t", "#", "# SCANID: \t", "#"]
    v = {n: ctf.column(n) for n in ("Phase", "X", "Y", "Euler1", "Euler2", "Euler3", "BC", "MAD")}
    for r in range(ctf.n_rows):
        ph = int(v["Phase"][r])
        e = [4 * np.pi] * 3 if ph == 0 else [np.radians(v[f"Euler{k}"][r]) for k in (1, 2, 3)]
        ci, fit = (-1.0, 0.0) if ph == 0 else (0.917, v["MAD"][r])
        lines.append(f"  {e[0]:7.5f}   {e[1]:7.5f}   {e[2]:7.5f}  {v['X'][r]:11.5f}  {v['Y'][r]:11.5f}"
                     f"  {v['BC'][r]:5.1f}  {ci:5.3f}  {ph}      0  {fit:5.3f}" + "  0.000000" * 4 + " ")
    return (newline.join(lines) + newline).encode("latin-1")
