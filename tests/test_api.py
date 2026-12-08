import json
from urllib.parse import unquote

import numpy as np
import pytest
from fastapi.testclient import TestClient

from ebsd_phasefix.app import create_app
from ebsd_phasefix.ctf import read_ctf
from ebsd_phasefix.demo import truth_session
from ebsd_phasefix.regions import apply_session, phase_hash


@pytest.fixture()
def client():
    return TestClient(create_app())


@pytest.fixture()
def loaded(client, demo):
    r = client.post("/api/maps", files={"file": ("simulated_two_fcc.ctf", demo.ctf_bytes)})
    assert r.status_code == 200, r.text
    return r.json()


def test_health_and_index(client):
    assert client.get("/api/health").json()["status"] == "ok"
    html = client.get("/").text
    assert "EBSD Phase Corrector" in html and "/static/js/main.js" in html
    for asset in ("/static/js/main.js", "/static/js/viewer.js", "/static/js/raster.js", "/static/app.css"):
        assert client.get(asset).status_code == 200, asset


def test_upload_metadata(loaded, demo):
    m = loaded
    assert (m["width"], m["height"], m["rows"]) == (240, 180, 43200)
    assert [p["name"] for p in m["phases"]] == ["Austenite", "Cu-rich FCC"]
    assert set(m["layers"]) == {"bc", "bs", "mad", "ipf", "euler"}
    assert m["measured_counts"]["0"] == int((demo.measured == 0).sum())


def test_phase_bytes_layers_and_pixel(client, loaded, demo):
    key = loaded["id"]
    data = client.get(f"/api/maps/{key}/phases.bin").content
    np.testing.assert_array_equal(np.frombuffer(data, np.uint8).reshape(180, 240), demo.measured)
    for layer in ("bc", "bs", "mad", "ipf", "euler"):
        r = client.get(f"/api/maps/{key}/layers/{layer}.png")
        assert r.status_code == 200 and r.content[:8] == b"\x89PNG\r\n\x1a\n", layer
    assert client.get(f"/api/maps/{key}/layers/nope.png").status_code == 404
    p = client.get(f"/api/maps/{key}/pixel", params={"x": 3, "y": 2}).json()
    assert p["fields"]["X"] == "1.5000" and p["fields"]["Y"] == "1.0000"
    assert client.get(f"/api/maps/{key}/pixel", params={"x": 999, "y": 2}).status_code == 400
    assert client.get("/api/maps/unknown/phases.bin").status_code == 404


def test_export_matches_preview_and_truth(client, loaded, demo):
    key = loaded["id"]
    s = truth_session(demo)
    expected = apply_session(demo.measured, s)
    prev = client.post(f"/api/maps/{key}/preview", json=s).json()
    assert prev["phase_hash"] == phase_hash(expected)
    r = client.post(f"/api/maps/{key}/export", json={"session": s, "client_hash": phase_hash(expected)})
    assert r.status_code == 200, r.text
    assert "simulated_two_fcc_phasecorrected.ctf" in r.headers["content-disposition"]
    report = json.loads(unquote(r.headers["x-phasefix-report"]))
    out = read_ctf(r.content)
    np.testing.assert_array_equal(out.phase_grid(), expected)
    indexed = demo.measured != 0
    assert np.array_equal(out.phase_grid()[indexed], demo.truth[indexed])
    assert report["rows_changed"] == int((expected != demo.measured).sum())


def test_export_refuses_when_browser_and_server_disagree(client, loaded, demo):
    r = client.post(f"/api/maps/{loaded['id']}/export", json={"session": truth_session(demo), "client_hash": 12345})
    assert r.status_code == 409 and "Nothing was exported" in r.json()["detail"]


def test_bad_inputs(client, loaded):
    r = client.post("/api/maps", files={"file": ("x.ctf", b"hello\nworld\n")})
    assert r.status_code == 422 and "Not a map this tool can read" in r.json()["detail"]
    bad = {"session": {"regions": [{"phase": 7, "points": [[0, 0], [5, 0], [5, 5]]}]}, "client_hash": None}
    r = client.post(f"/api/maps/{loaded['id']}/export", json=bad)
    assert r.status_code == 422 and "does not define" in r.json()["detail"]


def test_preloaded_file(tmp_path, demo):
    p = tmp_path / "m.ctf"
    p.write_bytes(demo.ctf_bytes)
    c = TestClient(create_app([p]))
    maps = c.get("/api/maps").json()
    assert len(maps) == 1 and maps[0]["name"] == "m.ctf"
    assert c.get(f"/api/maps/{maps[0]['id']}").json()["source_path"] == str(p.resolve())


def test_ang_upload_layers_pixel_and_export(client, demo, ctf):
    from ebsd_phasefix.ang import read_ang

    from .conftest import ang_from_ctf

    raw = ang_from_ctf(ctf)
    r = client.post("/api/maps", files={"file": ("cropped data.ang", raw)})
    assert r.status_code == 200, r.text
    m = r.json()
    assert m["format"] == "ang" and (m["width"], m["height"]) == (240, 180)
    assert set(m["layers"]) == {"iq", "ci", "fit", "ipf", "euler"}
    key = m["id"]
    assert client.get(f"/api/maps/{key}/layers/iq.png").status_code == 200
    assert client.get(f"/api/maps/{key}/layers/bc.png").status_code == 404
    px = client.get(f"/api/maps/{key}/pixel", params={"x": 3, "y": 2}).json()
    assert set(px["fields"]) >= {"IQ", "CI", "Phase", "Fit"}
    s = truth_session(demo)
    expected = apply_session(demo.measured, s)
    r = client.post(f"/api/maps/{key}/export", json={"session": s, "client_hash": phase_hash(expected)})
    assert r.status_code == 200, r.text
    assert "cropped%20data_phasecorrected.ang" in r.headers["content-disposition"]
    np.testing.assert_array_equal(read_ang(r.content).phase_grid(), expected)
    assert len(r.content) == len(raw)


def test_unknown_format_is_refused(client):
    r = client.post("/api/maps", files={"file": ("x.oim", b"\x00\x01binary")})
    assert r.status_code == 422 and ".ang" in r.json()["detail"]
