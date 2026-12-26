"""Adds the program itself to the folder PyInstaller made, and packs the small update.

    python packaging/make_app.py [dist/tidyppt-station]

    <folder>/app/<version>/manifest.json          version, runtime, SHA-256 of every file
    <folder>/app/<version>/tidyppt_station/...    this package, tidypptsdd and tidypptsdm
    <folder>/app/current.txt                      the version that starts
    tidyppt-station-update.zip                    the content of app/<version>
"""

import compileall
import hashlib
import importlib.util
import json
import shutil
import sys
import zipfile
from pathlib import Path
from py_compile import PycInvalidationMode

PACKAGES = ("tidyppt_station", "tidypptsdd", "tidypptsdm")


def make_app(dist: Path, update: Path) -> Path:
    from tidyppt_station import __version__

    app = dist / "app"
    folder = app / __version__
    shutil.rmtree(app, ignore_errors=True)
    for name in PACKAGES:
        source = Path(importlib.util.find_spec(name).origin).parent
        shutil.copytree(source, folder / name, ignore=shutil.ignore_patterns("__pycache__"))
    # Compiled once here: the exe does not write __pycache__, and would compile at every start.
    if not compileall.compile_dir(folder, quiet=1, stripdir=folder, invalidation_mode=PycInvalidationMode.UNCHECKED_HASH):
        raise SystemExit("compiling failed")
    files = {path.relative_to(folder).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
             for path in sorted(folder.rglob("*")) if path.is_file()}
    runtime = next(dist.glob("**/runtime.txt")).read_text(encoding="utf-8").strip()
    manifest = {"name": "tidyppt-station", "version": __version__, "runtime": runtime, "files": files}
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    (app / "current.txt").write_text(__version__, encoding="utf-8")
    with zipfile.ZipFile(update, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name in ("manifest.json", *files):
            archive.write(folder / name, name)
    return folder


if __name__ == "__main__":
    dist = Path(sys.argv[1] if len(sys.argv) > 1 else "dist/tidyppt-station")
    print(make_app(dist, Path("tidyppt-station-update.zip")))
