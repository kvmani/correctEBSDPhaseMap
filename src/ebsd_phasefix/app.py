"""Local web server: serves the editor and does all file reading and writing.

Single user, local machine: loaded maps live in memory, keyed by the SHA-256 of the file.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from urllib.parse import quote

import numpy as np
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from ._version import __version__
from .ctf import CtfError, CtfFile
from .imaging import available_layers, png_bytes, render_layer
from .mapfile import read_map
from .regions import SessionError, apply_session, correct_ctf, phase_hash, validate_session

WEB = Path(__file__).parent / "web"


class Store:
    def __init__(self) -> None:
        self.maps: dict[str, CtfFile] = {}
        self.order: list[str] = []
        self.paths: dict[str, Path] = {}
        self.layer_cache: dict[tuple[str, str], bytes] = {}
        self.lock = threading.Lock()

    def add(self, ctf: CtfFile, path: Path | None = None) -> str:
        with self.lock:
            key = ctf.sha256[:16]
            if key not in self.maps:
                self.order.append(key)
            self.maps[key] = ctf
            if path:
                self.paths[key] = path
            # Keep memory bounded: a local tool rarely needs more than a few maps open.
            while len(self.order) > 4:
                old = self.order.pop(0)
                self.maps.pop(old, None)
                self.paths.pop(old, None)
                for k in [k for k in self.layer_cache if k[0] == old]:
                    del self.layer_cache[k]
            return key

    def get(self, key: str) -> CtfFile:
        ctf = self.maps.get(key)
        if ctf is None:
            raise HTTPException(404, "This map is no longer loaded on the server; open the file again.")
        return ctf


def _meta(key: str, ctf: CtfFile, store: Store) -> dict:
    measured = ctf.phase_grid()
    counts = {str(p): int(np.count_nonzero(measured == p)) for p in [0, *ctf.phase_ids]}
    return {
        "id": key,
        **ctf.summary(),
        "layers": available_layers(ctf),
        "measured_counts": counts,
        "source_path": str(store.paths[key]) if key in store.paths else None,
    }


def create_app(preload: list[Path] | None = None) -> FastAPI:
    app = FastAPI(title="EBSD Phase Corrector", version=__version__)
    store = Store()
    app.state.store = store
    for p in preload or []:
        store.add(read_map(p), Path(p).resolve())

    @app.exception_handler(CtfError)
    async def _ctf_error(_req: Request, exc: CtfError):
        return JSONResponse({"detail": str(exc)}, status_code=422)

    @app.exception_handler(SessionError)
    async def _session_error(_req: Request, exc: SessionError):
        return JSONResponse({"detail": str(exc)}, status_code=422)

    @app.get("/api/health")
    def health():
        return {"status": "ok", "tool_id": "ebsd-phasefix", "version": __version__}

    @app.get("/api/maps")
    def list_maps():
        return [{"id": k, "name": store.maps[k].name} for k in store.order]

    @app.post("/api/maps")
    async def upload(file: UploadFile = File(...)):
        raw = await file.read()
        ctf = read_map(raw, name=Path(file.filename or "map").name)
        key = store.add(ctf)
        return _meta(key, ctf, store)

    @app.get("/api/maps/{key}")
    def meta(key: str):
        return _meta(key, store.get(key), store)

    @app.get("/api/maps/{key}/phases.bin")
    def phases_bin(key: str):
        """Measured phase per pixel, row-major uint8; 255 = grid cell without data."""
        return Response(store.get(key).phase_grid().tobytes(), media_type="application/octet-stream")

    @app.get("/api/maps/{key}/layers/{layer}.png")
    def layer_png(key: str, layer: str):
        ctf = store.get(key)
        ck = (key, layer)
        if ck not in store.layer_cache:
            try:
                store.layer_cache[ck] = png_bytes(render_layer(ctf, layer))
            except KeyError as exc:
                raise HTTPException(404, str(exc)) from exc
        return Response(store.layer_cache[ck], media_type="image/png",
                        headers={"Cache-Control": "private, max-age=3600"})

    @app.get("/api/maps/{key}/pixel")
    def pixel(key: str, x: int, y: int):
        ctf = store.get(key)
        if not (0 <= x < ctf.width and 0 <= y < ctf.height):
            raise HTTPException(400, "Outside the map.")
        row = int(ctf.pixel_row[y * ctf.width + x])
        if row < 0:
            return {"x": x, "y": y, "row": None, "fields": {}}
        return {"x": x, "y": y, "row": row, "line": int(ctf.data_line_index[row]) + 1, "fields": ctf.row_text(row)}

    @app.post("/api/maps/{key}/preview")
    async def preview(key: str, request: Request):
        """Counts and hash the server computes for a session (used by tests and the export check)."""
        ctf = store.get(key)
        session = validate_session(await request.json(), ctf)
        corrected = apply_session(ctf.phase_grid(), session)
        return {"phase_hash": phase_hash(corrected),
                "counts": {str(p): int(np.count_nonzero(corrected == p)) for p in [0, *ctf.phase_ids]}}

    @app.post("/api/maps/{key}/export")
    async def export(key: str, request: Request):
        """Corrected map file, in the input's format. Body: {"session": {...}, "client_hash": <int or null>}."""
        ctf = store.get(key)
        body = await request.json()
        session = body.get("session")
        data, report = correct_ctf(ctf, session)
        client_hash = body.get("client_hash")
        if client_hash is not None and int(client_hash) != report["phase_hash"]:
            raise HTTPException(
                409,
                "The corrected map computed for the file differs from the one shown in the browser. "
                "Nothing was exported. Reload the page and try again; if it persists, report it as a bug.",
            )
        stem = Path(ctf.name).stem
        fname = f"{stem}_phasecorrected{ctf.extension}"
        return Response(
            data,
            media_type="application/octet-stream",
            headers={
                "Content-Disposition": f"attachment; filename*=UTF-8''{quote(fname)}",
                "X-Phasefix-Report": quote(json.dumps(report)),
                "X-Phasefix-Filename": quote(fname),
                "Access-Control-Expose-Headers": "X-Phasefix-Report, X-Phasefix-Filename",
            },
        )

    @app.get("/")
    def index():
        return FileResponse(WEB / "index.html", headers={"Cache-Control": "no-cache"})

    app.mount("/static", StaticFiles(directory=WEB / "static"), name="static")
    return app
