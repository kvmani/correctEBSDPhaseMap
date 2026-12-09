# AGENTS.md: working contract for this repository

This file tells agents (Claude, Codex, Gemini, …) and people how to work on
**EBSD Phase Corrector**. Read all of it before changing anything. It is the only
agent-instruction file: `CLAUDE.md` just points here.

**What the tool does.** It corrects the phase ids in an EBSD map whose phases indexing
cannot tell apart, typically two FCC phases whose lattice parameters differ by under 1 %.
A person draws polygons on the map and says which phase each one is. The tool then
rewrites the `.ctf` (Oxford) or `.ang` (EDAX/TSL) file so that the Phase field is the only thing that changes. Corrected
maps go into phase fractions, grain statistics and publications. **Treat it as a measuring
instrument:** a wrong phase id that nobody notices is worse than a refusal.

## 1. Read first

1. `SPECIFICATIONS.md`: what the tool must do. It contains the numbered requirements
   (R-…) and the invariants (INV-…) that you must not break.
2. `docs/ARCHITECTURE.md`: how the code is organised and why. Read it before you move
   responsibilities between modules.
3. `docs/session.schema.json`: the session file contract.
4. `docs/development/active_task_progress.md`: the progress ledger. It records current
   work, decisions and next steps.

## 2. Cardinal rules

These outrank speed and tidiness. A change that breaks one of them is a defect, even if
every test passes.

1. **Only the Phase field changes.** An export must be identical to the input file except
   for the Phase field of rows whose phase changed. This covers the header, the column
   order, separators, number text, line endings (CRLF/LF) and Latin-1 bytes.
   - Never reformat, re-serialise or "clean" a map file. Exporting with no edits must
     reproduce the input exactly.
   - Map files are read only in `src/ebsd_phasefix/ctf.py` (`.ctf`, plus the shared grid
     checks in `build_map`) and `src/ebsd_phasefix/ang.py` (`.ang`); `mapfile.read_map`
     picks one by content. Writing lives only in `CtfFile.write_bytes`. No other module
     parses or writes map text.
2. **One pixel rule, two identical implementations.** A pixel belongs to a polygon when its
   centre (i + 0.5, j + 0.5) is inside it, by the even-odd rule.
   - The rule exists in `src/ebsd_phasefix/regions.py` (authoritative, used for export) and
     in `src/ebsd_phasefix/web/static/js/raster.js` (live preview). Both must perform the
     same floating-point operations in the same order.
   - If you change one, change the other **in the same commit** and run
     `tests/test_js_parity.py`.
   - The export endpoint compares the browser's hash with its own and refuses on a
     mismatch. Never remove or weaken that check.
3. **Rows are matched by X/Y coordinates, never by line position.** Grid cells with no
   data row are never written. Non-indexed points (phase 0) are only changed when the user
   opts in.
4. **Refuse rather than guess.** If a file cannot be read faithfully (hexagonal grid,
   duplicate coordinates, unknown phase ids, malformed rows), raise `CtfError` with a
   message a materials scientist understands. Do not add silent fallbacks, and do not
   "best effort" a scientific step.
5. **Never overwrite measured data.** The CLI refuses to write over its input, and the
   browser only downloads new files. Keep it that way.
6. **Every edit is undoable.** Any state change in the editor (regions, phases, order,
   rules, loading a session) goes through `commit()` in `main.js`, so that undo/redo and
   autosave see it.
7. **Local and self-contained.** The tool needs no internet, no CDN and no build step. The
   frontend is plain ES modules. Do not add a JS bundler or framework, and do not add any
   runtime dependency beyond those in `pyproject.toml` without the owner's agreement.
8. **Be honest.** Report a check as passed only if you ran it and saw it pass. If you
   skipped a check, record that and the reason. Never weaken, skip or delete a test to make
   it pass.

## 3. Repository map

| Path | Responsibility |
| --- | --- |
| `src/ebsd_phasefix/ctf.py` | Parse `.ctf` → arrays; shared grid mapping (`build_map`); write back by changing only the Phase field |
| `src/ebsd_phasefix/ang.py` | Parse EDAX/TSL `.ang` into the same `CtfFile` (Euler in radians, right-aligned phase field) |
| `src/ebsd_phasefix/mapfile.py` | `read_map`: open a `.ctf` or `.ang`, chosen by content |
| `src/ebsd_phasefix/regions.py` | Session format and validation, pixel rule, applying regions, export report, `phase_hash` |
| `src/ebsd_phasefix/imaging.py` | Display layers (BC, BS, MAD, IPF-Z, Euler); never touches phase data |
| `src/ebsd_phasefix/app.py` | Local FastAPI server: upload, phase bytes, layers, pixel readout, preview, export |
| `src/ebsd_phasefix/cli.py` | `serve`, `apply`, `info`, `demo` |
| `src/ebsd_phasefix/demo.py` | Simulated two-phase FCC map with ground truth and EDS |
| `src/ebsd_phasefix/web/static/js/raster.js` | Browser twin of the pixel rule, plus geometry helpers |
| `src/ebsd_phasefix/web/static/js/viewer.js` | Canvas, pan/zoom, drawing and editing tools |
| `src/ebsd_phasefix/web/static/js/main.js` | State, undo/redo, panels, phase menu, autosave, save/load, export |
| `scripts/make_workflow_figure.py` | Regenerates `docs/workflow.png` and the example annotation |
| `scripts/make_guide_figures.py`, `scripts/guide/capture.cjs` | Retake and annotate the beginner-guide screenshots in `docs/guide/` |
| `scripts/build_offline_bundle.py` | Builds the offline Windows release zip (private Python + pinned wheels) |
| `1_INSTALL.bat`, `2_START_EDITOR.bat`, `START_HERE.txt` | Windows offline install and start (shipped in the release zip; CRLF via `.gitattributes`) |
| `requirements-lock.txt` | Exact dependency versions shipped in the release zip |
| `GETTING_STARTED_WINDOWS.md` | Beginner guide (install, workflow, troubleshooting) |
| `examples/` | The default simulated map and its sessions (generated; see §6) |
| `tests/` | See §5 |
| `tests/data/real/` | Owner-supplied measured data (a Si + SiC crop as `.ctf` and `.ang`), with provenance in its `README.md` |

## 4. Setup and commands

```bash
python -m pip install -e ".[dev]"            # runtime + pytest, httpx, ruff, jsonschema, matplotlib
python -m ebsd_phasefix serve examples/simulated_two_fcc.ctf     # open the editor at http://127.0.0.1:5080/
python -m pytest                              # whole suite, about 15 s
python -m pytest tests/test_regions.py -k rules   # one area
python -m ruff check src tests scripts       # lint (must be clean)
```

Without installing, prefix the commands with `PYTHONPATH=src`. The browser test needs Node.js
with Playwright (`npm install playwright && npx playwright install chromium`). Without it,
the test is skipped, and you must say so when you report the work.

## 5. Testing: what to run for what you touched

| You changed | Run at least |
| --- | --- |
| `ctf.py`, `ang.py`, `mapfile.py` | `tests/test_ctf.py`, `tests/test_ang.py`, `tests/test_real_data.py`, `tests/test_api.py` |
| `regions.py` or `raster.js` | `tests/test_regions.py`, `tests/test_js_parity.py`, `tests/test_api.py` |
| `viewer.js`, `main.js`, `index.html`, `app.css` | `tests/test_browser_e2e.py`, then open the editor and look at it |
| `app.py`, `cli.py`, `imaging.py` | `tests/test_api.py`, `tests/test_cli_and_imaging.py` |
| `demo.py` | the whole suite, then regenerate the examples (§6) |
| any document | `tests/test_docs_and_examples.py` (checks that every path a document names exists) |
| release files (`*.bat`, lock, guide) | `tests/test_docs_and_examples.py`; rebuild the zip with `scripts/build_offline_bundle.py` and test it on Windows |

Run the whole suite before any release, and whenever you are unsure.

Rules for tests:
- **New behaviour comes with a test.** A bug fix comes with a test that fails without the
  fix.
- **UI changes extend `tests/browser/e2e.cjs`.** Drive the UI the way a user does
  (mouse/keyboard), not by calling internals. Reading state through `window.__phasefix` is
  fine for assertions.
- **Use the simulated map as the oracle.** Its ground truth makes "is the corrected map
  right?" a testable question. Prefer it to hand-made expectations.

## 6. Generated files

- `examples/simulated_two_fcc*.{ctf,png}` and `examples/simulated_two_fcc.truth.phasefix.json`
  come from `python -m ebsd_phasefix demo examples/simulated_two_fcc.ctf --truth-session
  examples/simulated_two_fcc.truth.phasefix.json`.
- `docs/workflow.png` and `examples/simulated_two_fcc.annotation.phasefix.json` come from
  `python scripts/make_workflow_figure.py`.
- `tests/test_docs_and_examples.py` fails if the shipped example drifts from the
  generator. Regenerate both sets in the same commit as any `demo.py` change.
- The screenshots `docs/measured.png`, `docs/corrected.png` and `docs/workflow_ui.png` are
  taken from the real editor with Playwright. Retake them when the UI changes visibly.
- `docs/guide/*.png` come from `python scripts/make_guide_figures.py` (needs Node.js with
  Playwright). Retake them when the UI changes visibly, and keep the callouts in step.
- The release zip is never committed: `python scripts/build_offline_bundle.py` writes it to
  `dist/`. When you change a dependency, update `requirements-lock.txt` in the same commit.

## 7. Conventions

- **Python ≥ 3.10.** Type hints on public functions; `ruff` settings live in
  `pyproject.toml` (line length 120).
- **Errors.** Domain errors are `CtfError` / `SessionError`, and the server returns them as
  HTTP 422 with a `detail` message. Messages say what is wrong and what to do about it.
- **JavaScript.** ES modules, no dependencies. Keep raster logic pure (no DOM) so it runs
  in Node for the parity test.
- **UX.**
  - Every tool has a hint in the status bar, a keyboard shortcut and an entry in the help
    dialog (`?`). When you add or change a shortcut, update `index.html` (help),
    `README.md` and `SPECIFICATIONS.md` §6.
  - Wording is for materials scientists: say "points", "phase", "band contrast (IQ)", not
    "pixels array" or "label".
- **Session format.** Changing it means bumping `SESSION_VERSION`, migrating older
  versions on load, updating `docs/session.schema.json`, and adding a test that loads a
  version-1 file.
- **Commits** are small and self-describing (what and why). Keep sources, docs and
  regenerated assets that belong together in one commit. Never commit secrets, real user
  data, virtual environments, caches or test output. The only exception is measured data
  the owner explicitly provides for tests: it goes in `tests/data/real/` with its
  provenance recorded in that folder's `README.md`.
- **Branches.** Work on the branch the task names; if none is named, ask the owner. Never
  force-push or rewrite published history.

## 8. Definition of done

1. The behaviour matches `SPECIFICATIONS.md`, or the specification is updated in the same
   change, with a requirement id, when the owner agreed to new behaviour.
2. The relevant tests (§5) and `ruff` pass, and you saw them pass. Skipped checks are
   stated, with the reason.
3. For UI work, you looked at the result in a browser (screenshot) and found no console
   errors.
4. README, help dialog, specification and architecture notes are still true.
5. The ledger `docs/development/active_task_progress.md` records what was done, the test
   evidence and the next step, so a new session can resume without the chat.
6. `CHANGELOG.md` has an entry under *Unreleased*.

## 9. Known pitfalls

- **`np.fromstring(sep=" ")` parses the whole data block quickly.** On a bad token it
  raises `ValueError` or stops early. `read_ctf` then re-scans line by line for a precise
  message. Keep that fallback.
- **`PointerEvent.detail` is not a reliable click count in Chromium.** `viewer.js` detects
  double-clicks itself (time and distance).
- **The document-level `pointerdown` that closes the phase menu runs in the capture
  phase.** Otherwise it would close the menu that the same click just opened.
- **Large maps (more than 1 M points).** While dragging, `recompute(true)` refreshes only
  the overlay. The tables update on commit. Keep per-frame work linear in the number of
  points and free of allocation-heavy structures (use `Uint32Array` histograms, not
  `Map`s).
- **Autosave is debounced (400 ms).** Anything that leaves the map (closing the page,
  opening another file) must call `flushAutosave()` first, or the last edit is lost.
- **The simulated map uses `numpy.random.default_rng`.** If a numpy upgrade changes a
  random stream, the example-equality test fails. Regenerate the examples (§6) rather than
  loosening the test.
