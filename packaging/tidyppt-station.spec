# PyInstaller spec: build with `pyinstaller packaging/tidyppt-station.spec`
# (from the repository root, with the package installed: pip install .[exe]).
# Playwright's driver is bundled by the PyInstaller hook; no browser is bundled:
# the exe drives the Chrome or Edge installed on the computer.
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

here = Path(SPECPATH)

a = Analysis(
    [str(here / "tidyppt_station_app.py")],
    datas=collect_data_files("tidypptsdm"),          # report templates, example data
    hiddenimports=["tidyppt_station.gui", "tidypptsdd.gui", "tidypptsdd.schedule", "tidypptsdd.config",
                   "tidypptsdd.alerts", "tidypptsdm.gui", "openpyxl.cell._writer"],
    excludes=["IPython", "jupyter", "notebook", "pytest", "scipy", "PyQt5", "PyQt6", "PySide2",
              "PySide6", "matplotlib.backends.backend_qtagg", "matplotlib.backends.backend_qt5agg",
              "matplotlib.backends.backend_webagg", "matplotlib.backends.backend_gtk3agg"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="tidyppt-station",
    console=False,          # a window app; scheduled runs write a log file instead
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="tidyppt-station", upx=False)
