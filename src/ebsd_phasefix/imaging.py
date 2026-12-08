"""Background images rendered from a .ctf or .ang map, to help the user see the microstructure.

These are display aids only: nothing here touches the phase data that gets written.
"""

from __future__ import annotations

import io

import numpy as np

from .ctf import CtfFile

LAYERS = {
    "bc": "Band contrast (IQ)",
    "bs": "Band slope",
    "mad": "MAD (dark = good fit)",
    "iq": "Image quality (IQ)",
    "ci": "Confidence index (CI)",
    "fit": "Fit (dark = good fit)",
    "ipf": "IPF-Z (cubic)",
    "euler": "Euler colours",
}


_COLUMN = {"bc": "BC", "bs": "BS", "mad": "MAD", "iq": "IQ", "ci": "CI", "fit": "Fit"}


def _grey(values: np.ndarray, valid: np.ndarray, invert: bool = False) -> np.ndarray:
    out = np.zeros(values.shape, dtype=np.uint8)
    v = values[valid & np.isfinite(values)]
    if v.size:
        lo, hi = np.percentile(v, [0.5, 99.5])
        if hi <= lo:
            hi = lo + 1
        scaled = np.clip((values - lo) / (hi - lo), 0, 1)
        if invert:
            scaled = 1 - scaled
        out = np.where(valid & np.isfinite(values), np.rint(scaled * 255), 0).astype(np.uint8)
    return out


def ipf_z_colors(e1: np.ndarray, e2: np.ndarray, e3: np.ndarray) -> np.ndarray:
    """Inverse pole figure colours of the sample Z axis for cubic (m-3m) crystals.

    Bunge Euler angles in degrees. Red = <001>, green = <101>, blue = <111>.
    """
    p2, P = np.radians(e3), np.radians(e2)
    # Sample Z in crystal coordinates = third column of the Bunge matrix g.
    v = np.stack([np.sin(p2) * np.sin(P), np.cos(p2) * np.sin(P), np.cos(P)], axis=-1)
    v = np.sort(np.abs(v), axis=-1)  # h <= k <= l  -> standard triangle 001-101-111
    h, k, l_ = v[..., 0], v[..., 1], v[..., 2]
    rgb = np.stack([l_ - k, k - h, h * np.sqrt(3)], axis=-1)
    rgb /= np.maximum(rgb.max(axis=-1, keepdims=True), 1e-9)
    return np.sqrt(np.clip(rgb, 0, 1))


def render_layer(ctf: CtfFile, layer: str) -> np.ndarray:
    """An (h, w) grey or (h, w, 3) RGB uint8 image."""
    valid = ctf.valid_grid()
    indexed = valid & (ctf.phase_grid() != 0)
    if layer in _COLUMN:
        name = _COLUMN[layer]
        g = ctf.grid(name)
        if g is None:
            raise KeyError(f"The file has no {name} column.")
        # Fit quality (MAD, Fit) means nothing on non-indexed points, so they stay black.
        return _grey(g, indexed if layer in ("mad", "fit") else valid)
    if layer in ("ipf", "euler"):
        e = ctf.euler_degrees()
        if e is None:
            raise KeyError("The file has no Euler angle columns.")
        if layer == "ipf":
            rgb = ipf_z_colors(*e)
        else:
            rgb = np.stack([e[0] / 360.0, e[1] / 180.0, e[2] / 360.0], axis=-1)
        rgb = np.where(indexed[..., None], np.clip(rgb, 0, 1), 0)
        return np.rint(rgb * 255).astype(np.uint8)
    raise KeyError(f"Unknown layer '{layer}'.")


def available_layers(ctf: CtfFile) -> dict[str, str]:
    have = set(ctf.columns)
    out = {}
    for key, label in LAYERS.items():
        need = [_COLUMN[key]] if key in _COLUMN else ["Euler1", "Euler2", "Euler3"]
        if all(n in have for n in need):
            out[key] = label
    return out


def png_bytes(image: np.ndarray) -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.fromarray(image).save(buf, format="PNG", compress_level=3)
    return buf.getvalue()
