import json

import numpy as np

from ebsd_phasefix.cli import main
from ebsd_phasefix.ctf import read_ctf
from ebsd_phasefix.imaging import ipf_z_colors, render_layer


def test_demo_info_apply(tmp_path, capsys):
    ctf_path = tmp_path / "sub" / "sim.ctf"
    sess = tmp_path / "truth.json"
    assert main(["demo", str(ctf_path), "--width", "80", "--height", "60", "--grains", "20",
                 "--truth-session", str(sess)]) == 0
    assert (tmp_path / "sub" / "sim_truth.png").exists() and (tmp_path / "sub" / "sim_eds_Cu.png").exists()
    assert main(["info", str(ctf_path)]) == 0
    assert "Cu-rich FCC" in capsys.readouterr().out
    out = tmp_path / "fixed.ctf"
    assert main(["apply", str(ctf_path), str(sess), "-o", str(out)]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["rows_changed"] > 0
    fixed = read_ctf(out)
    from PIL import Image

    truth = np.asarray(Image.open(tmp_path / "sub" / "sim_truth.png")) // 100
    indexed = fixed.phase_grid() != 0
    assert np.array_equal(fixed.phase_grid()[indexed], truth[indexed])


def test_apply_refuses_overwrite_and_foreign_session(tmp_path, capsys):
    a, b = tmp_path / "a.ctf", tmp_path / "b.ctf"
    sess = tmp_path / "s.json"
    main(["demo", str(a), "--width", "40", "--height", "30", "--grains", "8", "--seed", "1"])
    main(["demo", str(b), "--width", "40", "--height", "30", "--grains", "8", "--seed", "2"])
    sess.write_text(json.dumps({"format": "ebsd-phasefix-session", "version": 1,
                                "ctf": {"sha256": read_ctf(a).sha256, "width": 40, "height": 30},
                                "regions": [{"phase": 2, "points": [[0, 0], [10, 0], [10, 10]]}]}))
    assert main(["apply", str(a), str(sess), "-o", str(a)]) == 2
    assert main(["apply", str(b), str(sess)]) == 1
    assert "different file" in capsys.readouterr().err
    assert main(["apply", str(b), str(sess), "--ignore-sha"]) == 0
    assert (tmp_path / "b_phasecorrected.ctf").exists()


def test_ipf_colours_of_principal_directions():
    # Euler (0,0,0): sample Z = [001] -> red.  Phi = 90, phi2 = 45 -> [110] -> green.
    # Phi = 54.7356, phi2 = 45 -> [111] -> blue.
    rgb = ipf_z_colors(np.zeros(3), np.array([0.0, 90.0, 54.7356103]), np.array([0.0, 45.0, 45.0]))
    np.testing.assert_allclose(rgb[0], [1, 0, 0], atol=1e-6)
    np.testing.assert_allclose(rgb[1], [0, 1, 0], atol=1e-6)
    np.testing.assert_allclose(rgb[2], [0, 0, 1], atol=1e-3)


def test_layers_shapes(ctf):
    assert render_layer(ctf, "bc").shape == (180, 240)
    ipf = render_layer(ctf, "ipf")
    assert ipf.shape == (180, 240, 3)
    assert (ipf[ctf.phase_grid() == 0] == 0).all()


def test_info_and_apply_on_ang(tmp_path, capsys):
    from ebsd_phasefix.ang import read_ang

    from .conftest import ang_from_ctf

    c = tmp_path / "m.ctf"
    main(["demo", str(c), "--width", "40", "--height", "30", "--grains", "8", "--seed", "1"])
    a = tmp_path / "m.ang"
    a.write_bytes(ang_from_ctf(read_ctf(c)))
    capsys.readouterr()
    assert main(["info", str(a)]) == 0
    out = capsys.readouterr().out
    assert "40 x 30 points" in out and "(ang)" in out and "Cu-rich FCC" in out
    sess = tmp_path / "s.json"
    sess.write_text(json.dumps({"format": "ebsd-phasefix-session", "version": 1,
                                "options": {"unannotated": 1},
                                "regions": [{"phase": 2, "points": [[0, 0], [20, 0], [20, 30], [0, 30]]}]}))
    assert main(["apply", str(a), str(sess)]) == 0
    fixed = read_ang(tmp_path / "m_phasecorrected.ang")
    g = fixed.phase_grid()
    measured = read_ang(a).phase_grid()
    assert ((g[:, :20] == 2) | (measured[:, :20] == 0)).all() and ((g[:, 20:] == 1) | (measured[:, 20:] == 0)).all()
    assert main(["apply", str(a), str(sess), "-o", str(a)]) == 2
