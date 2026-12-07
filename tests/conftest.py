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
