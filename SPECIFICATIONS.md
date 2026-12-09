# EBSD Phase Corrector: Specifications

Version 0.2.0. This document describes what the tool must do. `docs/ARCHITECTURE.md`
describes how it does it.

Keywords:
- **MUST** / **MUST NOT**: required.
- **SHOULD**: expected unless there is a recorded reason not to.
- **MAY**: optional.

Every requirement has an id (R-…, INV-…). Tests and commits refer to these ids. §9 maps
each requirement to the tests that check it. Requirements change only with the owner's
agreement, in the same commit as the code.

## 1. Problem and scope

EBSD indexing compares measured Kikuchi patterns with simulated ones. Two phases with the
same crystal structure and nearly the same lattice parameter give practically identical
patterns. A typical case is two FCC phases with Δa/a < 1 %, such as an austenitic matrix and
a Cu-rich FCC phase. For these, the acquisition software assigns phase ids at random, so
the phase map becomes noise. Their chemistry differs, however, and EDS/WDS or other
evidence shows which areas are which.

The tool lets a user:
1. see the measured map together with microstructural and chemical clues;
2. outline regions and give each one its true phase;
3. export the same file (`.ctf` or `.ang`) with corrected phase ids.

**In scope:**
- Oxford Instruments / HKL Channel 5 `.ctf` files on a square grid, with 1–254 phases.
- EDAX/TSL OIM `.ang` files on a square grid (`SqrGrid`), with 2–254 phases (§4a).
- One user at a time, working locally on their own computer.

**Out of scope (for now):**
- Hexagonal grids.
- `.h5oina`, `.osc` and other binary formats.
- Automatic segmentation.
- Changing orientations.
- Multi-user servers.

## 2. Terms

| Term | Meaning |
| --- | --- |
| Point / pixel | One grid cell (i, j). It covers [i, i+1] × [j, j+1] in image coordinates and corresponds to at most one data row |
| Measured phase | The Phase field as written by the acquisition software. 0 = not indexed |
| Region | A polygon (≥ 3 corners) in image coordinates, with an assignment |
| Assignment | A phase id (0 … N), *unassigned* (`null`, no effect) or *measured* (restore the measured phase) |
| Session | The ordered regions plus the rules (§5) for one map |
| Eligible point | A point that the rules may change (R-RULE-3) |

## 3. Invariants (must always hold)

- **INV-1. Only the Phase field changes.** The exported file is byte-identical to the
  input except for the Phase field of the data rows whose phase changed. This covers
  header lines, column order, separators, numeric text, trailing whitespace, line endings
  and non-ASCII (Latin-1) bytes.
- **INV-2. Identity round-trip.** Exporting with no effective changes reproduces the input
  file byte for byte.
- **INV-3. Preview equals export.** The phase map that the editor displays as "corrected"
  is exactly the one written. The server MUST recompute it from the session and MUST
  refuse the export (HTTP 409, nothing written) if its hash differs from the browser's.
- **INV-4. Coordinate mapping.** Data rows are mapped to grid cells by their X/Y
  coordinates and the step size, never by line order.
- **INV-5. Missing cells.** Grid cells without a data row are never written and never
  invented.
- **INV-6. Other columns untouched.** Euler angles, MAD, BC, BS, Bands, Error (`.ctf`),
  IQ, CI, SEM signal, Fit (`.ang`) and every other column are never modified.
- **INV-7. Measured data is preserved.** The input file is never overwritten.
- **INV-8. Determinism.** The same file and the same session always give the same output
  bytes, in the browser and from the CLI.

## 4. Input: the `.ctf` file

- **R-CTF-1.** The first line MUST be `Channel Text File`. Header `key<TAB>value` lines are
  read into a dictionary. The phase table follows `Phases<TAB>N`. Each phase line is
  `a;b;c  α;β;γ  Name  Laue  SpaceGroup …`, and phase ids are 1…N in table order.
- **R-CTF-2.** The data starts after the column-header line, whose first word is `Phase`
  and which contains `X` and `Y`. Fields may be separated by tabs or spaces. Line endings
  may be CRLF or LF. Blank lines are ignored.
- **R-CTF-3.** The step size comes from `XStep` / `YStep`, or failing that from the
  coordinates. The grid size is the larger of `XCells` / `YCells` and the extent of the
  coordinates.
- **R-CTF-4.** The tool MUST refuse the file with a specific, human-readable message when:
  - the first line is not `Channel Text File`;
  - there is no column-header line, or no Phase/X/Y column;
  - a row has the wrong number of fields or a non-numeric field;
  - phase values are not non-negative integers, or use ids the header does not define;
  - two rows have the same position;
  - coordinates are off the square grid (for example a hexagonal grid);
  - the file has more than 254 phases.
- **R-CTF-5.** Missing grid cells are allowed. The tool MUST report them as a warning and
  shows them as empty.

## 4a. Input: the `.ang` file (EDAX/TSL OIM)

The format is recognised by content, not by file name: a first line `Channel Text File`
means `.ctf`, a first line starting with `#` means `.ang`; anything else is refused with a
message naming both formats. Exports keep the input's format and extension.

- **R-ANG-1.** Header lines start with `#`. Each `# Phase N` block defines phase id N, with
  `MaterialName`, `Symmetry` and `LatticeConstants`. Ids come from N, not from block order.
  Step and size come from `XSTEP` / `YSTEP` / `NCOLS_ODD` / `NROWS`, or failing that from
  the coordinates (as R-CTF-3).
- **R-ANG-2.** Data rows are whitespace-separated: `phi1 PHI phi2 x y IQ CI Phase` (Euler
  angles in radians), optionally followed by `SEM Fit` and further columns. Phase 0 means
  not indexed.
- **R-ANG-3.** The Phase field is rewritten right-aligned in its column, so every other
  column keeps its position (INV-1). A longer id takes the spaces before it, keeping at
  least one; if there is no room the export is refused.
- **R-ANG-4.** The tool MUST refuse the file, with a specific message, when: no header
  lines start with `#`; the grid is not `SqrGrid`; no phase is defined, or one is defined
  twice; a single-phase file uses phase 0 (OIM's "phase 0 = the one phase" convention makes
  it unclear which points are indexed); or any R-CTF-4 data check fails (field count,
  non-numeric values, unknown phase ids, duplicate positions, off-grid coordinates).
- **R-ANG-5.** Points with phase 0 and a positive confidence index are reported as a
  warning (they are treated as not indexed). Missing grid cells are handled as R-CTF-5.

## 5. Corrections: regions and rules

- **R-REG-1 (pixel rule).** A point (i, j) lies in a polygon when (i + 0.5, j + 0.5) is
  inside it by the even-odd rule. Implementation:
  - for each row whose centre y lies in [ymin, ymax), find the crossings of the edges
    with y, using half-open edges (`(y0 <= yc) != (y1 <= yc)`);
  - sort the crossings and fill between them in pairs;
  - columns run from `ceil(xa − 0.5)` to `ceil(xb − 0.5) − 1`, clipped to the map.

  Self-intersecting and concave polygons are allowed.
- **R-REG-2.** Regions are applied in list order: a later region overrides an earlier one
  where they overlap. The editor shows the list with the highest priority at the top.
- **R-REG-3.** Assignments:
  - a phase id (0 … N) sets that phase;
  - `null` has no effect;
  - `"measured"` restores the measured phase, for example to cut a hole.
- **R-RULE-1.** `options.unannotated`: `null` keeps the measured phase outside all regions.
  A phase id sets every eligible point outside all regions to that phase. It is applied
  before the regions.
- **R-RULE-2.** `options.include_unindexed` defaults to `false`. When it is false, points
  whose measured phase is 0 are never changed.
- **R-RULE-3.** A point is eligible when it has a data row and either its measured phase
  is not 0 or `include_unindexed` is true.
- **R-SES-1 (session file).** The session file is JSON as defined in
  `docs/session.schema.json`, with `format = "ebsd-phasefix-session"` and `version = 1`. It
  carries the map's name, SHA-256 and size. On load:
  - a size mismatch is refused;
  - a SHA mismatch requires explicit confirmation (browser) or `--ignore-sha` (CLI).
- **R-SES-2.** Unknown phase ids, fewer than 3 corners and non-finite coordinates are
  refused with the number of the offending region. Unknown extra keys (for example
  `display`) are ignored.
- **R-SES-3.** Newer session versions are refused. A future version bump MUST migrate
  older files on load.

## 6. Editor (browser UI)

**Viewing**
- **R-UI-1.** A `.ctf` or `.ang` file can be opened with *Open map…*, by drag and drop, or from the
  `serve` command line. The header shows the name, size, step and number of phases.
- **R-UI-2.** Background choices: band contrast (IQ), band slope, MAD (`.ctf`); image
  quality (IQ), confidence index (CI), Fit (`.ang`); IPF-Z for cubic crystals (red = ⟨001⟩, green = ⟨101⟩, blue = ⟨111⟩), Euler colours, or none.
  - **R-UI-2a.** The user can add reference images, such as EDS maps. These are display
    only, stretched to the map extent, with a warning when the aspect ratio differs by
    more than 2 %.
- **R-UI-3.** Phase colours are overlaid on the background:
  - the overlay shows corrected or measured phases, or is off (`M` and `O` toggle it);
  - opacity, brightness and contrast are adjustable;
  - the colour of each phase can be edited.
- **R-UI-4.** Zoom with the scroll wheel (around the cursor), `+` / `−` and fit (`F`).
  Pan with Space + drag, the middle button, the Pan tool, or by dragging empty space with
  Select.

**Drawing tools**
- **R-UI-5 Polygon (`P`).**
  - Click to place corners, or hold the button and drag to trace.
  - Close the polygon with a double-click, `Enter`, or a click on the first corner.
  - `Backspace` removes the last corner; `Esc` cancels.
- **R-UI-6 Freehand (`L`).** Drag around an area; releasing the button closes it. The
  path is simplified (Ramer–Douglas–Peucker, 1.5 screen px) into editable corners.
- **R-UI-7 Rectangle (`R`).** Drag a box. The result is a four-corner polygon.
- **R-UI-8.** Closing a region opens the phase menu at the cursor. The menu lists every
  phase with its number key, plus *Not indexed (0)*, *Measured (restore)* (`K`),
  *Unassigned* (`U`) and *Delete* (`Del`).

**Editing (Select tool, `V`)**
- **R-UI-9.** Corners and region:
  - clicking a region selects it and opens the phase menu; `Alt`+click selects the
    region underneath;
  - drag a corner to move it, or drag an edge to add a corner there;
  - right-click or `Alt`+click a corner to remove it (a region keeps at least 3);
  - drag the region to move it; arrows nudge it by 1 px, `Shift` by 10 px, and a burst
    of nudges counts as one undo step.
- **R-UI-10.** Number keys, `K` and `U` assign a phase to the selected region. `Del`
  deletes it. `[` / `]` lower or raise its priority. `Tab` cycles through the regions and
  centres the view on each one.

**Panels**
- **R-UI-11.** The region list shows each region's name (double-click to rename), its
  assignment, and the number of points it actually sets. It also has buttons to raise,
  lower and delete; a right-click opens the phase menu.
- **R-UI-12.** The phase table shows measured → corrected fractions for every phase,
  including phase 0, and the number of points that will change.
- **R-UI-13.** The status bar shows the hint for the active tool. A readout shows x, y
  (px and µm), the measured and corrected phase, and BC / MAD / Bands from the file.

**History and files**
- **R-UI-14 (undo/redo).** Every change to the session can be undone and redone
  (`Ctrl+Z`, `Ctrl+Y` / `Ctrl+Shift+Z`): drawing, corner edits, moving, phase
  assignment, deleting, renaming, reordering, rules and loading a session. At least 500
  steps are kept. The undo and redo buttons name the step they would undo or redo.
- **R-UI-15 (autosave).** The session is autosaved in the browser, keyed by the file's
  SHA-256. When the same file is reopened, the user is asked whether to restore it, and
  the restore can itself be undone. The user is warned before leaving with unsaved
  changes. A pending autosave is written at once when the page is closed or another map
  is opened, so the last edit is not lost.
- **R-UI-16 (work over several sittings).** *Save session* (`Ctrl+S`) downloads
  `<stem>.phasefix.json`. *Load session* (also by drag and drop) restores regions, names,
  ids, order and rules exactly, so work can continue: new regions get new ids, and saving
  again writes the earlier regions unchanged followed by the new ones. Loading can be
  undone.
- **R-UI-17.** *Export* (`Ctrl+E`):
  - warns about unassigned regions;
  - downloads `<stem>_phasecorrected.ctf` (or `.ang`, the input's format);
  - reports the number of rows changed and each phase → phase transition.
- **R-UI-18.** The help dialog (`?`) explains the workflow and lists every shortcut.

## 7. Server and command line

**R-API-1.** The local HTTP API (JSON errors are `{"detail": message}`):

| Method and path | Purpose |
| --- | --- |
| `GET /api/health` | `{"status": "ok", "tool_id": "ebsd-phasefix", "version": …}` |
| `GET /api/maps` | Loaded maps `[{id, name}]` |
| `POST /api/maps` (multipart `file`) | Read a `.ctf` or `.ang`. Returns its metadata (with `format`), or 422 with the reason |
| `GET /api/maps/{id}` | Metadata: size, step, phases, columns, layers, measured counts, warnings |
| `GET /api/maps/{id}/phases.bin` | Measured phases, row-major `uint8`; 255 = no data row |
| `GET /api/maps/{id}/layers/{bc,bs,mad,iq,ci,fit,ipf,euler}.png` | Background image (those the file's columns allow) |
| `GET /api/maps/{id}/pixel?x=&y=` | Raw text fields of the row at a grid cell |
| `POST /api/maps/{id}/preview` (session) | Counts and hash computed by the server |
| `POST /api/maps/{id}/export` `{session, client_hash}` | Corrected file, same format, named `<stem>_phasecorrected.<ext>`. 409 if the hashes differ, 422 if the session is invalid |

- **R-API-2.** `phase_hash` is h = Σ vᵢ·31^(n−1−i) mod 2³², taken over the corrected
  row-major `uint8` map.
- **R-API-3.** The server binds to `127.0.0.1` by default, keeps at most 4 maps in memory,
  and never writes files on its own.
- **R-CLI-1.** `ebsd-phasefix serve [files…] [--host --port --no-browser]`,
  `info <map>`, `apply <map> <session> [-o out] [--ignore-sha]` (map = `.ctf` or `.ang`) and
  `demo [out] [--width --height --grains --seed --truth-session]`.
- **R-CLI-2.** `apply` refuses to overwrite its input (exit code 2) and refuses a session
  from a different file unless `--ignore-sha` is given (exit code 1). On success it prints
  a JSON report.

- **R-DIST-1 (offline Windows release).** Each release provides
  `EBSD-Phase-Corrector-<version>-windows-offline.zip`, built by
  `scripts/build_offline_bundle.py`. It MUST work on 64-bit Windows 10/11 without internet
  access and without administrator rights: the user extracts it, runs `1_INSTALL.bat` once
  and `2_START_EDITOR.bat` to work. It contains the repository at the release commit, a
  private CPython (`offline/python`) and the wheels of `requirements-lock.txt`
  (`offline/wheelhouse`); the builder MUST refuse to write the zip if a dependency declared
  for Windows is missing. `requirements-lock.txt` lists the exact versions the test suite
  passed with.
- **R-DIST-2 (beginner guide).** `GETTING_STARTED_WINDOWS.md` takes a first-time user from
  the zip to an exported corrected file, with annotated screenshots of the real editor
  (`docs/guide/`, regenerated by `scripts/make_guide_figures.py`) and a "stuck" section.

## 8. Quality requirements

- **R-NF-1 (performance).** For a map of 1.4 M points (a 91 MB file), reading SHOULD take
  under 5 s, writing under 3 s, and refreshing the live preview while dragging (30
  regions) under 100 ms per frame. Measured values: 2.4 s, 1.0 s and about 50 ms.
- **R-NF-2 (offline).** No internet access, no CDN, no build step. Runtime dependencies:
  numpy, pillow, fastapi, uvicorn, python-multipart.
- **R-NF-3 (usability).**
  - Every tool has a hint, a shortcut and help text.
  - Errors say what is wrong and what to do about it.
  - The workflow needs no knowledge of the file format.
- **R-NF-4 (test data).** `ebsd-phasefix demo` produces a realistic simulated map with a
  known ground truth:
  - a Voronoi grain structure with whole-grain colonies of the second FCC phase;
  - measured phases wrong at about 40 % of indexed points;
  - about 11 % of points not indexed (grain boundaries, random points, a contamination
    patch);
  - lower band contrast at boundaries;
  - a simulated EDS Cu map, a truth image and an optional truth session.

## 9. Traceability

| Requirement | Verified by |
| --- | --- |
| INV-1, INV-2, INV-6 | `test_ctf.py::test_unchanged_write_is_byte_identical`, `::test_write_changes_only_the_phase_field_of_changed_rows`, `::test_roundtrip_line_endings_and_separators`, `::test_non_ascii_bytes_survive`; `test_browser_e2e.py` (diff of exported file) |
| INV-3 | `test_js_parity.py` (both tests), `test_api.py::test_export_refuses_when_browser_and_server_disagree`, `test_browser_e2e.py` (export equals `correct_ctf`) |
| INV-4, INV-5 | `test_ctf.py::test_rows_in_any_order_map_to_their_coordinates`, `::test_missing_rows_are_reported_and_never_written` |
| INV-7, R-CLI-2 | `test_cli_and_imaging.py::test_apply_refuses_overwrite_and_foreign_session` |
| INV-8 | `test_browser_e2e.py` (second export byte-identical), `test_docs_and_examples.py::test_workflow_figure_script` |
| R-CTF-1…3 | `test_ctf.py::test_reads_simulated_map`, `::test_three_phases`, `::test_roundtrip_line_endings_and_separators` |
| R-CTF-4 | `test_ctf.py::test_bad_files_are_refused_with_a_reason`, `test_api.py::test_bad_inputs` |
| R-CTF-5 | `test_ctf.py::test_missing_rows_are_reported_and_never_written` |
| R-REG-1 | `test_regions.py::test_rectangle_on_pixel_edges_covers_exactly_those_pixels`, `::test_pixel_centre_rule`, `::test_clipped_to_map_and_degenerate_polygons`, `::test_random_polygons_match_brute_force` |
| R-REG-2, R-REG-3, R-RULE-1…3 | `test_regions.py::test_rules_order_measured_unassigned_and_unindexed`, `::test_unannotated_shortcut_recovers_ground_truth`; `test_browser_e2e.py` (overlap order, rules) |
| R-SES-1…3 | `test_regions.py::test_invalid_sessions_are_refused`, `::test_sha_check_is_optional`, `test_docs_and_examples.py::test_schema_accepts_valid_and_rejects_invalid_sessions` |
| R-ANG-1…5 | `test_ang.py` (all); `test_real_data.py` (owner's measured `.ctf` / `.ang` pair); `test_api.py::test_ang_upload_layers_pixel_and_export`, `::test_unknown_format_is_refused`; `test_cli_and_imaging.py::test_info_and_apply_on_ang`; `tests/browser/e2e.cjs` (open, draw and export an `.ang`) |
| R-UI-1…18 | `tests/browser/e2e.cjs`: 65 checks covering every tool, corner and region editing, the keyboard, undo/redo, the region list, rules, display toggles, reference image, readout, save/load, continuing a loaded session in a later sitting, export, autosave restore, an `.ang` map, and refusal of a non-map file |
| R-API-1…3 | `test_api.py` (all) |
| R-CLI-1 | `test_cli_and_imaging.py::test_demo_info_apply` |
| R-DIST-1 | `test_docs_and_examples.py::test_release_files`; the offline zip is built and inspected before each release (recorded in the ledger); the `.bat` files cannot be run on Linux CI |
| R-DIST-2 | `test_docs_and_examples.py::test_paths_named_in_docs_exist` (all guide images exist) |
| R-NF-1 | Manual benchmark recorded in `docs/development/active_task_progress.md` (not automated) |
| R-NF-4 | `test_regions.py::test_truth_session_recovers_ground_truth`, `test_docs_and_examples.py::test_shipped_example_is_the_default_demo` |
| Correctness end to end | `test_api.py::test_export_matches_preview_and_truth`; `docs/workflow.png` (58.1 % correct as indexed → 98.3 % after a simulated hand annotation) |

## 10. Planned extensions (not yet requirements)

These need the owner's approval before they become R-ids.

- `.h5oina` input and output, with the same INV-1 guarantee.
- Hexagonal-grid support.
- Snapping corners to grain boundaries computed from misorientation.
- Fully automatic assignment from a registered EDS map (threshold per grain), with manual
  review.
- Grain-wise assignment: click a grain to assign the whole grain.
- Merging adjacent polygons into one outline (boolean union) to avoid gaps between
  neighbouring traced regions; see `docs/workflow.png` (f).
