# EBSD Phase Corrector

Correct the **phase assignment** of an EBSD map whose phases EBSD cannot tell apart.
The tool is built for two (or three) closely related phases that are both FCC with slightly
different lattice parameters. The indexing software then assigns them more or less at
random, point by point. You know from chemistry (EDS/WDS, etching, prior knowledge) which
areas are which phase. You draw those areas as polygons, say which phase each one is, and
export the same file, Oxford `.ctf` or EDAX/TSL `.ang`, with corrected phase ids.

## The workflow on simulated data

![workflow](docs/workflow.png)

Every panel comes from the real pipeline (`python scripts/make_workflow_figure.py`):

- **(a)–(d) Input.**
  - (a) The simulated ground truth.
  - (b) The phase map as the software indexed it: 42 % of indexed points have the wrong
    phase, because two FCC phases with Δa < 1 % look the same to EBSD.
  - (c) Band contrast (IQ), which shows the grains.
  - (d) An EDS Cu map, which shows the chemistry.
- **(e) Annotation.** The Cu-rich grains are outlined; everything outside is set to
  Austenite.
- **(f) Corrected map**, read back from the exported `.ctf`.
- **(g) Changed points**: the only rows whose Phase field was rewritten.
- **(h) Result.** Accuracy rises from 58.1 % to 98.3 %.

Most of the remaining errors are Cu points in thin gaps between *neighbouring* traced
outlines; the rule then sets them to Austenite. Trace a whole colony as one outline
rather than grain by grain.

The same steps in the editor:

![workflow in the editor](docs/workflow_ui.png)

## Guarantees

- **Only the Phase field changes.** The exported file (`.ctf` or `.ang`) keeps the header, column order,
  separators, number formatting, line endings (CRLF or LF) and every other field
  byte for byte. Only the rows whose phase changes are touched. Exporting with no changes
  reproduces the original file exactly.
- **What you see is what is written.** The browser preview and the exported file use the same
  pixel rule, implemented once in JavaScript and once in Python, and checked to agree
  bit for bit by the tests. On every export the server recomputes the corrected map and
  compares it with the browser's. If they differ, nothing is exported.
- **Rows are matched by their X, Y coordinates**, not by their position in the file. Grid
  cells with no data row are never written.
- **Non-indexed points (phase 0) stay non-indexed** unless you tick *Also give a phase to
  non-indexed points*. Their Euler angles are 0, so they are left alone by default.
- **Euler angles, MAD, BC, BS and all other columns are never changed.** Both phases are
  FCC, so an orientation stays valid when the phase id changes.

## Install and run

**On a Windows computer without internet (beginners start here):** use the release zip
`EBSD-Phase-Corrector-<version>-windows-offline.zip`. It contains its own Python and every
dependency. Follow [GETTING_STARTED_WINDOWS.md](GETTING_STARTED_WINDOWS.md): extract, double-click
`1_INSTALL.bat`, then `2_START_EDITOR.bat`. Maintainers build the zip with
`python scripts/build_offline_bundle.py` (needs internet once).

**With Python already installed:**

```bash
python -m pip install -r requirements.txt          # numpy, pillow, fastapi, uvicorn, python-multipart
PYTHONPATH=src python -m ebsd_phasefix serve my_map.ctf
```

This opens <http://127.0.0.1:5080/> in your browser with the map loaded. You can also open or
drop any other `.ctf` or `.ang` file in the page. Alternatively, `python -m pip install .` provides an
`ebsd-phasefix` command. Everything runs on your computer; files are not uploaded anywhere.

To try it without data, use the simulated two-phase FCC map shipped in `examples/`:

```bash
PYTHONPATH=src python -m ebsd_phasefix serve examples/simulated_two_fcc.ctf
```

Then use **Add reference image (EDS…)** with `examples/simulated_two_fcc_eds_Cu.png` to see
the "chemistry".

## Workflow

1. **Look.** Set *Background* to band contrast (IQ), band slope, MAD, IPF-Z (cubic) or Euler
   colours. You can also add a **reference image** of the same area, for example an EDS
   element map. Set the *Opacity* of the phase colours so you see both. `M` flips between
   measured and corrected colours, and `O` turns the colours off.
2. **Draw** a region around an area of known phase:
   - **Polygon** (`P`): click the corners, or hold the button and trace. Close with a
     double-click, `Enter`, or by clicking the first corner.
   - **Freehand** (`L`): draw while holding the button.
   - **Rectangle** (`R`): drag a box.

   When the region closes, a menu asks which phase it is. Click a phase or press its number.
3. **Adjust** with **Select** (`V`):
   - Drag a corner to move it.
   - Drag an edge to add a corner.
   - Right-click (or `Alt`+click) a corner to remove it.
   - Drag the region to move it; the arrow keys nudge it by 1 pixel (`Shift` + arrow: 10).

   Click a region to change its phase. `Del` deletes it.
4. **Overlaps and holes.** Where regions overlap, the one higher in the *Regions* list wins.
   Change the order with ▲ ▼ or `[` `]`. A region set to **Measured (restore)** cuts a hole
   that keeps the measured phase.
5. **Shortcut for a matrix phase.** Set *Outside all regions* to the matrix phase. You then
   only need to draw the other phase. Trace whole colonies as one outline; gaps between
   neighbouring outlines fall to the rule.
6. **Undo / redo** (`Ctrl+Z`, `Ctrl+Y`) covers every change: drawing, editing, phase
   choices, order, rules and loading a session.
7. **Export** (`Ctrl+E`) downloads `<name>_phasecorrected.ctf` (or `.ang`, matching the input). A message reports how many
   points changed from which phase to which.
8. **Save session** (`Ctrl+S`) downloads the regions and rules as `<name>.phasefix.json`.
   Load it again later to continue. Work is also autosaved in the browser for each file,
   identified by its SHA-256, and offered back when you reopen the same file.

Press `?` in the app for the full list of shortcuts.

### Working over several sittings

A large map rarely gets annotated in one go. Two mechanisms keep the work:

- **Session file (the durable record).** *Save session* (`Ctrl+S`) writes every region,
  its name and phase, the overlap order and the rules to `<name>.phasefix.json`. Next time,
  open the **original measured file** and use *Load session* (or drop the `.json` on the
  page). Everything comes back as it was, region ids included; keep drawing and save again.
  Loading can be undone. Keep the session next to the map file, and save under a new name
  if you want to keep intermediate states.
- **Browser autosave (the safety net).** Every change is also stored in this browser for
  this file (identified by its SHA-256, not its name). Reopening the same file offers the
  work back. It is written immediately when you close the page or open another map. It
  stays in this browser only, so it does not replace the session file.

Always continue on the original measured file, not on an exported `_phasecorrected` file:
the export is the result, the session is the work. `ebsd-phasefix apply` recreates the
export from the original file and the latest session at any time.

## Command line

```bash
ebsd-phasefix serve [map.ctf|map.ang ...] [--port 5080] [--host 127.0.0.1] [--no-browser]
ebsd-phasefix info map.ang                     # size, step, phases and point counts (.ctf or .ang)
ebsd-phasefix apply map.ctf session.json [-o out.ctf] [--ignore-sha]   # output keeps the input's format
ebsd-phasefix demo out.ctf [--width 240 --height 180 --grains 110 --seed 7] [--truth-session truth.json]
```

`apply` reproduces an export without the browser. It refuses a session drawn on a
different file unless you pass `--ignore-sha`, and it never overwrites the input file.

## Simulated test data

`ebsd-phasefix demo` writes a realistic test case:

- A Voronoi grain structure with "Austenite" (a = 3.590 Å) and a "Cu-rich FCC" phase
  (a = 3.620 Å, both Fm-3m). The second phase forms colonies of whole grains.
- Measured phases are biased coin tosses per grain, so about 40 % of the indexed points
  are wrong. This is the situation the tool is meant for.
- About 11 % of the points are not indexed: many grain-boundary points, random points and a
  contamination patch.
- Per-grain orientations with small scatter. Band contrast drops at boundaries and is
  slightly higher in the second phase.
- A ground-truth image (`_truth.png`), a simulated noisy, blurred EDS Cu map
  (`_eds_Cu.png`) and, on request, a session that assigns every grain correctly.

`examples/` contains one generated with the defaults.

## Tests

```bash
python -m pip install -e ".[dev]"
python -m pytest            # whole suite, about 15 s
python -m ruff check src tests scripts
```

| File | What it checks |
| --- | --- |
| `tests/test_ctf.py` | Parsing and byte-identical round-trips: tab and space separators, CRLF and LF, rows in any order, missing grid cells, non-ASCII bytes, 3 phases. Only the Phase field of changed rows differs. Malformed files are refused with a reason. |
| `tests/test_ang.py` | EDAX/TSL `.ang`: the simulated map written as OIM would must read as the same map, round-trip byte for byte, and change only the right-aligned Phase field (line lengths unchanged), with the same corrections as the `.ctf`. Hexagonal grids, duplicate or undefined phases, single-phase phase-0 files and malformed rows are refused. |
| `tests/test_real_data.py` | Owner-supplied measured data (`tests/data/real/`): the same Si + SiC area as `.ctf` and as an OIM `.ang`. Both read as the same points (phases, IQ = BC, Euler angles, Fit = MAD), round-trip byte for byte, and give the same correction from an assumed session, changing only Phase fields. |
| `tests/test_regions.py` | The pixel rule against an independent brute-force test on random concave and self-intersecting polygons. Overlap order, *measured* holes, unassigned regions, phase-0 and missing-cell rules, *outside all regions*. The ground truth is recovered exactly from correct polygons, both with full annotation and with the matrix shortcut. Session validation. |
| `tests/test_js_parity.py` | Runs the browser's `raster.js` in Node: spans for 300 random polygons, and the whole corrected map, hash and per-region counts for a 115-region session. All must equal the Python results exactly. |
| `tests/test_api.py` | Upload, phase bytes, image layers, pixel readout, export (checked against the ground truth), refusal on a browser/server mismatch, bad files and sessions. |
| `tests/test_cli_and_imaging.py` | `demo` / `info` / `apply` end to end, overwrite and foreign-session refusal, IPF colours of `<001>`, `<101>` and `<111>`. |
| `tests/test_docs_and_examples.py` | The session JSON schema; that the shipped example still equals the generator's output; that every path named in the documents exists; the workflow-figure script. |
| `tests/test_browser_e2e.py` | Drives the real UI in Chromium (Playwright for Node). Covers every tool, corner editing, moving, nudging, undo and redo, the keyboard, overlap order, rules, display toggles, the reference image, save, export, autosave restore after reload, loading a session in a fresh profile and continuing it (new region, saved again, autosave after reload), and opening, editing and exporting an `.ang` map. The exported file must equal the Python core's output byte for byte. Skipped if Node Playwright is missing. |

Performance (1400 × 1000 points, 91 MB file): reading takes 2.4 s and writing 1 s. Redrawing
while dragging a corner with 30 regions takes about 50 ms.

## For contributors and agents

| Document | Contents |
| --- | --- |
| [AGENTS.md](AGENTS.md) | Working contract: cardinal rules, commands, which tests to run, definition of done, pitfalls |
| [SPECIFICATIONS.md](SPECIFICATIONS.md) | Requirements (R-…) and invariants (INV-…), with a traceability matrix to the tests |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Data flow, module responsibilities, design decisions, extension points |
| [docs/session.schema.json](docs/session.schema.json) | JSON Schema of session files |
| [docs/development/active_task_progress.md](docs/development/active_task_progress.md) | Progress ledger |
| [CHANGELOG.md](CHANGELOG.md) | Changes per version |
| [GETTING_STARTED_WINDOWS.md](GETTING_STARTED_WINDOWS.md) | Beginner guide: offline install on Windows and the whole workflow, with screenshots |

## Layout

```
src/ebsd_phasefix/
  ctf.py        read / rewrite .ctf (only the Phase field changes); grid mapping shared with ang.py
  ang.py        read EDAX/TSL .ang into the same structure (written by the same writer)
  mapfile.py    read_map: open .ctf or .ang, chosen by content
  regions.py    session format, pixel rule, applying regions, export report
  imaging.py    background layers (BC, BS, MAD / IQ, CI, Fit; IPF-Z, Euler)
  app.py        local FastAPI server
  cli.py        serve / apply / info / demo
  demo.py       simulated two-phase FCC map
  web/          the editor (plain ES modules, no build step)
    static/js/raster.js   pixel rule, mirrored from regions.py
    static/js/viewer.js   canvas, pan/zoom and region tools (adapted from OnlineAnnotator)
    static/js/main.js     panels, phase menu, undo/redo, autosave, export
1_INSTALL.bat, 2_START_EDITOR.bat   Windows offline install / start (release zip)
requirements-lock.txt               exact versions shipped in the release zip
scripts/build_offline_bundle.py     builds the offline Windows zip
scripts/make_guide_figures.py       retakes the annotated screenshots in docs/guide/
```

## Limits

- Oxford / HKL Channel 5 `.ctf` and EDAX/TSL `.ang` files on a square grid. Hexagonal grids
  and binary formats (`.h5oina`, `.osc`) are not supported yet. Single-phase `.ang` files
  that write phase 0 for indexed points are refused (nothing to correct, and ambiguous).
- Reference images are display aids only. They must cover exactly the mapped area; they are
  stretched to it and a warning appears if the aspect ratio differs.
