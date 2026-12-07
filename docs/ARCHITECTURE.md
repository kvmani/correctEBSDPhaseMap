# Architecture

How EBSD Phase Corrector is built, and why. What it must do is in `SPECIFICATIONS.md`; the
rules for changing it are in `AGENTS.md`.

## Overview

```
 .ctf file ──► ctf.read_ctf ──► CtfFile (original lines + numeric arrays + row↔pixel maps)
                                   │
            ┌──────────────────────┼─────────────────────────────┐
            ▼                      ▼                             ▼
   imaging.render_layer    phase_grid() uint8            app.py  (FastAPI, 127.0.0.1)
   BC/BS/MAD/IPF/Euler PNG   255 = no row                   │  HTTP
            │                      │                        ▼
            └──────────► browser: main.js state ◄── viewer.js (canvas, tools)
                                   │   session = ordered regions + rules
                                   ▼
                          raster.applySession ──► live preview + phaseHash
                                   │ export: {session, client_hash}
                                   ▼
             regions.correct_ctf  (validate → apply_session → hash check)
                                   ▼
             CtfFile.write_bytes: original lines; Phase token replaced on changed rows only
                                   ▼
                        <stem>_phasecorrected.ctf (download)
```

## Modules

### `src/ebsd_phasefix/ctf.py`: the file layer

- The file is decoded as **Latin-1**, which maps every byte to one character and back, and
  split with `splitlines(keepends=True)`. Every line, with its own line ending, is kept in
  `CtfFile.lines`.
- Numbers are parsed in bulk by `np.fromstring(block, sep=" ")`. This is fast for files of
  tens of MB. If it fails, a line-by-line scan produces a precise error.
- `row_pixel` and `pixel_row` map data rows to grid cells. They are built from X/Y and the
  step size (INV-4), never from line order.
- `write_bytes` copies the list of lines and, on changed rows only, replaces the n-th
  whitespace-delimited token: the Phase column, located from the column header. This
  single place is what guarantees INV-1 and INV-2.

### `src/ebsd_phasefix/regions.py`: the correction model

- `polygon_spans` is the pixel rule (R-REG-1), a scanline with half-open edges. Within
  each row it is vectorised with numpy, using the same floating-point expression as the
  JavaScript twin.
- `apply_session(measured, session)` works in this order: the eligibility mask, then the
  `unannotated` rule, then the regions in list order.
- `validate_session` holds the semantic checks that the JSON schema cannot express: phase
  ids against the header, the map size and the SHA-256.
- `correct_ctf` = validate → apply → `write_bytes` → report (transitions, counts, hash).
- `phase_hash` is a vectorised polynomial hash, kept identical to the browser loop.

### `src/ebsd_phasefix/imaging.py`

Background images only (percentile-stretched greys, IPF-Z for m-3m, Euler RGB). It never
touches phase data.

### `src/ebsd_phasefix/app.py`

- A single-user FastAPI app. Loaded maps are held in memory and keyed by the first 16 hex
  characters of their SHA-256. At most 4 maps are kept; PNG layers are cached.
- The server is stateless with respect to sessions: the browser sends the whole session
  on every export. That is why the export can be reproduced from a saved session with
  `ebsd-phasefix apply`.

### `src/ebsd_phasefix/web/` (no build step)

- `raster.js`: a pure twin of `regions.py` (spans, `applySession`, `phaseHash`) plus
  geometry helpers (point in polygon, distance to a segment, RDP simplification). It has
  no DOM access, so it can be tested in Node.
- `viewer.js`: the canvas renderer and the tools.
  - Region corners live in image coordinates. They are edited in place during a drag;
    `onLiveChange` triggers a per-frame preview and `onCommit(label)` records an undo
    step when the pointer is released.
  - Drawing order: background (with a CSS filter for brightness and contrast) → phase
    overlay canvas (`globalAlpha`) → vector outlines and labels → handles of the selected
    region → the draft being drawn.
- `main.js`: the application state.
  - The session is the single source of truth.
  - **History is a list of whole-session JSON snapshots** (`{label, before, after}`).
    Snapshots are small (kilobytes) next to the map, and they make every kind of edit
    undoable with no per-operation inverse code.
  - Autosave writes to `localStorage` under the file's SHA-256.

## Key decisions

| # | Decision | Why | Alternatives rejected |
| --- | --- | --- | --- |
| D1 | Regions are **vector polygons**, rasterised on demand | Boundaries must stay comfortably editable (move corners, add or remove them). The session is small and readable, and it can be re-applied to the file (CLI) | Painted label masks, as in OnlineAnnotator: precise per pixel, but boundaries cannot be adjusted afterwards and the files are large |
| D2 | Pixel-**centre** even-odd rule | Unambiguous, independent of resolution, and the same in both languages | Area-fraction thresholds (float-sensitive); nonzero winding (surprising for self-intersecting traces) |
| D3 | Rewrite **tokens in the original lines** | The only way to guarantee INV-1 across vendor quirks | Re-serialising from arrays: changes formatting and precision |
| D4 | Python is authoritative for export; JS gives a live preview; a **hash handshake** checks them | Instant feedback without trusting the browser for the written result | Server-side preview on every drag (too slow); browser-only export (no reproducible CLI path) |
| D5 | Rows are mapped by **coordinates** | Survives reordered or partial scans | Line index (breaks on truncated or reordered files) |
| D6 | Local FastAPI + plain ES modules | Fits the owner's platform (as in OnlineAnnotator); nothing to install client-side; works offline | Electron or a desktop toolkit (heavy); a pure in-browser app (no CLI, harder to test the writer) |
| D7 | Phase 0 is untouched by default | Non-indexed points have no orientation (Euler angles 0); giving them a phase would invent data | Always reassign |
| D8 | Simulated map with ground truth for tests | Makes "is the correction right?" testable end to end | Hand-made fixtures only |

## Extension points

- **New input formats** (`.ang`, `.h5oina`): add a reader/writer module with the same
  interface as `CtfFile`: `phase_grid()`, `grid(name)`, `write_bytes(phases)`, `phases`,
  `sha256`, `summary()`. Use the same "rewrite only the phase token" strategy, then
  dispatch on the file extension in `app.upload` and the CLI. Add INV-1 tests for the new
  format.
- **New background layers**: add a case to `imaging.render_layer` and an entry in
  `available_layers`. The UI lists layers from the metadata automatically.
- **New tools**: add an entry to `TOOLS` in `viewer.js`, add pointer handling in `_down`,
  `_move` and `_up`, and finish through `_finish(points)` so that the new region goes
  through `addRegion` and is undoable. Add the shortcut in `main.js`'s `onKey`, the help
  dialog and the specification (§6).
