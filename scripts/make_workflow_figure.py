"""Render docs/workflow.png: the whole correction workflow on the simulated map.

Every panel comes from the real pipeline, not from a mock-up:

1. ``demo.make_demo`` simulates the map: the ground truth, the .ctf as indexed, and EDS.
2. An annotation is simulated. It outlines each second-phase grain the way a person
   tracing the EDS contrast would, with corners off by about 0.7 px. Everything outside
   the outlines is set to the matrix phase (the rule "Outside all regions → Austenite").
3. ``regions.correct_ctf`` writes the corrected .ctf, exactly as the Export button does.
4. The corrected .ctf is read back from those bytes and compared with the ground truth.

Usage:  python scripts/make_workflow_figure.py [--out docs/workflow.png] [--session-out PATH]
Needs matplotlib (``pip install matplotlib``).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ebsd_phasefix.ctf import read_ctf  # noqa: E402
from ebsd_phasefix.demo import make_demo, simulated_eds  # noqa: E402
from ebsd_phasefix.imaging import render_layer  # noqa: E402
from ebsd_phasefix.regions import correct_ctf, validate_session  # noqa: E402

PHASE_COLORS = ["#000000", "#e4572e", "#2e86de"]  # same defaults as the editor
NAMES = {0: "Not indexed", 1: "Austenite", 2: "Cu-rich FCC"}


def simulated_annotation(demo, jitter: float = 0.7, seed: int = 21) -> dict:
    """Outlines of the second-phase grains, traced with corners off by about `jitter` px."""
    rng = np.random.default_rng(seed)
    regions = []
    for k, poly in enumerate(demo.grain_polygons):
        if demo.grain_phase[k] != 2:
            continue
        pts = np.asarray(poly) + rng.normal(0, jitter, (len(poly), 2))
        pts = np.clip(pts, 0, [demo.width, demo.height]).round(3)
        regions.append({"id": f"r{len(regions) + 1}", "name": f"Cu {len(regions) + 1}", "phase": 2,
                        "points": pts.tolist()})
    return {
        "format": "ebsd-phasefix-session",
        "version": 1,
        "ctf": {"name": "simulated_two_fcc.ctf", "width": demo.width, "height": demo.height},
        "options": {"unannotated": 1, "include_unindexed": False},
        "regions": regions,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(ROOT / "docs" / "workflow.png"))
    ap.add_argument("--session-out", default=str(ROOT / "examples" / "simulated_two_fcc.annotation.phasefix.json"))
    args = ap.parse_args(argv)

    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import ListedColormap
    from matplotlib.patches import Patch, Polygon

    # 1. Simulate.
    demo = make_demo()
    ctf = read_ctf(demo.ctf_bytes, name="simulated_two_fcc.ctf")
    measured = ctf.phase_grid()
    truth = demo.truth
    indexed = measured != 0
    eds = simulated_eds(demo)
    bc = render_layer(ctf, "bc")

    # 2. Annotate.  3. Export.  4. Read back.
    session = simulated_annotation(demo)
    session["ctf"]["sha256"] = ctf.sha256
    validate_session(session, ctf, check_sha=True)
    data, report = correct_ctf(ctf, session, check_sha=True)
    corrected = read_ctf(data).phase_grid()
    if args.session_out:
        Path(args.session_out).write_text(json.dumps(session, indent=1), encoding="utf-8")

    acc_measured = float((measured[indexed] == truth[indexed]).mean())
    acc_corrected = float((corrected[indexed] == truth[indexed]).mean())
    wrong = indexed & (corrected != truth)
    wrong_after = int(wrong.sum())
    missed = int((wrong & (truth == 2)).sum())  # Cu points outside every outline -> set to Austenite
    extra = wrong_after - missed
    n_idx = int(indexed.sum())

    cmap = ListedColormap(PHASE_COLORS)
    kw = {"cmap": cmap, "vmin": -0.5, "vmax": 2.5, "interpolation": "nearest"}
    fig, axes = plt.subplots(2, 4, figsize=(19, 9.4), constrained_layout=True)
    fig.patch.set_facecolor("white")

    def panel(ax, title, sub=""):
        ax.set_title(title, fontsize=12.5, fontweight="bold", loc="left")
        if sub:
            ax.set_xlabel(sub, fontsize=9.5, color="#444", wrap=True)
        ax.set_xticks([])
        ax.set_yticks([])

    a = axes[0]
    a[0].imshow(truth, **kw)
    panel(a[0], "(a) Ground truth", "True phase of every point (unknown to EBSD).")
    a[1].imshow(measured, **kw)
    panel(a[1], "(b) Phase map as indexed",
          "Both phases FCC, Δa < 1 %: indexing cannot tell them apart;\n"
          f"{100 * (1 - acc_measured):.0f} % of indexed points have the wrong phase.")
    a[2].imshow(bc, cmap="gray", interpolation="nearest")
    panel(a[2], "(c) Band contrast (IQ)", "Grain structure; non-indexed points at boundaries.")
    a[3].imshow(eds, cmap="magma", interpolation="nearest")
    panel(a[3], "(d) EDS Cu map", "The chemical signature that tells the phases apart.")

    b = axes[1]
    b[0].imshow(bc, cmap="gray", interpolation="nearest")
    for r in session["regions"]:
        b[0].add_patch(Polygon(r["points"], closed=True, fill=True, facecolor=PHASE_COLORS[2] + "55",
                               edgecolor=PHASE_COLORS[2], linewidth=1.1))
    panel(b[0], "(e) Annotation in the editor",
          f"{len(session['regions'])} regions traced on IQ/EDS → Cu-rich FCC;\nrule: outside all regions → Austenite.")
    b[1].imshow(corrected, **kw)
    panel(b[1], "(f) Corrected map (read back from exported .ctf)",
          f"{100 * acc_corrected:.2f} % correct. Of {wrong_after} wrong points, {missed} are Cu left in gaps\n"
          f"between traced outlines, {extra} Austenite inside an outline.")
    change = np.zeros(measured.shape, np.uint8)
    change[(measured == 1) & (corrected == 2)] = 2
    change[(measured == 2) & (corrected == 1)] = 1
    b[2].imshow(bc, cmap="gray", interpolation="nearest", alpha=0.45)
    b[2].imshow(np.ma.masked_equal(change, 0), cmap=ListedColormap(["#e4572e", "#2e86de"]), vmin=0.5, vmax=2.5,
                interpolation="nearest")
    t = report["transitions"]
    panel(b[2], "(g) Points whose Phase field changed",
          f"{report['rows_changed']:,} rows: {t.get('2->1', 0):,} → Austenite (red), "
          f"{t.get('1->2', 0):,} → Cu-rich (blue).\nAll other fields stay byte-identical.")

    # (h) phase fractions and accuracy
    ax = b[3]
    labels = ["Ground truth", "As indexed", "Corrected"]
    maps = [np.where(indexed, truth, 0), measured, corrected]
    x = np.arange(3)
    bottom = np.zeros(3)
    for p in (1, 2):
        frac = np.array([100 * np.count_nonzero(m[indexed] == p) / n_idx for m in maps])
        ax.bar(x, frac, 0.6, bottom=bottom, color=PHASE_COLORS[p], label=NAMES[p])
        for xi, (f, b0) in enumerate(zip(frac, bottom, strict=True)):
            ax.text(xi, b0 + f / 2, f"{f:.1f} %", ha="center", va="center", color="white", fontsize=10)
        bottom += frac
    for xi, acc in zip(x[1:], [acc_measured, acc_corrected], strict=True):
        ax.text(xi, 102, f"{100 * acc:.1f} % correct", ha="center", va="bottom", fontsize=10, fontweight="bold")
    ax.set_xticks(x, labels)
    ax.set_ylim(0, 112)
    ax.set_ylabel("Phase fraction of indexed points (%)")
    ax.spines[["top", "right"]].set_visible(False)
    ax.set_box_aspect(demo.height / demo.width)
    ax.set_title("(h) Phase fractions and accuracy", fontsize=12.5, fontweight="bold", loc="left")

    fig.legend(handles=[Patch(color=PHASE_COLORS[k], label=f"{k} · {NAMES[k]}") for k in (1, 2, 0)],
               loc="outside lower center", ncol=3, frameon=False, fontsize=11)
    fig.suptitle("EBSD phase correction on the simulated two-phase FCC map (240 × 180 points, 0.5 µm step)",
                 fontsize=14, fontweight="bold")
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(args.out, dpi=110)
    print(json.dumps({"figure": args.out, "accuracy_measured": round(acc_measured, 4),
                      "accuracy_corrected": round(acc_corrected, 4), "rows_changed": report["rows_changed"],
                      "wrong_after": wrong_after, "cu_left_in_gaps": missed, "austenite_inside_outlines": extra,
                      "regions": len(session["regions"])}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
