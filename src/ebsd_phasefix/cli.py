"""Command line: ``ebsd-phasefix serve | apply | info | demo``."""

from __future__ import annotations

import argparse
import json
import sys
import threading
import webbrowser
from pathlib import Path

from ._version import __version__


def _serve(args) -> int:
    import uvicorn

    from .app import create_app

    app = create_app([Path(p) for p in args.files])
    url = f"http://{'127.0.0.1' if args.host in ('0.0.0.0', '::') else args.host}:{args.port}/"
    print(f"EBSD Phase Corrector {__version__} at {url}  (Ctrl+C to stop)")
    if not args.no_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    return 0


def _apply(args) -> int:
    from .mapfile import read_map
    from .regions import correct_ctf

    ctf = read_map(args.ctf)
    session = json.loads(Path(args.session).read_text(encoding="utf-8"))
    data, report = correct_ctf(ctf, session, check_sha=not args.ignore_sha)
    out = Path(args.output or Path(args.ctf).with_name(Path(args.ctf).stem + "_phasecorrected" + ctf.extension))
    if out.resolve() == Path(args.ctf).resolve():
        print("Refusing to overwrite the measured file; choose another output name.", file=sys.stderr)
        return 2
    out.write_bytes(data)
    print(json.dumps({"output": str(out), **report}, indent=2))
    return 0


def _info(args) -> int:
    import numpy as np

    from .mapfile import read_map

    ctf = read_map(args.ctf)
    s = ctf.summary()
    measured = ctf.phase_grid()
    print(f"{s['name']}: {s['width']} x {s['height']} points, step {s['xstep']} x {s['ystep']}, "
          f"{s['rows']} rows ({s['format']})")
    print(f"columns: {' '.join(s['columns'])}")
    print(f"  0  not indexed      {np.count_nonzero(measured == 0)}")
    sym = "symmetry" if ctf.format == "ang" else "Laue"
    for p in ctf.phases:
        print(f"  {p.id}  {p.name:<16} {np.count_nonzero(measured == p.id)}   a={p.lattice}  {sym} {p.laue_group}")
    for w in s["warnings"]:
        print("warning:", w)
    return 0


def _demo(args) -> int:
    from .demo import truth_session, write_demo

    demo = write_demo(args.output, width=args.width, height=args.height, grains=args.grains, seed=args.seed)
    if args.truth_session:
        Path(args.truth_session).write_text(json.dumps(truth_session(demo, Path(args.output).name)), encoding="utf-8")
    print(f"Wrote {args.output} ({demo.width} x {demo.height}), its _truth.png and a simulated _eds_Cu.png")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="ebsd-phasefix",
                                 description="Correct EBSD phase maps by manual region annotation.")
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("serve", help="start the editor in the browser")
    s.add_argument("files", nargs="*", help=".ctf or .ang files to open straight away")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=5080)
    s.add_argument("--no-browser", action="store_true")
    s.set_defaults(func=_serve)

    a = sub.add_parser("apply", help="apply a saved session to a .ctf or .ang file without the browser")
    a.add_argument("ctf")
    a.add_argument("session")
    a.add_argument("-o", "--output")
    a.add_argument("--ignore-sha", action="store_true",
                   help="allow a session drawn on a different file of the same size")
    a.set_defaults(func=_apply)

    i = sub.add_parser("info", help="summarise a .ctf or .ang file")
    i.add_argument("ctf")
    i.set_defaults(func=_info)

    d = sub.add_parser("demo", help="write a simulated two-phase FCC .ctf file")
    d.add_argument("output", nargs="?", default="simulated_two_fcc.ctf")
    d.add_argument("--width", type=int, default=240)
    d.add_argument("--height", type=int, default=180)
    d.add_argument("--grains", type=int, default=110)
    d.add_argument("--seed", type=int, default=7)
    d.add_argument("--truth-session", help="also write a session that assigns every grain correctly")
    d.set_defaults(func=_demo)

    args = ap.parse_args(argv)
    try:
        return args.func(args)
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
