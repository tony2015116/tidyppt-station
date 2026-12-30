"""Settings of tidyppt-station, the folder layout and the step "download, then monitor".

tidyppt-station uses tidypptsdd (系统关注, 数据下载) and tidypptsdm (数据监控) as they
are, but keeps its own settings, logs and scheduled tasks, so that it does not get in
the way of tidypptsdd.exe or tidypptsdm.exe on the same computer:

- %APPDATA%\\tidyppt-station\\config.json   sites, passwords, groups, tasks (tidypptsdd's format)
- %APPDATA%\\tidyppt-station\\monitor.json  the settings of 数据监控 (tidypptsdm's format)
- %APPDATA%\\tidyppt-station\\station.json  this program's own: 所属场, 下载完自动监控, 测定日期, 分组的归属站点
- Windows Task Scheduler folder \\tidyppt-station

On the first start the sites, groups and 系统关注 history of tidypptsdd and the
monitor settings of tidypptsdm are copied over, so nothing has to be typed again.

Folders. One data folder (数据下载's 数据文件夹), one subfolder per farm (所属场 of a
site; by default the site's own name):

    <数据文件夹>/<场>/原始数据/NonEmptyCSVs|EmptyCSVs/<测定站>/...   a site named like its farm
    <数据文件夹>/<场>/原始数据/<站点>/NonEmptyCSVs|EmptyCSVs/...    other sites of the farm
    <数据文件夹>/<场>/监控结果/<日期>/index.html                    the farm's monitor

The monitor of a farm reads NonEmptyCSVs of all its sites together.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import shutil
import sys
from pathlib import Path

APP_NAME = "tidyppt-station"
MODULE = "tidyppt_station"
RAW, RESULTS = "原始数据", "监控结果"
CATCH_UP_DAYS = 30        # a daily download also fetches what is missing in the days before (tidypptsdd: 7)
DEFAULTS = {"monitor_after_download": True, "farms": {}, "monitor_farm": "", "monitor_settings_open": True,
            "batch_starts": {}, "batch_ends": {}, "look": "system", "zoom": 1.0, "notify": True, "window": {},
            "group_sites": {}}


def folder() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home() / ".config")
    return Path(base) / APP_NAME


def _exe_command(extra: list[str]) -> list[str]:
    """The command of a scheduled task: this exe, or pythonw -m tidyppt_station."""
    if getattr(sys, "frozen", False):
        return [sys.executable, *extra]
    python = Path(sys.executable)
    windowless = python.with_name("pythonw.exe")
    return [str(windowless if windowless.exists() else python), "-m", MODULE, *extra]


_done = False


def use_own_folder() -> None:
    """Point tidypptsdd and tidypptsdm at this program's settings and task folder.
    Call it once, before any of their settings are read."""
    global _done
    if _done:
        return
    from tidypptsdd import cli as sdd_cli
    from tidypptsdd import downloader, schedule
    from tidypptsdm import gui as sdm_gui

    old_config = downloader.config_path()
    downloader.APP_NAME = APP_NAME            # config.json, logs, 系统关注历史.csv
    schedule.TASK_FOLDER = APP_NAME           # \tidyppt-station in the Task Scheduler
    schedule.exe_command = _exe_command
    sdd_cli.CATCH_UP_DAYS = CATCH_UP_DAYS     # what 所有定时任务 says about a paused task
    old_monitor = Path(sdm_gui.SETTINGS_FILE)
    sdm_gui.SETTINGS_FILE = folder() / "monitor.json"
    _done = True
    copy_old_settings(old_config, old_monitor)


def copy_old_settings(old_config: Path, old_monitor: Path) -> None:
    """First start: take over the sites and groups of tidypptsdd and the monitor
    settings of tidypptsdm. Their scheduled tasks are not taken over: those still
    belong to tidypptsdd.exe and tidypptsdm.exe."""
    here = folder()
    config = here / "config.json"
    if not config.exists() and old_config.exists():
        try:
            data = json.loads(old_config.read_text(encoding="utf-8-sig"))
            data["schedules"], data["alert_schedules"] = [], []
            here.mkdir(parents=True, exist_ok=True)
            config.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            history = old_config.with_name("系统关注历史.csv")
            if history.exists() and not (here / history.name).exists():
                shutil.copy2(history, here / history.name)
        except (OSError, ValueError):
            pass
    monitor = here / "monitor.json"
    if not monitor.exists() and old_monitor.exists():
        try:
            here.mkdir(parents=True, exist_ok=True)
            shutil.copy2(old_monitor, monitor)
        except OSError:
            pass


# ---------------------------------------------------------------- station.json

def load() -> dict:
    s = json.loads(json.dumps(DEFAULTS))
    try:
        s.update(json.loads((folder() / "station.json").read_text(encoding="utf-8")))
    except (OSError, ValueError):
        pass
    return s


def save(s: dict) -> None:
    try:
        folder().mkdir(parents=True, exist_ok=True)
        (folder() / "station.json").write_text(json.dumps(s, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


# ---------------------------------------------------------------- farms and folders

def check_farm_name(name: str) -> str:
    name = name.strip()
    if any(c in name for c in '\\/:*?"<>|'):
        raise ValueError('所属场不能含 \\ / : * ? " < > | 这些字符（它是文件夹名）。')
    return name


def farm_of(site: str, s: dict) -> str:
    """The farm of a site: its 所属场, or the site's own name."""
    return (s.get("farms") or {}).get(site) or site


def farms(sites: list[str], s: dict) -> list[str]:
    seen: list[str] = []
    for site in sites:
        farm = farm_of(site, s)
        if farm and farm not in seen:
            seen.append(farm)
    return seen


def sites_of(farm: str, sites: list[str], s: dict) -> list[str]:
    return [site for site in sites if farm_of(site, s) == farm]


def groups_of(site: str, groups: dict, sites: list[str], s: dict) -> list[str]:
    """The names of the station groups to offer for a site: its own, and those that belong to no
    site (as all did up to 0.3.18), or to one that is deleted. Only for the lists to choose from:
    a group is found by its name whatever its site, so the daily tasks do not depend on this."""
    owners = s.get("group_sites") or {}
    return [name for name in groups if owners.get(name) == site or owners.get(name) not in sites]


def raw_folder(root, site: str, s: dict) -> Path:
    """Where a site downloads to."""
    farm = farm_of(site, s)
    base = Path(root) / farm / RAW
    return base if site == farm else base / site


def task_folder(path: str, root, site: str, s: dict) -> str:
    """Where a daily task of one site downloads to. The task keeps the folder of the day it was
    made; when that is a 原始数据 folder of this layout, the task goes on to the site's folder of
    now, where the monitor reads. A folder that was chosen elsewhere stays."""
    parts = [part for part in re.split(r"[\\/]+", path.strip()) if part]
    return str(raw_folder(root, site, s)) if root and site and (not parts or RAW in parts[-2:]) else path


def results_folder(root, farm: str) -> Path:
    return Path(root) / farm / RESULTS


def farm_files(root, farm: str, sites: list[str], s: dict) -> tuple[list[Path], dict[str, list[str]]]:
    """The files with data of all sites of a farm, and the stations found at more than
    one site ({测定站: [站点, ...]}); those are left out, so they are not taken as one."""
    by_station: dict[str, dict[str, list[Path]]] = {}
    for site in sites_of(farm, sites, s) or [farm]:
        data = raw_folder(root, site, s) / "NonEmptyCSVs"
        if not data.is_dir():
            continue
        for station in sorted(p for p in data.iterdir() if p.is_dir()):
            files = sorted(f for f in station.rglob("*")
                           if f.is_file() and f.suffix.lower() in (".csv", ".txt", ".xlsx"))
            if files:
                by_station.setdefault(station.name, {})[site] = files
    clashes = {st: list(at) for st, at in by_station.items() if len(at) > 1}
    files = [f for st, at in sorted(by_station.items()) if st not in clashes for fs in at.values() for f in fs]
    return files, clashes


def not_downloaded(root, farm: str, sites: list[str], s: dict):
    """For run_zh(): (station, day) -> whether the station's file of that day is missing or not
    complete. False for a station whose files are not in a folder of its name: nobody knows."""
    from .runlog import _saved, filled

    folders = [raw_folder(root, site, s) for site in sites_of(farm, sites, s) or [farm]]
    known: dict[str, list[dict]] = {}

    def missing(station: str, day) -> bool:
        if station not in known:
            known[station] = [saved for folder in folders if (saved := _saved(folder, station))]
        return bool(known[station]) and all(filled(saved, str(day)[:10]) is None for saved in known[station])

    return missing


def clash_text(clashes: dict[str, list[str]]) -> str:
    return "；".join(f"测定站 {st} 在 {'、'.join(at)}" for st, at in sorted(clashes.items()))


# ---------------------------------------------------------------- whole farm downloaded today?
#
# A farm is monitored once, after all of it has been downloaded on a day:
# - after a daily scheduled download: when every daily download task of the farm's
#   sites has finished today (two tasks of one site count as two);
# - after a download in the window: when every site of the farm has been downloaded
#   today (in the window or by a task).
# Paused tasks are not waited for, nor sites whose tasks are all paused.
# Each finished download leaves a small file with the date in 下载记录\, one per task
# and one per site: tasks running at the same time never overwrite each other's record.

DONE_FOLDER = "下载记录"


def _done_file(kind: str, name: str) -> Path:
    safe = "".join("_" if c in '\\/:*?"<>|' else c for c in name)
    return folder() / DONE_FOLDER / f"{kind}-{safe}.txt"


def mark_downloaded(site: str, task: str | None = None, day=None) -> None:
    import datetime as dt

    text = (day or dt.date.today()).isoformat()
    for kind, name in (("site", site), ("task", task)):
        if name:
            path = _done_file(kind, name)
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
            except OSError:
                pass


def covers_yesterday(last: str) -> bool:
    """A download up to this day got the newest data; one of old days only is not "today's download"."""
    import datetime as dt

    return str(last).strip() >= (dt.date.today() - dt.timedelta(days=1)).isoformat()


def downloaded_today(kind: str, name: str, day=None) -> bool:
    import datetime as dt

    try:
        text = _done_file(kind, name).read_text(encoding="utf-8").strip()
    except OSError:
        return False
    return text == (day or dt.date.today()).isoformat()


def farm_tasks(farm: str, schedules: list[dict], s: dict) -> list[str]:
    """The tasks of a farm that run each day (paused ones do not)."""
    return [t["name"] for t in schedules
            if t.get("name") and not t.get("paused") and farm_of(t.get("profile", ""), s) == farm]


def paused_sites(schedules: list[dict]) -> set[str]:
    """The sites that have daily tasks, all of them paused."""
    paused, running = set(), set()
    for t in schedules:
        sites = [site["profile"] for site in t.get("sites") or []] or [t.get("profile", "")]
        (paused if t.get("paused") else running).update(sites)
    return paused - running


def still_waiting(farm: str, sites: list[str], schedules: list[dict], s: dict,
                  task: str | None = None, day=None, got=()) -> list[str]:
    """What the farm still waits for today before it is monitored ([] = monitor now).
    With `task`, a scheduled download just finished: the other tasks of the farm;
    without, a download in the window: the other sites of the farm. `got`: the sites that were
    just downloaded, also when that was for old days, which mark_downloaded() does not record."""
    if task:
        return [f"定时任务“{t}”" for t in farm_tasks(farm, schedules, s)
                if t != task and not downloaded_today("task", t, day)]
    here, paused = sites_of(farm, sites, s), paused_sites(schedules)
    if not paused.issuperset(here):   # a farm that is paused as a whole is downloaded by hand: wait for all of it
        here = [site for site in here if site not in paused]
    return [f"站点“{site}”" for site in here if site not in got and not downloaded_today("site", site, day)]


def waiting_text(farm: str, waiting: list[str]) -> str:
    return (f"场“{farm}”还没有全部下载完（今天还差 {'、'.join(waiting)}），先不监控；"
            "都下载完后自动监控。也可以在“数据监控”页签点“运行监控”。")


# ---------------------------------------------------------------- monitor

class LogSink:
    """Lines of tidypptsdm's run_zh() into a log function (one line each)."""

    def __init__(self, log):
        self.log = log

    def line(self, text: str, tag: str | None = None) -> None:
        for part in str(text).splitlines():
            if part.strip():
                self.log(part)

    def progress(self, text: str, fraction: float) -> None:
        pass

    def detail(self, text: str) -> None:
        pass


def monitor_farm(root, farm: str, sites: list[str], s: dict, log, config=None) -> dict | None:
    """Run 数据监控 (settings of monitor.json) on all data of a farm; the lines go to
    `log`. `config`: tidypptsdd's settings, for the 测定日期 of its tasks. Returns run_zh's result (report, folder, ...) or None when it did not run."""
    from tidypptsdm import gui as sdm_gui
    from tidypptsdm._zh import FileSink, TeeSink, open_log, run_zh

    from . import batches

    files, clashes = farm_files(root, farm, sites, s)
    if clashes:
        log(f"⚠ 这些测定站在同一个场的多个站点都有数据，没有放进监控：{clash_text(clashes)}")
    if not files:
        log(f"数据监控：场“{farm}”的原始数据里还没有数据文件，不运行监控。")
        return None
    m = sdm_gui.load_settings()
    dates, problems = batches.station_dates(farm, config, s) if config else ({}, [])
    for line in problems:
        log(line)
    out = results_folder(root, farm)
    log(f"开始数据监控：场“{farm}”，{len(files)} 个文件，结果写到 {out}")
    handle = open_log(out)  # tidypptsdm.log in the results folder, as tidypptsdm does
    sink = TeeSink(LogSink(log), FileSink(handle) if handle else None)
    try:
        args = sdm_gui.App._monitor_args({**sdm_gui.DEFAULTS, **m})
        return run_zh(files, out, sink, format=m.get("format", "xlsx"), test_dates=dates,
                      not_downloaded=not_downloaded(root, farm, sites, s), **args)
    except Exception as error:  # noqa: BLE001 - a scheduled run only leaves the log
        log(f"✗ 数据监控出错：{type(error).__name__}: {error}")
        return None
    finally:
        if handle:
            handle.write("\n")
            handle.close()


def all_over(result: dict) -> bool:
    """Every batch ended before yesterday: the last test day was monitored before, and its
    alerts are no news."""
    s = result["monitor"].settings
    day = s["end_date"]
    return day in s["end_dates"].values() and day.date() < dt.date.today() - dt.timedelta(days=1)


def monitored_days(result: dict | None) -> tuple[str, str, int | None]:
    """(first day, last day, alerts) of run_zh's result."""
    try:
        from tidypptsdm._watch import listed

        s, alerts = result["monitor"].settings, listed(result["watch"].alerts)      # as many as the tab shows
        return (str(s["start_date"])[:10], str(s["end_date"])[:10], int((alerts["level"] != "absent").sum()))
    except (TypeError, KeyError, AttributeError):
        return "", "", None
