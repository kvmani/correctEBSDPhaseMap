"""Drive the real editor in Chromium and check the exported file against the Python core.

Needs Node.js with the `playwright` package and its Chromium (`npm install playwright &&
npx playwright install chromium`); skipped otherwise.
"""

import json
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path

import numpy as np
import pytest
import uvicorn

from ebsd_phasefix.ang import read_ang
from ebsd_phasefix.app import create_app
from ebsd_phasefix.ctf import read_ctf
from ebsd_phasefix.demo import write_demo
from ebsd_phasefix.regions import correct_ctf

SCRIPT = Path(__file__).parent / "browser" / "e2e.cjs"
NODE = shutil.which("node")


def _playwright_available() -> bool:
    if not NODE:
        return False
    return subprocess.run([NODE, "-e", "require('playwright')"], capture_output=True).returncode == 0


pytestmark = pytest.mark.skipif(not _playwright_available(), reason="Node.js Playwright is not installed")


def test_editor_journey(tmp_path):
    ctf_path = tmp_path / "simulated_two_fcc.ctf"
    write_demo(ctf_path)
    from .conftest import ang_from_ctf

    ang_path = tmp_path / "simulated_two_fcc.ang"
    ang_path.write_bytes(ang_from_ctf(read_ctf(ctf_path)))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(create_app([ctf_path]), host="127.0.0.1", port=port, log_level="warning"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    while not server.started:
        time.sleep(0.05)
    try:
        out = tmp_path / "out"
        out.mkdir()
        res = subprocess.run([NODE, str(SCRIPT), f"http://127.0.0.1:{port}/", str(out),
                              str(tmp_path / "simulated_two_fcc_eds_Cu.png"), str(ang_path)],
                             capture_output=True, text=True, timeout=300)
        summary = json.loads(res.stdout)
        failures = [r for r in summary["results"] if not r["ok"]]
        assert not failures and "crash" not in summary, json.dumps(summary, indent=1) + res.stderr
    finally:
        server.should_exit = True
        t.join(5)

    # The browser's export equals what the Python core writes for the saved session.
    session = json.loads(Path(summary["session"]).read_text())
    original = read_ctf(ctf_path)
    expected, report = correct_ctf(original, session, check_sha=True)
    exported = Path(summary["exported"]).read_bytes()
    assert exported == expected
    assert report["rows_changed"] > 0
    # Only Phase fields differ from the measured file.
    a = ctf_path.read_bytes().decode("latin-1").splitlines(keepends=True)
    b = exported.decode("latin-1").splitlines(keepends=True)
    assert len(a) == len(b)
    for x, y in zip(a, b, strict=True):
        if x != y:
            assert x.split("\t")[1:] == y.split("\t")[1:]
    assert np.count_nonzero(read_ctf(exported).phase_grid() != original.phase_grid()) == report["rows_changed"]
    # The .ang export equals what the Python core writes for the same session.
    ang = read_ang(ang_path)
    ang_expected, ang_report = correct_ctf(ang, json.loads(Path(summary["angSession"]).read_text()), check_sha=True)
    assert Path(summary["angExport"]).read_bytes() == ang_expected
    assert ang_report["rows_changed"] > 0
