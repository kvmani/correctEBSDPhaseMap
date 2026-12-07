import numpy as np
import pytest

from ebsd_phasefix.ctf import MISSING, read_ctf
from ebsd_phasefix.demo import truth_session
from ebsd_phasefix.regions import (
    SessionError,
    apply_session,
    correct_ctf,
    phase_hash,
    polygon_mask,
    validate_session,
)


def brute_mask(points, w, h):
    """Reference: test each pixel centre with an independent even-odd ray cast."""
    pts = np.asarray(points, float)
    out = np.zeros((h, w), bool)
    for j in range(h):
        for i in range(w):
            x, y = i + 0.5, j + 0.5
            inside = False
            for k in range(len(pts)):
                (a, b), (c, d) = pts[k], pts[(k + 1) % len(pts)]
                if (b <= y) != (d <= y) and x < a + (y - b) * (c - a) / (d - b):
                    inside = not inside
            out[j, i] = inside
    return out


def session(regions, unannotated=None, include_unindexed=False):
    return {"format": "ebsd-phasefix-session", "version": 1,
            "options": {"unannotated": unannotated, "include_unindexed": include_unindexed},
            "regions": [{"id": f"r{k}", "name": f"R{k}", "phase": ph, "points": pts}
                        for k, (ph, pts) in enumerate(regions)]}


def test_rectangle_on_pixel_edges_covers_exactly_those_pixels():
    m = polygon_mask([[2, 1], [5, 1], [5, 4], [2, 4]], 8, 6)
    expect = np.zeros((6, 8), bool)
    expect[1:4, 2:5] = True
    np.testing.assert_array_equal(m, expect)


def test_pixel_centre_rule():
    # A box from 0.6 to 1.4 contains no pixel centre (0.5, 1.5 are outside); 0.4..1.6 contains one.
    assert not polygon_mask([[0.6, 0.6], [1.4, 0.6], [1.4, 1.4], [0.6, 1.4]], 3, 3).any()
    m = polygon_mask([[0.4, 0.4], [1.6, 0.4], [1.6, 1.6], [0.4, 1.6]], 3, 3)
    assert m.sum() == 4 and m[0, 0] and m[1, 1]


def test_clipped_to_map_and_degenerate_polygons():
    m = polygon_mask([[-10, -10], [100, -10], [100, 100], [-10, 100]], 7, 5)
    assert m.all()
    assert not polygon_mask([[1, 1], [3, 3], [5, 5]], 7, 7).any()  # collinear
    assert not polygon_mask([[1, 1], [3, 3]], 7, 7).any()  # too few corners
    assert not polygon_mask([[20, 20], [30, 20], [30, 30]], 7, 7).any()  # outside


@pytest.mark.parametrize("seed", range(12))
def test_random_polygons_match_brute_force(seed):
    rng = np.random.default_rng(seed)
    n = int(rng.integers(3, 12))
    pts = rng.uniform(-3, 23, (n, 2)).round(int(rng.integers(0, 4))).tolist()  # concave and self-intersecting too
    np.testing.assert_array_equal(polygon_mask(pts, 20, 16), brute_mask(pts, 20, 16))


def test_rules_order_measured_unassigned_and_unindexed():
    measured = np.array([[1, 1, 2, 2],
                         [0, 1, 2, MISSING],
                         [1, 1, 2, 2]], dtype=np.uint8)
    everything = [[0, 0], [4, 0], [4, 3], [0, 3]]
    left = [[0, 0], [2, 0], [2, 3], [0, 3]]
    # One region over everything: phase 0 and missing cells untouched by default.
    out = apply_session(measured, session([(2, everything)]))
    np.testing.assert_array_equal(out, [[2, 2, 2, 2], [0, 2, 2, MISSING], [2, 2, 2, 2]])
    # include_unindexed also changes phase 0, never missing cells.
    out = apply_session(measured, session([(2, everything)], include_unindexed=True))
    np.testing.assert_array_equal(out, [[2, 2, 2, 2], [2, 2, 2, MISSING], [2, 2, 2, 2]])
    # Later regions win; "measured" restores; None is ignored.
    out = apply_session(measured, session([(2, everything), ("measured", left), (1, [[3, 0], [4, 0], [4, 1], [3, 1]])]))
    np.testing.assert_array_equal(out, [[1, 1, 2, 1], [0, 1, 2, MISSING], [1, 1, 2, 2]])
    out = apply_session(measured, session([(None, everything)]))
    np.testing.assert_array_equal(out, measured)
    # Unannotated rule: everything outside regions becomes phase 1.
    out = apply_session(measured, session([(2, [[2, 0], [4, 0], [4, 3], [2, 3]])], unannotated=1))
    np.testing.assert_array_equal(out, [[1, 1, 2, 2], [0, 1, 2, MISSING], [1, 1, 2, 2]])
    # A region can also mark points as not indexed.
    out = apply_session(measured, session([(0, [[0, 0], [1, 0], [1, 1], [0, 1]])]))
    assert out[0, 0] == 0


def test_truth_session_recovers_ground_truth(demo, ctf):
    s = truth_session(demo)
    corrected = apply_session(ctf.phase_grid(), s)
    indexed = demo.measured != 0
    assert np.array_equal(corrected[indexed], demo.truth[indexed])
    np.testing.assert_array_equal(corrected[~indexed], 0)
    # The measured map really was wrong in many places before.
    assert (demo.measured[indexed] != demo.truth[indexed]).mean() > 0.3
    data, report = correct_ctf(ctf, s)
    again = read_ctf(data)
    np.testing.assert_array_equal(again.phase_grid(), corrected)
    assert report["rows_changed"] == int((demo.measured[indexed] != demo.truth[indexed]).sum())
    assert set(report["transitions"]) == {"1->2", "2->1"}


def test_unannotated_shortcut_recovers_ground_truth(demo, ctf):
    """Draw only the second-phase grains and set everything else to phase 1."""
    s = truth_session(demo)
    s["regions"] = [r for r in s["regions"] if r["phase"] == 2]
    s["options"]["unannotated"] = 1
    corrected = apply_session(ctf.phase_grid(), s)
    indexed = demo.measured != 0
    assert np.array_equal(corrected[indexed], demo.truth[indexed])


def test_phase_hash_matches_reference():
    rng = np.random.default_rng(1)
    v = rng.integers(0, 256, 5000).astype(np.uint8)
    h = 0
    for x in v.tolist():
        h = (h * 31 + x) & 0xFFFFFFFF
    assert phase_hash(v) == h
    assert phase_hash(np.zeros(0, np.uint8)) == 0


@pytest.mark.parametrize(
    "bad, message",
    [
        ({"regions": "x"}, "regions"),
        ({"format": "other", "regions": []}, "not an EBSD"),
        ({"version": 99, "regions": []}, "newer version"),
        ({"regions": [{"phase": 9, "points": [[0, 0], [1, 0], [1, 1]]}]}, "does not define"),
        ({"regions": [{"phase": True, "points": [[0, 0], [1, 0], [1, 1]]}]}, "does not define"),
        ({"regions": [{"phase": 1, "points": [[0, 0], [1, 0]]}]}, "three corners"),
        ({"regions": [{"phase": 1, "points": [[0, 0], [1, 0], [1, "a"]]}]}, "invalid corner"),
        ({"regions": [{"phase": 1, "points": [[0, 0], [1, 0], [1, float("nan")]]}]}, "invalid corner"),
        ({"options": {"unannotated": 5}, "regions": []}, "unannotated"),
        ({"ctf": {"width": 3, "height": 3}, "regions": []}, "drawn on a 3 x 3"),
    ],
)
def test_invalid_sessions_are_refused(ctf, bad, message):
    with pytest.raises(SessionError, match=message):
        validate_session(bad, ctf)


def test_sha_check_is_optional(ctf):
    s = {"ctf": {"sha256": "0" * 64}, "regions": []}
    validate_session(s, ctf)
    with pytest.raises(SessionError, match="different file"):
        validate_session(s, ctf, check_sha=True)
