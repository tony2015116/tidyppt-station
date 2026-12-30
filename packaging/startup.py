"""Where the time goes when the exe is opened (Windows): from the double click to the window.

    python packaging/startup.py dist/tidyppt-station [folder of another release]

whole: until the window is on the screen; the first time in a new folder, and later times.
The last monitor was of 72 stations and 75 days (sample.py), which the window shows.
steps: a copy of the program in another folder notes the time of each step (the exe opens it
through TIDYPPT_STATION_APP, as an update does); the program itself knows nothing of this."""

import ctypes
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import sample

TIMES = 5

PROBE = '''
import ctypes, json, os, sys, time
from tidyppt_station._version import __version__

def born():
    """When this process was made, on the clock of time.time()."""
    made, a, b, c = (ctypes.c_ulonglong() for _ in range(4))
    kernel = ctypes.windll.kernel32
    kernel.GetCurrentProcess.restype = ctypes.c_void_p
    kernel.GetProcessTimes(ctypes.c_void_p(kernel.GetCurrentProcess()), *(ctypes.byref(x) for x in (made, a, b, c)))
    return made.value / 1e7 - 11644473600

steps, last = {}, [born()]

def step(name):
    now = time.time()
    steps[name] = steps.get(name, 0) + now - last[0]
    last[0] = now

step("exe and Python")

def main():
    import tkinter
    step("tkinter")
    import tidypptsdd.gui
    step("tidypptsdd")
    import tidypptsdm.gui
    step("tidypptsdm")
    from tidyppt_station import gui, statspage, theme
    step("tidyppt_station")

    inside = {}
    def clock(owner, name, label):
        old = getattr(owner, name)
        def new(*args, **options):
            at = time.time()
            try:
                return old(*args, **options)
            finally:
                inside[label] = inside.get(label, 0) + time.time() - at
        setattr(owner, name, new)
    clock(theme, "apply", "theme")
    clock(gui.StationApp, "_build_settings", "settings page")
    clock(gui.StationApp, "_build_download", "download page")
    clock(gui.AlertPanel, "__init__", "alerts page")
    clock(gui.MonitorPanel, "__init__", "monitor page")
    clock(gui.StatsPage, "__init__", "stats page")

    def ready(app):
        step("window made")
        app.root.update()
        step("window drawn")
        from tidyppt_station import later
        later.load()
        step("then libraries")
        with open(os.environ["PROBE_OUT"], "w") as out:
            json.dump([steps, inside], out)
        os._exit(0)
    gui.run_gui(on_ready=ready)
'''


def window_of(pid: int) -> bool:
    """Has the process a window that is shown?"""
    user, found = ctypes.windll.user32, []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def each(handle, _):
        owner = ctypes.c_ulong()
        user.GetWindowThreadProcessId(ctypes.c_void_p(handle), ctypes.byref(owner))
        if owner.value == pid and user.IsWindowVisible(ctypes.c_void_p(handle)):
            found.append(handle)
        return True
    user.EnumWindows(each, None)
    return bool(found)


def whole(exe: Path, env: dict) -> float:
    began = time.perf_counter()
    run = subprocess.Popen([str(exe)], env=env)
    try:
        while not window_of(run.pid):
            if run.poll() is not None or time.perf_counter() - began > 60:
                sys.exit(f"{exe} shows no window")
            time.sleep(0.01)
        return 1000 * (time.perf_counter() - began)
    finally:
        run.kill()
        run.wait()
        time.sleep(0.5)


def main():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        temp = Path(temp)
        env = {**os.environ, "APPDATA": str(temp / "appdata")}
        os.environ["APPDATA"] = env["APPDATA"]
        from tidyppt_station import results, settings
        settings.use_own_folder()
        from tidypptsdd.config import Config, Profile
        Config(profiles=[Profile(name="一场", url="http://a", username="a")], active_profile="一场",
               download_path=str(temp / "data"), locations="101-120").save()

        for i, folder in enumerate(sys.argv[1:3]):
            copy = temp / f"copy{i}"
            shutil.copytree(folder, copy)
            sample.write(results.file("一场"), daily=any(copy.rglob("tidyppt_station/weights.py*")) or any(copy.rglob("weights*.pyc")))
            runs = [whole(copy / "tidyppt-station.exe", env) for _ in range(TIMES + 1)]
            print(f"whole, {'this version' if not i else 'the other'}: first {runs[0]:.0f}, "
                  f"later {statistics.median(runs[1:]):.0f}")

        sample.write(results.file("一场"), daily=True)
        root = Path(sys.argv[1]) / "app"
        probe = temp / "probe"
        shutil.copytree(root / (root / "current.txt").read_text().strip(), probe)
        (probe / "tidyppt_station" / "cli.py").write_text(PROBE, encoding="utf-8")
        for old in (probe / "tidyppt_station" / "__pycache__").glob("cli.*"):
            old.unlink()
        runs = []
        for _ in range(TIMES + 1):
            out = temp / "times.json"
            subprocess.run([str(Path(sys.argv[1]) / "tidyppt-station.exe")], timeout=60, check=True,
                           env={**env, "TIDYPPT_STATION_APP": str(probe), "PROBE_OUT": str(out)})
            runs.append(json.loads(out.read_text()))
        for title, part in (("steps", 0), ("in window made", 1)):
            print(f"{title}: " + ", ".join(
                f"{name} {1000 * statistics.median(run[part][name] for run in runs[1:]):.0f}" for name in runs[0][part]))


if __name__ == "__main__":
    main()
