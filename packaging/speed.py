"""How fast the window is, in ms: python packaging/speed.py [folder of another version]
Linux: xvfb-run -a -s "-screen 0 1600x1100x24" python packaging/speed.py

start: from the first line of the program to a drawn window. page: another page is opened.
look, look again: light to dark, the first time and later. rows: a download of 1200 files is
listed. line: one more is done. scroll, size: one step of these.
The last monitor was of 72 stations and 75 days (sample.py). heads, weights, feed: the page 采食头数,
体重中位数 or 采食量汇总 is opened with 7 or with all days; click: on a cell; back: 数据监控 is
opened again while the page is shown; scroll: one turn of the wheel. monitor: what these pages add to a run of the monitor, and
(tables) how long its tables take."""

import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from importlib.util import find_spec
from pathlib import Path
from types import SimpleNamespace

import sample


def measure() -> dict:
    began = time.perf_counter()
    from tidyppt_station import gui, settings
    settings.use_own_folder()
    from tidypptsdd.config import Config, Profile

    Config(profiles=[Profile(name="一场", url="http://a", username="a")], active_profile="一场", groups={"g": "101-120"},
           download_path=str(Path(os.environ["APPDATA"]) / "data"), locations="g").save()
    settings.save({**settings.load(), "look": "light"})
    sample.save("一场")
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

        root.geometry("1080x760")
        app.tabs.select(gui.MONITOR)
        root.update()
        if not hasattr(app.monitor.results, "days"):
            return
        days = app.monitor.results.days
        for name, title in (("heads", "采食头数"), ("weights", "体重中位数"), ("feed", "采食量汇总")):
            for count, label in ((7, "7"), (0, "all")):
                days.set_days(count)
                taken = []
                for _ in range(5):
                    days.choose("警报")
                    root.update()
                    for board in days.boards.values():      # as when it is opened for the first time
                        board.drawn = None
                    at = time.perf_counter()
                    days.choose(title)
                    root.update()
                    taken.append(time.perf_counter() - at)
                found[f"{name} {label}"] = statistics.median(taken)
                if name != "feed":
                    board = days.boards[title]
                    found[f"{name} {label} click"] = middle(lambda i: board.click(SimpleNamespace(
                        x=(board.LEFT + (i % 24 + 0.5) * board.step_x) * board.scale, y=(board.blocks[0][0] + 5) * board.scale)), 9)
                    if not count:
                        found[f"{name} {label} scroll"] = middle(lambda i: board.wheel(1), 20)
                app.tabs.select(gui.DOWNLOAD)
                root.update()
                at = time.perf_counter()
                app.tabs.select(gui.MONITOR)
                root.update()
                found[f"{name} {label} back"] = time.perf_counter() - at

    gui.run_gui(autoclose_ms=100, on_ready=ready)
    return {name: round(1000 * seconds, 1) for name, seconds in found.items()}


def monitor() -> dict:
    """The monitor of the farm in sample.py."""
    from tidypptsdm import _monitor

    visits = sample.visits()
    window = _monitor.Window(visits["date"].min(), visits["date"].max(), sample.DAYS)
    at = time.perf_counter()
    stations = _monitor._station_table(visits, window, 1.5)
    _monitor._house_table(visits, window, None, 2)
    _monitor._pig_table(visits, window, 0.5)
    found = {"tables": time.perf_counter() - at}
    if find_spec("tidyppt_station.daily"):
        from tidyppt_station import daily, weights

        settings = {"house_width": None, "station_width": 2, "iqr_k": 1.5}
        at = time.perf_counter()
        daily.numbers(SimpleNamespace(stations=stations, visits=visits, settings=settings))
        found["added"] = time.perf_counter() - at
        at = time.perf_counter()
        weights.medians(visits, 1.5)
        found["of it weights"] = time.perf_counter() - at
    assert len(visits) > 800_000
    return {name: round(1000 * seconds) for name, seconds in found.items()}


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
    if os.environ.get("SPEED"):
        print(json.dumps(measure()))
    else:
        main()
        print("monitor: " + ", ".join(f"{name} {ms}" for name, ms in monitor().items()))
