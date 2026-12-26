"""Entry point of the exe: without arguments the window opens;
with arguments it is the command line (`tidyppt-station.exe run ...`).

The exe and _internal hold Python and the libraries (the runtime), which rarely change.
The program itself is in app\\<version>, so that an update only adds a small folder there
(src/tidyppt_station/update.py, packaging/make_app.py). This file is part of the runtime:
it only chooses the version, and keeps working with every later one.
"""

import datetime
import json
import os
import sys
import traceback
from pathlib import Path

PACKAGES = ("tidyppt_station", "tidypptsdd", "tidypptsdm")


def app_folders(root: Path) -> list[Path]:
    """The version in current.txt first, then the others, newest first."""
    if one := os.environ.get("TIDYPPT_STATION_APP"):  # an update looks whether the new version starts
        return [Path(one)]
    runtime = (Path(sys._MEIPASS) / "runtime.txt").read_text(encoding="utf-8").strip()
    found = {}
    for folder in root.iterdir():
        try:
            manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
            if manifest["runtime"] == runtime:
                found[folder.name] = tuple(int(n) for n in manifest["version"].split("."))
        except (OSError, ValueError, KeyError):
            continue
    names = sorted(found, key=found.get, reverse=True)
    try:
        current = (root / "current.txt").read_text(encoding="utf-8").strip()
    except OSError:
        current = ""
    names.sort(key=lambda name: name != current)
    return [root / name for name in names]


def note(text: str) -> None:
    try:
        path = Path(os.environ.get("APPDATA") or Path.home()) / "tidyppt-station" / "logs" / "update.log"
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(f"[{datetime.datetime.now():%Y-%m-%d %H:%M:%S}] {text}\n")
    except OSError:
        pass


def load_main():
    """The main function of the first version that can be loaded."""
    error = None
    for folder in app_folders(Path(sys.executable).parent / "app"):
        sys.path.insert(0, str(folder))
        try:
            from tidypptsdd._tkcheck import setup_tcl_tk
            from tidyppt_station.cli import main

            setup_tcl_tk()
            return main
        except Exception as problem:  # noqa: BLE001 - whatever it is, an older version may work
            error = problem
            note(f"{folder.name} 打不开，换用另一个版本：\n{traceback.format_exc()}")
            sys.path.remove(str(folder))
            for name in [n for n in sys.modules if n.split(".")[0] in PACKAGES]:
                del sys.modules[name]
    raise SystemExit(f"app 文件夹里没有能用的版本，请重新下载完整的程序。{error or ''}")


def start() -> int:
    if not os.environ.get("TIDYPPT_STATION_APP"):
        return load_main()()
    # An update tries a new version. A program without a console shows an error in a box and
    # waits for a click: here nobody may see it, so the error goes to the log.
    try:
        return load_main()()
    except BaseException:  # noqa: BLE001 - SystemExit too
        note(f"新版本没能启动：\n{traceback.format_exc()}")
        return 1


if __name__ == "__main__":
    sys.exit(start())
