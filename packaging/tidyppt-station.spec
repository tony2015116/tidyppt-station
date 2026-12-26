# PyInstaller spec: build with `pyinstaller packaging/tidyppt-station.spec`
# (from the repository root, with the package installed: pip install -c packaging/versions.txt .[exe]),
# then run `python packaging/make_app.py`, which adds the program itself (see there).
# No browser and no driver is bundled: the exe drives the Chrome or Edge installed on the computer.
import hashlib
import platform
import sys
from importlib.metadata import version
from pathlib import Path

here = Path(SPECPATH)
APP = ("tidyppt_station", "tidypptsdd", "tidypptsdm")  # in the app folder, not in the runtime

# The standard library too, so that a later version may use more of it without a new runtime.
UNUSED = {"antigravity", "ensurepip", "idlelib", "lib2to3", "pydoc_data", "sqlite3", "test", "this",
          "turtle", "turtledemo", "venv"}
standard = [name for name in sorted(sys.stdlib_module_names) if not name.startswith("_") and name not in UNUSED]

a = Analysis(
    [str(here / "tidyppt_station_app.py")],
    hiddenimports=["tidyppt_station.gui", "tidyppt_station.update", "tidypptsdd.gui", "tidypptsdd.schedule",
                   "tidypptsdd.config", "tidypptsdd.alerts", "tidypptsdm.gui", "openpyxl.cell._writer", *standard],
    excludes=["IPython", "jupyter", "notebook", "pytest", "scipy", "PyQt5", "PyQt6", "PySide2",
              "PySide6", "matplotlib", "PIL", "playwright", *UNUSED],  # the browser draws the report's charts
    noarchive=True,         # single files: the setup program compresses them better than PyInstaller does
)
for toc in (a.pure, a.datas):
    toc[:] = [entry for entry in toc if entry[0].replace("\\", "/").split("/")[0].split(".")[0] not in APP]

# What the runtime consists of. A small update only fits a program with the same runtime.
parts = sorted(entry[0].replace("\\", "/") for toc in (a.pure, a.datas, a.binaries) for entry in toc)
parts += [f"{name} {version(name)}" for name in ("numpy", "pandas", "openpyxl", "pyinstaller")]
parts += [platform.python_version(), (here / "tidyppt_station_app.py").read_text(encoding="utf-8")]
runtime = Path(workpath) / "runtime.txt"
runtime.write_text(hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()[:16], encoding="utf-8")
a.datas.append(("runtime.txt", str(runtime), "DATA"))

pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="tidyppt-station",
    console=False,          # a window app; scheduled runs write a log file instead
    upx=False,
    icon=str(here.parent / "src" / "tidyppt_station" / "icon.ico"),  # not part of the runtime
)
coll = COLLECT(exe, a.binaries, a.datas, name="tidyppt-station", upx=False)
