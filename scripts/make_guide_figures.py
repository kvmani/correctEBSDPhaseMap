"""Regenerate the annotated screenshots of GETTING_STARTED_WINDOWS.md (docs/guide/*.png).

    python scripts/make_guide_figures.py                       # docs/guide/, 1x
    python scripts/make_guide_figures.py --scale 2 --out DIR   # sharper copies, e.g. for slides

Starts the editor on a free local port, drives it with Playwright for Node (scripts/guide/capture.cjs)
on the practice file tests/data/real/si_sic_crop.ctf, then draws the arrows, numbers and labels.
Needs Node.js with the `playwright` package and its Chromium, like the browser test.
Retake the figures whenever the editor changes visibly (AGENTS.md section 6).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

RED = (226, 0, 26)
YELLOW = (255, 226, 77)
INK = (20, 20, 20)
WHITE = (255, 255, 255)

# Numbered markers of the screen tour; the guide lists what each number is.
TOUR = [
    ("file", 1, "below"), ("tools", 2, "right"), ("layer", 3, "left"), ("overlay", 4, "left"),
    ("phases", 5, "left"), ("rules", 6, "left"), ("regions", 7, "left"), ("undo", 8, "below"),
    ("load", 9, "below"), ("save", 10, "below"), ("export", 11, "below"), ("help", 12, "below"),
    ("status", 13, "above"), ("readout", 14, "above"),
]
TOUR_LEGEND = [
    "File name, size and step size of the open map",
    "Tools: Select (V), Polygon (P), Freehand (L), Rectangle (R), Pan, Fit (F)",
    "Background picture: band contrast (IQ), IPF colours, ...",
    "Phase colours: Corrected / Measured / Off, and their opacity",
    "Phase table: measured -> corrected fraction, and how many points will change",
    "Rule for all points outside your regions",
    "Your regions",
    "Undo / Redo",
    "Load session: continue earlier work",
    "Save session: save your work",
    "Export corrected file: the result",
    "Help and all shortcuts",
    "Hint for the tool you are using",
    "The point under the mouse: position, phase, band contrast",
]

# Labelled callouts: (target, text, top-left of the label in CSS px).
CALLOUTS = {
    "01_start": [("open", "1  Click Open map... and choose your .ctf or .ang file", (300, 90)),
                 ("drop", "2  ...or drag the file from File Explorer\n    and drop it anywhere in this window",
                  (330, 600))],
    "03_measured": [("layer", "1  Background: band contrast (IQ)\n    shows the particles", (870, 150)),
                    ("overlay", "2  Phase colours: Measured\n    = the phases as indexed", (870, 330)),
                    ("speckle",
                     "3  Inside this dark particle the phases are\n    mixed at random. This is what you correct.",
                     (270, 600))],
    "04_draw": [("polygonTool", "1  Polygon tool (key P)", (70, 150)),
                ("last", "2  Click around the particle:\n    every click is one corner", (290, 640)),
                ("first", "3  Click the FIRST corner again\n    to close the outline", (560, 120))],
    "05_phase_menu": [("sic", "Choose the true phase\n(or press its number key: here 2)", (330, 700))],
    "06_adjust": [("selectTool", "1  Select tool (key V), then click a region", (70, 100)),
                  ("corner", "2  Drag a white corner to move it", (270, 240)),
                  ("edge", "3  Drag an edge to add a corner", (300, 620)),
                  ("undo", "4  Mistake? Undo (Ctrl+Z)", (640, 80)),
                  ("regions", "5  Your regions are listed here", (860, 780))],
    "07_rules": [("rules", "1  Outside all regions: choose the\n    matrix phase (here Silicon)", (850, 460)),
                 ("phases", "2  Check: measured -> corrected,\n    and how many points change", (850, 200)),
                 ("unindexed", "3  Leave unticked: non-indexed\n    points stay non-indexed", (850, 600))],
    "08_save": [("save", "Save session = save your WORK.\nIt downloads si_sic_crop.phasefix.json\n"
                 "to your Downloads folder. Save often!", (720, 100))],
    "09_export": [("export", "1  Export = the RESULT. It downloads\n    si_sic_crop_phasecorrected.ctf", (760, 100)),
                  ("toast", "2  Report: how many points\n    changed, and how", (270, 640))],
    "10_continue": [("load", "1  Another day: open the SAME original\n    file, then click Load session", (640, 100)),
                    ("regions", "2  Your regions are back.\n    Keep working, then save again.", (860, 560))],
    "11_help": [("help", "Press ? at any time for\nhelp and all shortcuts", (1150, 90))],
}


def font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    names = (["arialbd.ttf", "LiberationSans-Bold.ttf", "DejaVuSans-Bold.ttf"] if bold
             else ["arial.ttf", "LiberationSans-Regular.ttf", "DejaVuSans.ttf"])
    for n in names:
        for d in ("", "/usr/share/fonts/truetype/liberation/", "/usr/share/fonts/truetype/dejavu/",
                  "C:/Windows/Fonts/"):
            try:
                return ImageFont.truetype(d + n, size)
            except OSError:
                continue
    return ImageFont.load_default()


def nearest(box, p):
    x, y, w, h = box
    return min(max(p[0], x), x + w), min(max(p[1], y), y + h)


def arrow(d: ImageDraw.ImageDraw, a, b, s: float) -> None:
    import math

    ang = math.atan2(b[1] - a[1], b[0] - a[0])
    head = 16 * s
    tip = b
    base = (b[0] - head * math.cos(ang), b[1] - head * math.sin(ang))
    for color, width in ((WHITE, 9 * s), (RED, 5 * s)):
        d.line([a, base], fill=color, width=round(width))
    left = (base[0] + head * 0.55 * math.sin(ang), base[1] - head * 0.55 * math.cos(ang))
    right = (base[0] - head * 0.55 * math.sin(ang), base[1] + head * 0.55 * math.cos(ang))
    d.polygon([tip, left, right], fill=RED, outline=WHITE)


def outline(d, box, s):
    x, y, w, h = (v * s for v in box)
    p = 4 * s
    d.rounded_rectangle([x - p, y - p, x + w + p, y + h + p], radius=6 * s, outline=WHITE, width=round(6 * s))
    d.rounded_rectangle([x - p, y - p, x + w + p, y + h + p], radius=6 * s, outline=RED, width=round(3.5 * s))


def label(d, text, at, target_box, s):
    f = font(round(17 * s))
    pad = 9 * s
    bbox = d.multiline_textbbox((0, 0), text, font=f, spacing=round(4 * s))
    w, h = bbox[2] - bbox[0] + 2 * pad, bbox[3] - bbox[1] + 2 * pad
    x, y = at[0] * s, at[1] * s
    rect = (x, y, w, h)
    tb = [v * s for v in target_box]
    centre = (tb[0] + tb[2] / 2, tb[1] + tb[3] / 2)
    start = nearest(rect, centre)
    end = nearest(tb, (x + w / 2, y + h / 2))
    inside = end == (x + w / 2, y + h / 2)  # the label sits on its target: no arrow needed
    if not inside and abs(start[0] - end[0]) + abs(start[1] - end[1]) > 12 * s:
        arrow(d, start, end, s)
    d.rounded_rectangle([x, y, x + w, y + h], radius=8 * s, fill=YELLOW, outline=RED, width=round(3 * s))
    d.multiline_text((x + pad - bbox[0], y + pad - bbox[1]), text, font=f, fill=INK, spacing=round(4 * s))


def badge(d, n, box, side, s):
    x, y, w, h = (v * s for v in box)
    r = 15 * s
    gap = 30 * s
    cx, cy = {"below": (x + w / 2, y + h + gap), "above": (x + w / 2, y - gap), "left": (x - gap, y + h / 2),
              "right": (x + w + gap, y + h / 2)}[side]
    end = nearest((x, y, w, h), (cx, cy))
    d.line([(cx, cy), end], fill=WHITE, width=round(7 * s))
    d.line([(cx, cy), end], fill=RED, width=round(4 * s))
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=RED, outline=WHITE, width=round(3 * s))
    f = font(round(16 * s))
    d.text((cx, cy), str(n), font=f, fill=WHITE, anchor="mm")


def annotate(raw: Path, boxes: dict, out: Path, s: float) -> list[Path]:
    written = []
    for name, b in boxes.items():
        img = Image.open(raw / f"{name}.png").convert("RGB")
        d = ImageDraw.Draw(img)
        if name == "02_tour":
            b = dict(b, tools=[b["tools"][0] + 6, b["tools"][1] + 6, 40, 270])
            for key, _n, _side in TOUR:
                if b.get(key):
                    outline(d, b[key], s)
            for key, n, side in TOUR:
                if b.get(key):
                    badge(d, n, b[key], side, s)
        for key, _text, _at in CALLOUTS.get(name, []):
            if b.get(key):
                outline(d, b[key], s)
        for key, text, at in CALLOUTS.get(name, []):
            if not b.get(key):
                raise SystemExit(f"{name}: nothing to point at for '{key}'")
            label(d, text, at, b[key], s)
        path = out / f"{name}.png"
        img.save(path, optimize=True)
        written.append(path)
    return written


FOLDER = ["offline", "docs", "examples", "scripts", "src", "tests", "1_INSTALL.bat", "2_START_EDITOR.bat",
          "AGENTS.md", "CHANGELOG.md", "GETTING_STARTED_WINDOWS.md", "README.md", "START_HERE.txt"]
INSTALL_LOG = [
    "",
    " Step 1 of 2: installing the packages the tool needs (no internet needed)...",
    "",
    "Looking in links: C:\\EBSD\\EBSD-Phase-Corrector-{v}\\offline\\wheelhouse",
    "Processing .\\offline\\wheelhouse\\numpy-2.5.5-cp313-cp313-win_amd64.whl",
    "Processing .\\offline\\wheelhouse\\pillow-13.0.0-cp313-cp313-win_amd64.whl",
    "   ... (more lines like these) ...",
    "Successfully installed annotated-doc-0.0.7 ... numpy-2.5.5 pillow-13.0.0 ... uvicorn-0.56.0",
    "",
    " Step 2 of 2: checking that the tool can read the practice file...",
    "",
    "si_sic_crop.ctf: 76 x 83 points, step 0.5 x 0.5, 6308 rows (ctf)",
    "  1  Silicon          5697   a=5.431;5.431;5.431  Laue 11",
    "  2  SiC [3C]         557   a=4.358;4.358;4.358  Laue 11",
    "",
    " ============================================================",
    "  SUCCESS. The installation is finished.",
    "  Next: double-click 2_START_EDITOR.bat",
    " ============================================================",
    "",
    "Press any key to continue . . .",
]
START_LOG = [
    "",
    " ============================================================",
    "  EBSD Phase Corrector",
    "  Your web browser opens at   http://127.0.0.1:5080/",
    "  If it does not, open a browser and type that address.",
    "",
    "  KEEP THIS WINDOW OPEN while you work.",
    "  To stop the tool: close this window (or press Ctrl+C).",
    " ============================================================",
    "",
    "EBSD Phase Corrector {v} at http://127.0.0.1:5080/  (Ctrl+C to stop)",
]


def window(title: str, w: int, h: int, s: float, dark: bool):
    img = Image.new("RGB", (round(w * s), round(h * s)), (12, 12, 12) if dark else WHITE)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, img.width, 34 * s], fill=(240, 240, 240) if dark else (225, 232, 240))
    d.text((12 * s, 17 * s), title, font=font(round(15 * s), bold=False), fill=INK, anchor="lm")
    for k, c in enumerate(["_", "\u25a1", "x"]):
        d.text((img.width - (110 - 38 * k) * s, 17 * s), c, font=font(round(15 * s), bold=False), fill=INK, anchor="mm")
    return img, d


def illustrations(out: Path, s: float, ver: str) -> list[Path]:
    """Drawn pictures of things Windows shows (not screenshots): the folder and the two black windows."""
    written = []
    img, d = window(f"C:\\EBSD\\EBSD-Phase-Corrector-{ver}   (File Explorer)", 900, 560, s, dark=False)
    f = font(round(17 * s), bold=False)
    boxes = {}
    for k, name in enumerate(FOLDER):
        y = (60 + 36 * k) * s
        folder = "." not in name
        d.rectangle([24 * s, y - 9 * s, 44 * s, y + 9 * s], fill=(240, 200, 80) if folder else (200, 210, 225))
        d.text((56 * s, y), name, font=f, fill=INK, anchor="lm")
        boxes[name] = [50, 60 + 36 * k - 14, 320, 28]
    label(d, "1  Double-click ONCE, the first time only", (420, 240), boxes["1_INSTALL.bat"], s)
    label(d, "2  Double-click EVERY time you want to work", (420, 330), boxes["2_START_EDITOR.bat"], s)
    label(d, "3  This guide (open it with Notepad,\n    or read the slides)", (420, 420),
          boxes["GETTING_STARTED_WINDOWS.md"], s)
    for k in ("1_INSTALL.bat", "2_START_EDITOR.bat", "GETTING_STARTED_WINDOWS.md"):
        outline(d, boxes[k], s)
    written.append(out / "00_folder.png")
    img.save(written[-1], optimize=True)

    mono = font(round(15 * s), bold=False)
    try:
        mono = ImageFont.truetype("consola.ttf", round(15 * s))
    except OSError:
        for path in ("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", "C:/Windows/Fonts/cour.ttf"):
            try:
                mono = ImageFont.truetype(path, round(15 * s))
                break
            except OSError:
                continue
    for name, title, lines in (("12_install_window.png", "EBSD Phase Corrector - installation", INSTALL_LOG),
                               ("13_start_window.png",
                                "EBSD Phase Corrector - KEEP THIS WINDOW OPEN while you work", START_LOG)):
        h = 60 + 22 * len(lines)
        img, d = window(title, 1000, max(h, 300), s, dark=True)
        for k, line in enumerate(lines):
            d.text((14 * s, (48 + 22 * k) * s), line.format(v=ver), font=mono, fill=(204, 204, 204))
        if name.startswith("12"):
            label(d, "You should see SUCCESS here", (640, 300), [0, (48 + 22 * 16) * 1, 560, 22], s)
        else:
            label(d, "Leave this window open.\nThe editor runs in your browser.", (620, 120),
                  [0, (48 + 22 * 6), 520, 22], s)
        written.append(out / name)
        img.save(written[-1], optimize=True)
    return written


def serve() -> tuple[str, object]:
    import uvicorn

    from ebsd_phasefix.app import create_app

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(create_app(), host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    return f"http://127.0.0.1:{port}/", server


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", default=str(ROOT / "docs" / "guide"))
    ap.add_argument("--scale", type=float, default=1.0, help="device pixel ratio of the screenshots")
    ap.add_argument("--keep-raw", help="also copy the raw screenshots and boxes.json here")
    args = ap.parse_args()
    node = shutil.which("node")
    if not node:
        sys.exit("Node.js is needed (with the playwright package).")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    url, server = serve()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ)
            subprocess.run([node, str(ROOT / "scripts" / "guide" / "capture.cjs"), url,
                            str(ROOT / "tests" / "data" / "real" / "si_sic_crop.ctf"), tmp, str(args.scale)],
                           check=True, env=env)
            data = json.loads((Path(tmp) / "boxes.json").read_text())
            written = annotate(Path(tmp), data["boxes"], out, args.scale)
            from ebsd_phasefix import __version__

            written += illustrations(out, args.scale, __version__)
            if args.keep_raw:
                shutil.copytree(tmp, args.keep_raw, dirs_exist_ok=True)
    finally:
        server.should_exit = True
    print("wrote", ", ".join(p.name for p in written))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
