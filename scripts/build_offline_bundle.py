"""Build the offline Windows release zip: the code plus a private Python and every package it needs.

    python scripts/build_offline_bundle.py            # writes dist/EBSD-Phase-Corrector-<version>-windows-offline.zip

The zip works on a Windows 10/11 (64-bit) computer with no internet access and no admin rights:
the user extracts it and double-clicks 1_INSTALL.bat, then 2_START_EDITOR.bat.

Contents:
- the committed repository at HEAD (``git archive``; uncommitted changes are NOT included);
- ``offline/python/``: the official CPython for Windows from the NuGet package ``python``
  (a plain folder, no installer, published by the Python core team);
- ``offline/wheelhouse/``: the exact wheels of ``requirements-lock.txt`` for that Python on win_amd64.

The script needs internet access (NuGet and PyPI) on the machine that builds the zip. It checks that the
wheelhouse contains every dependency the packages declare for Windows, and refuses to write the zip otherwise.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import re
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from email.parser import Parser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYTHON_VERSION = "3.13.17"  # must match the cp313 wheels below
PY_TAG = "313"
NUGET = "https://api.nuget.org/v3-flatcontainer/python/{v}/python.{v}.nupkg"
WINDOWS_ENV = {  # environment markers of the target computer
    "os_name": "nt", "sys_platform": "win32", "platform_system": "Windows", "platform_machine": "AMD64",
    "platform_release": "10", "platform_version": "10.0", "implementation_name": "cpython",
    "platform_python_implementation": "CPython", "python_version": "3.13",
    "python_full_version": PYTHON_VERSION, "implementation_version": PYTHON_VERSION, "extra": "",
}


def version() -> str:
    text = (ROOT / "src" / "ebsd_phasefix" / "_version.py").read_text()
    return re.search(r'__version__\s*=\s*"([^"]+)"', text).group(1)


def locked() -> list[str]:
    lines = (ROOT / "requirements-lock.txt").read_text().splitlines()
    return [ln.strip() for ln in lines if ln.strip() and not ln.startswith("#")]


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def check_closure(wheelhouse: Path) -> None:
    """Every dependency a wheel declares for Windows / Python 3.13 must be in the wheelhouse."""
    try:
        from packaging.requirements import Requirement
    except ImportError:  # pip vendors packaging
        from pip._vendor.packaging.requirements import Requirement
    have = {norm(w.name.split("-")[0]) for w in wheelhouse.glob("*.whl")}
    missing = []
    for whl in wheelhouse.glob("*.whl"):
        with zipfile.ZipFile(whl) as z:
            meta = next(n for n in z.namelist() if n.endswith(".dist-info/METADATA"))
            msg = Parser().parsestr(z.read(meta).decode("utf-8"))
        for spec in msg.get_all("Requires-Dist") or []:
            req = Requirement(spec)
            if req.marker is None or req.marker.evaluate(WINDOWS_ENV):
                if norm(req.name) not in have:
                    missing.append(f"{whl.name} needs {spec}")
    for spec in locked():
        if norm(Requirement(spec).name) not in have:
            missing.append(f"requirements-lock.txt lists {spec}")
    if missing:
        sys.exit("The wheelhouse is incomplete for Windows:\n  " + "\n  ".join(missing))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", default=str(ROOT / "dist"))
    ap.add_argument("--python-nupkg", help="use this downloaded python.<version>.nupkg instead of fetching it")
    args = ap.parse_args()

    if subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True).stdout.strip():
        print("warning: the working tree has uncommitted changes; the zip contains HEAD only.", file=sys.stderr)
    ver = version()
    name = f"EBSD-Phase-Corrector-{ver}"
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp) / name
        tar = subprocess.run(["git", "archive", "--format=tar", "HEAD"], cwd=ROOT, capture_output=True, check=True)
        with tarfile.open(fileobj=io.BytesIO(tar.stdout)) as t:
            t.extractall(stage, filter="data")

        # Private Python for Windows.
        nupkg = Path(args.python_nupkg) if args.python_nupkg else Path(tmp) / f"python.{PYTHON_VERSION}.nupkg"
        if not args.python_nupkg:
            print(f"downloading Python {PYTHON_VERSION} for Windows from NuGet ...")
            urllib.request.urlretrieve(NUGET.format(v=PYTHON_VERSION), nupkg)
        py_sha = hashlib.sha256(nupkg.read_bytes()).hexdigest()
        py_dir = stage / "offline" / "python"
        with zipfile.ZipFile(nupkg) as z:
            for info in z.infolist():
                n = info.filename
                if not n.startswith("tools/") or n.endswith("/") or n.startswith(("tools/include/", "tools/libs/")):
                    continue
                target = py_dir / n[len("tools/"):]
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(z.read(info))
        if not (py_dir / "python.exe").exists() or not (py_dir / f"python{PY_TAG}.dll").exists():
            sys.exit("The NuGet package does not contain the expected python.exe / DLL.")

        # Wheels of the exact tested versions, for that Python on 64-bit Windows.
        wh = stage / "offline" / "wheelhouse"
        print("downloading wheels for win_amd64 / cp" + PY_TAG + " ...")
        subprocess.run([sys.executable, "-m", "pip", "download", "--quiet", "--no-deps", "--only-binary=:all:",
                        "--platform", "win_amd64", "--python-version", PY_TAG, "--implementation", "cp",
                        "--abi", f"cp{PY_TAG}", "--dest", str(wh), "-r", str(ROOT / "requirements-lock.txt")],
                       check=True)
        check_closure(wh)

        wheels = sorted(w.name for w in wh.glob("*.whl"))
        (stage / "offline" / "README.txt").write_text(
            "This folder makes the tool work without internet. Do not edit or move it.\r\n\r\n"
            f"python\\     CPython {PYTHON_VERSION} for 64-bit Windows (NuGet package 'python', "
            f"sha256 {py_sha}). License: python\\LICENSE.txt\r\n"
            "wheelhouse\\ the packages listed in requirements-lock.txt:\r\n  " + "\r\n  ".join(wheels) + "\r\n",
            encoding="utf-8")

        zip_path = out_dir / f"{name}-windows-offline.zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            for f in sorted(stage.rglob("*")):
                if f.is_file():
                    z.write(f, f.relative_to(stage.parent).as_posix())
    size = zip_path.stat().st_size / 1e6
    print(f"wrote {zip_path} ({size:.1f} MB): Python {PYTHON_VERSION}, {len(wheels)} wheels")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
