# Active task progress (ledger)

This is the resumable record of work in progress. Update it before long work and in the
same commit as the work it describes. Newest entries go first. A new session must be able
to continue from this file and the git history alone.

Template for a new entry:

```
## YYYY-MM-DD: <goal>
- Owner / agent:
- Plan:
- Done (commits):
- Evidence (commands run, results):
- Decisions:
- Blockers / open questions:
- Next step:
```

---

## 2026-12-09: Release 0.2.0, offline Windows bundle and beginner guide

- **Done:**
  - `1_INSTALL.bat` / `2_START_EDITOR.bat` / `START_HERE.txt`: install from bundled wheels into
    a private Python (no internet, no admin rights), start the editor.
  - `requirements-lock.txt` (exact versions; the full suite passes with them).
  - `scripts/build_offline_bundle.py`: `git archive` + Python 3.13.17 (NuGet "python"
    package, a full CPython; python.org was unreachable from the build machine) + win_amd64
    wheels, with a Windows-marker dependency closure check. Output in `dist/` (not committed).
  - `GETTING_STARTED_WINDOWS.md` with 14 annotated images in `docs/guide/`
    (`scripts/make_guide_figures.py`, taken from the real editor on the practice crop).
  - `.gitattributes` (CRLF for `.bat`/`.txt`, map files binary), R-DIST-1/2, version 0.2.0.
  - Tests: `test_release_files`, `test_beginner_guide_images_and_paths_exist`.
- **Evidence:** see the commit message; the install procedure (`pip install --no-index
  --find-links` + `info` + serve) was run on Linux with Linux wheels.
- **Not verified:** the `.bat` files have not been run on a real Windows machine (no Windows
  here). First student install is the real test; collect any error text.
- **Next step:** feedback from the first Windows install; then SPECIFICATIONS.md §10.

## 2026-12-08: Work over several sittings; real test data in the repository

- **Owner / agent:** owner request, implemented by Claude Code.
- **Finding:** multi-sitting work was already supported (session files: Save/Load, ids and
  rules kept; per-file browser autosave). Gap found by a new browser check: autosave is
  debounced 400 ms, so an edit made just before closing the page or opening another map
  could be lost. Fixed with `flushAutosave()` on `pagehide` / `beforeunload`, before
  opening another map, and on save. The check failed before the fix and passes after.
- **Done:** e2e continuation checks (65 checks); README section; R-UI-15/16 wording;
  `tests/data/real/` (owner-approved: `.ctf` crop + unchanged OIM `.ang` + assumed
  session, provenance README) and `tests/test_real_data.py`; AGENTS.md exception for
  owner-supplied test data.
- **Evidence:** `python -m pytest`: 99 passed, 0 skipped. `ruff`: clean.
- **Next step:** owner review.

---

## 2026-12-08: EDAX/TSL `.ang` support, tested on the owner's real data

- **Owner / agent:** owner request ("add the .ang reader and test on cropped data"),
  implemented by Claude Code.
- **Done:** `src/ebsd_phasefix/ang.py`, `mapfile.py`; `ctf.build_map`, `_replace_aligned`,
  `CtfFile.format / euler_unit / euler_degrees()`; imaging layers `iq`, `ci`, `fit`; server,
  CLI and editor accept `.ang`; SPECIFICATIONS §4a (R-ANG-1…5), ARCHITECTURE D9, AGENTS,
  README, CHANGELOG.
- **Evidence:**
  - `python -m pytest`: 91 passed, 0 skipped (incl. browser journey, 62 checks).
    `ruff check src tests scripts`: clean.
  - Real data (owner's, not committed at the time; a crop was added later with approval, see the entry above): a Si + 3C-SiC map, 292 × 248
    `.ctf`, and an OIM-cropped `.ang` of 76 × 83 rows (header says `NROWS: 84`, so 76
    cells are reported missing). Both read without error; unedited exports are
    byte-identical. The `.ang` crop's IQ equals the `.ctf` BC exactly at offset (26, 80),
    and its measured phases equal the `.ctf`'s on all 6,308 rows. Applying the same
    assumed SiC outlines (thresholded band contrast, shifted by the offset) changed 1,691
    rows; the corrected `.ang` equals the corrected `.ctf` on the crop, every changed line
    keeps its length, and only the Phase field differs. Browser export == CLI export,
    byte for byte, for both files.
- **Decisions:** `.ang` reuses `CtfFile` and its writer (D9). Format chosen by content,
  not extension. Phase 0 = not indexed; single-phase `.ang` files using phase 0 are
  refused as ambiguous.
- **Not covered:** `.oim` / `.osc` binary files and the OIM `.txt` export are refused with
  a clear message; hexagonal `.ang` grids are refused.
- **Next step:** owner review; then grain tools (roadmap).

---

## 2026-12-07: Workflow figures and contributor documentation

- **Owner / agent:** owner request, implemented by Claude Code.
- **Goal:** illustrate the whole workflow on simulated data; add AGENTS.md,
  SPECIFICATIONS.md, an architecture note, a session schema, this ledger and a changelog;
  publish to `main`.
- **Done:**
  - `scripts/make_workflow_figure.py` → `docs/workflow.png`. It runs the real pipeline
    (simulate → simulated hand annotation → `correct_ctf` → read the exported bytes back).
  - `docs/workflow_ui.png`: four real editor screenshots (Playwright).
  - `examples/simulated_two_fcc.annotation.phasefix.json`.
  - `docs/session.schema.json`.
  - `tests/test_docs_and_examples.py`: schema, example drift, paths named in the
    documents, figure script.
- **Evidence:**
  - Workflow numbers on the default demo: 58.1 % of indexed points correct as indexed,
    98.27 % after the annotation. 16,220 rows rewritten; 666 points remain wrong, of
    which 596 are Cu points left in thin gaps between neighbouring traced outlines that
    the "outside → Austenite" rule filled.
  - `python -m pytest`: 73 passed, 0 skipped (the Playwright journey ran); `ruff check src tests scripts`: clean.
- **Decision:** the remaining-error caption was first written as "all at traced edges".
  Checking showed only 141 of 666 errors are within 2 px of a phase boundary; the real
  cause is the gaps. The caption was changed to say that, and SPECIFICATIONS.md §10 lists
  "merge adjacent polygons" as a planned extension.
- **Next step:** owner review. Candidate work is in SPECIFICATIONS.md §10.

## 2026-12-07: First version of the tool

- **Done:** commit `19c64f3`.
  - CTF reader/writer that changes only the Phase field.
  - Region model with the pixel-centre rule in Python and JavaScript.
  - FastAPI server and browser editor (Polygon, Freehand, Rectangle, Select/edit; phase
    menu; undo/redo; autosave; sessions; export with a hash check).
  - CLI (`serve`, `apply`, `info`, `demo`).
  - Simulated two-phase FCC data.
  - 64 tests, including a Playwright journey.
- **Evidence:**
  - `python -m pytest`: 64 passed; `ruff`: clean.
  - Benchmark (R-NF-1), 1400 × 1000 points (91 MB): read 2.4 s, correct and write 1.0 s,
    IPF layer 0.37 s. Browser: `applySession` 31 ms with 30 regions; full refresh
    including the overlay 52 ms.
- **Decisions:** D1–D8 in `docs/ARCHITECTURE.md`.
