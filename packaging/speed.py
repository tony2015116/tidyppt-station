"""How fast the window is, in ms: python packaging/speed.py [folder of another version]
Linux: xvfb-run -a -s "-screen 0 1600x1100x24" python packaging/speed.py

start: from the first line of the program to a drawn window. page: another page is opened.
look, look again: light to dark, the first time and later. rows: a download of 1200 files is
listed. line: one more is done. scroll, size: one step of these."""

import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def measure() -> dict:
    began = time.perf_counter()
    from tidyppt_station import gui, settings
    settings.use_own_folder()
    from tidypptsdd.config import Config, Profile

    Config(profiles=[Profile(name="一场", url="http://a", username="a")], active_profile="一场", groups={"g": "101-120"},
           download_path=str(Path(os.environ["APPDATA"]) / "data"), locations="g").save()
    settings.save({**settings.load(), "look": "light"})
    found = {}

    def ready(app):
        root = app.root
        root.update()
        found["start"] = time.perf_counter() - began

        def middle(do, times: int) -> float:
            taken = []
            for i in range(times):
                at = time.perf_counter()
                do(i)
                root.update()
                taken.append(time.perf_counter() - at)
            return statistics.median(taken)

        middle(app.tabs.select, 5)
        found["page"] = middle(lambda i: app.tabs.select(i % 5), 20)
        found["look"] = middle(lambda i: app.toggle_look(), 1)
        found["look again"] = middle(lambda i: app.toggle_look(), 5)
        app.tabs.select(gui.DOWNLOAD)
        files = [(f"2026-12-{day:02d}", str(station)) for day in range(1, 31) for station in range(100, 140)]
        found["rows"] = middle(lambda i: app.table.start(files), 3)
        app.append("登录成功。")
        found["line"] = middle(lambda i: app.append(
            f"✓ 测定站 {files[i][1]}，{files[i][0]}：有数据 → NonEmptyCSVs\\{files[i][1]}\\a.csv"), 60)
        found["scroll"] = middle(lambda i: app.table.tree.yview_moveto(i / 40), 40)
        found["size"] = middle(lambda i: root.geometry(("1000x700", "1080x660")[i % 2]), 10)

    gui.run_gui(autoclose_ms=100, on_ready=ready)
    return {name: round(1000 * seconds, 1) for name, seconds in found.items()}


def main():
    here = Path(__file__).resolve().parent.parent
    for name, folder in [("this version", here), *(("the other", Path(f).resolve()) for f in sys.argv[1:2])]:
        runs = []
        for _ in range(5):
            with tempfile.TemporaryDirectory() as home:
                done = subprocess.run([sys.executable, __file__], capture_output=True, text=True, encoding="utf-8", env={
                    **os.environ, "APPDATA": home, "PYTHONPATH": str(folder / "src"), "SPEED": "1", "PYTHONIOENCODING": "utf-8"})
            if done.returncode:
                sys.exit(done.stderr)
            runs.append(json.loads(done.stdout.splitlines()[-1]))
        print(f"{name}: " + ", ".join(f"{key} {statistics.median(run[key] for run in runs)}" for key in runs[0]))


if __name__ == "__main__":
    print(json.dumps(measure())) if os.environ.get("SPEED") else main()
