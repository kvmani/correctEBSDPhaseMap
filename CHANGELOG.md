# Changelog

All notable changes are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/). Session files carry their own `version`
(SPECIFICATIONS.md R-SES-3).

## [Unreleased]

### Added
- `scripts/make_workflow_figure.py` and `docs/workflow.png`: the whole workflow on
  simulated data (ground truth, as indexed, IQ, EDS, annotation, corrected, changed points,
  accuracy).
- `docs/workflow_ui.png`: the same workflow in the editor.
- `examples/simulated_two_fcc.annotation.phasefix.json`: a realistic hand-traced session.
- `AGENTS.md`, `CLAUDE.md`, `SPECIFICATIONS.md`, `docs/ARCHITECTURE.md`,
  `docs/session.schema.json` and `docs/development/active_task_progress.md`.
- `tests/test_docs_and_examples.py`: schema validation, example drift, checks that paths
  named in the documents exist, and a smoke test of the figure script.

## [0.1.0] - 2026-12-07

### Added
- Reading `.ctf` files and writing them back with only the Phase field of changed rows
  rewritten.
- Vector regions with the pixel-centre rule, implemented identically in Python and
  JavaScript. Overlap order, *measured* holes, the *outside all regions* rule, and an
  opt-in for non-indexed points.
- Browser editor:
  - tools: Polygon, Freehand, Rectangle, Select/edit (corners, edges, move, nudge);
  - phase menu and keyboard shortcuts;
  - undo/redo; autosave; save and load sessions;
  - reference images; background layers (BC, BS, MAD, IPF-Z, Euler);
  - export with a browser/server hash check.
- CLI: `serve`, `apply`, `info`, `demo`.
- Simulated two-phase FCC map with ground truth and a simulated EDS map.
