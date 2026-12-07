"""Keep the documentation, the schema and the shipped examples honest."""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from ebsd_phasefix.ctf import read_ctf
from ebsd_phasefix.demo import make_demo, truth_session
from ebsd_phasefix.regions import correct_ctf, validate_session

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
DOCS = ["AGENTS.md", "SPECIFICATIONS.md", "README.md", "docs/ARCHITECTURE.md"]


def test_shipped_example_is_the_default_demo():
    """examples/simulated_two_fcc.ctf must be exactly what `ebsd-phasefix demo` writes."""
    assert (EXAMPLES / "simulated_two_fcc.ctf").read_bytes() == make_demo().ctf_bytes


@pytest.mark.parametrize("name", ["simulated_two_fcc.truth.phasefix.json",
                                  "simulated_two_fcc.annotation.phasefix.json"])
def test_example_sessions_apply(name):
    ctf = read_ctf(EXAMPLES / "simulated_two_fcc.ctf")
    session = json.loads((EXAMPLES / name).read_text())
    validate_session(session, ctf)
    _, report = correct_ctf(ctf, session)
    assert report["rows_changed"] > 10000


def test_schema_accepts_valid_and_rejects_invalid_sessions(demo):
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads((ROOT / "docs" / "session.schema.json").read_text())
    jsonschema.Draft202012Validator.check_schema(schema)
    v = jsonschema.Draft202012Validator(schema)
    good = truth_session(demo)
    good["regions"][0]["phase"] = None
    good["regions"][1]["phase"] = "measured"
    good["display"] = {"colors": {"1": "#e4572e"}}
    for s in [good, *(json.loads(p.read_text()) for p in EXAMPLES.glob("*.phasefix.json"))]:
        assert not list(v.iter_errors(s))
    bad = [
        {"regions": [{"phase": 1, "points": [[0, 0], [1, 1]]}]},
        {"regions": [{"phase": "other", "points": [[0, 0], [1, 0], [1, 1]]}]},
        {"regions": [{"phase": 1, "points": [[0, 0], [1, 0], [1, "x"]]}]},
        {"format": "something-else", "regions": []},
        {"version": 2, "regions": []},
    ]
    for s in bad:
        assert list(v.iter_errors(s)), s


@pytest.mark.parametrize("doc", DOCS)
def test_paths_named_in_docs_exist(doc):
    """Every repository path a document names in backticks must exist (stops docs rotting)."""
    text = (ROOT / doc).read_text(encoding="utf-8")
    paths = set(re.findall(r"`((?:src|tests|docs|scripts|examples)/[\w./-]+)`", text))
    assert paths, f"{doc} names no paths; the check would be vacuous"
    missing = sorted(p for p in paths if not (ROOT / p.rstrip("/")).exists())
    assert not missing, f"{doc} names paths that do not exist: {missing}"


def test_workflow_figure_script(tmp_path):
    pytest.importorskip("matplotlib")
    out, sess = tmp_path / "wf.png", tmp_path / "s.json"
    res = subprocess.run([sys.executable, str(ROOT / "scripts" / "make_workflow_figure.py"), "--out", str(out),
                          "--session-out", str(sess)], capture_output=True, text=True, check=True)
    summary = json.loads(res.stdout)
    assert out.stat().st_size > 50_000
    assert summary["accuracy_measured"] < 0.65 < 0.98 < summary["accuracy_corrected"]
    # The script's session equals the shipped example annotation (the figure is reproducible).
    shipped = json.loads((EXAMPLES / "simulated_two_fcc.annotation.phasefix.json").read_text())
    assert json.loads(sess.read_text()) == shipped
