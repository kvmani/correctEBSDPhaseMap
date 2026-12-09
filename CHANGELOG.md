# Changelog

All notable changes are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/). Session files carry their own `version`
(SPECIFICATIONS.md R-SES-3).

## [Unreleased]

_Nothing yet._

## [0.2.0] - 2026-12-09

### Added
- Offline Windows release (SPECIFICATIONS.md R-DIST-1): `1_INSTALL.bat` installs the pinned
  wheels from the zip into a private Python with no internet; `2_START_EDITOR.bat` opens the
  editor (drag a map file onto it to open that map). `requirements-lock.txt` pins every
  dependency; `scripts/build_offline_bundle.py` builds
  `EBSD-Phase-Corrector-<version>-windows-offline.zip` (Python 3.13 + Windows wheels) and
  checks the dependency closure for Windows.
- Beginner guide `GETTING_STARTED_WINDOWS.md` and `START_HERE.txt` (R-DIST-2): install, start,
  the whole workflow on the practice file with annotated screenshots in `docs/guide/`, a
  troubleshooting table and ready-made questions for an AI helper.
- `scripts/make_guide_figures.py` and `scripts/guide/capture.cjs` retake and annotate the
  guide screenshots from the real editor.
- `.gitattributes`: `.bat`/`.txt` files keep Windows line endings; map files are never
  converted.
- `tests/data/real/`: owner-supplied measured data (a Si + 3C-SiC area as an Oxford `.ctf`
  crop, with X/Y shifted to start at 0, and the matching OIM `.ang`) with an assumed annotation, and
  `tests/test_real_data.py`, which pins reading, byte-identical round trips and corrections
  for both formats.
- README section *Working over several sittings*; the browser journey now continues a
  loaded session (adds a region, saves again, reloads).
- EDAX/TSL `.ang` input and output (SPECIFICATIONS.md §4a, R-ANG-1…5): `ang.py` reads the
  `#` header and data into the same `CtfFile` structure; the export rewrites only the
  right-aligned Phase field, keeps the `.ang` format and name `<stem>_phasecorrected.ang`.
  Square grids only; hexagonal grids and ambiguous single-phase files are refused.
  `mapfile.read_map` chooses the reader by content (server, CLI, editor).
- Background layers for `.ang`: image quality (IQ), confidence index (CI) and Fit; IPF-Z and
  Euler colours from radians.
- `tests/test_ang.py`, `.ang` cases in `test_api.py`, `test_cli_and_imaging.py` and the
  browser journey (62 checks).

### Fixed
- The last edit before closing the page or opening another map could miss the browser
  autosave (it was written 400 ms after the edit). It is now written at once.

### Changed
- Editor buttons read *Open map…* and *Export corrected file*; the open dialog accepts
  `.ctf` and `.ang`.
- `ctf.build_map` now holds the data parsing and grid mapping shared by both readers.
- `info` prints the format and labels phase symmetry generically.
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
