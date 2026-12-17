"""Settings of tidyppt-station, the folder layout and the step "download, then monitor".

tidyppt-station uses tidypptsdd (系统关注, 数据下载) and tidypptsdm (数据监控) as they
are, but keeps its own settings, logs and scheduled tasks, so that it does not get in
the way of tidypptsdd.exe or tidypptsdm.exe on the same computer:

- %APPDATA%\\tidyppt-station\\config.json   sites, passwords, groups, tasks (tidypptsdd's format)
- %APPDATA%\\tidyppt-station\\monitor.json  the settings of 数据监控 (tidypptsdm's format)
- %APPDATA%\\tidyppt-station\\station.json  this program's own: 所属场, 下载完自动监控
- Windows Task Scheduler folder \\tidyppt-station

On the first start the sites, groups and 系统关注 history of tidypptsdd and the
monitor settings of tidypptsdm are copied over, so nothing has to be typed again.

Folders. One data folder (数据下载's 数据文件夹), one subfolder per farm (所属场 of a
site; by default the site's own name):

    <数据文件夹>/<场>/原始数据/NonEmptyCSVs|EmptyCSVs/<栋号>/...   a site named like its farm
    <数据文件夹>/<场>/原始数据/<站点>/NonEmptyCSVs|EmptyCSVs/...    other sites of the farm
    <数据文件夹>/<场>/监控结果/<日期>/index.html                    the farm's monitor

The monitor of a farm reads NonEmptyCSVs of all its sites together.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

APP_NAME = "tidyppt-station"
MODULE = "tidyppt_station"
RAW, RESULTS = "原始数据", "监控结果"
DEFAULTS = {"monitor_after_download": True, "farms": {}, "monitor_farm": ""}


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
    from tidypptsdd import downloader, schedule
    from tidypptsdm import gui as sdm_gui

    old_config = downloader.config_path()
    downloader.APP_NAME = APP_NAME            # config.json, logs, 系统关注历史.csv
    schedule.TASK_FOLDER = APP_NAME           # \tidyppt-station in the Task Scheduler
    schedule.exe_command = _exe_command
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


def raw_folder(root, site: str, s: dict) -> Path:
    """Where a site downloads to."""
    farm = farm_of(site, s)
    base = Path(root) / farm / RAW
    return base if site == farm else base / site


def results_folder(root, farm: str) -> Path:
    return Path(root) / farm / RESULTS


def farm_files(root, farm: str, sites: list[str], s: dict) -> tuple[list[Path], dict[str, list[str]]]:
    """The files with data of all sites of a farm, and the stations found at more than
    one site ({栋号: [站点, ...]}); those are left out, so they are not taken as one."""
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


def clash_text(clashes: dict[str, list[str]]) -> str:
    return "；".join(f"栋号 {st} 在 {'、'.join(at)}" for st, at in sorted(clashes.items()))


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


def monitor_farm(root, farm: str, sites: list[str], s: dict, log) -> dict | None:
    """Run 数据监控 (settings of monitor.json) on all data of a farm; the lines go to
    `log`. Returns run_zh's result (report, folder, ...) or None when it did not run."""
    from tidypptsdm import gui as sdm_gui
    from tidypptsdm._zh import FileSink, TeeSink, open_log, run_zh

    files, clashes = farm_files(root, farm, sites, s)
    if clashes:
        log(f"⚠ 这些栋号在同一个场的多个站点都有数据，没有放进监控：{clash_text(clashes)}")
    if not files:
        log(f"数据监控：场“{farm}”的原始数据里还没有数据文件，不运行监控。")
        return None
    m = sdm_gui.load_settings()
    out = results_folder(root, farm)
    log(f"开始数据监控：场“{farm}”，{len(files)} 个文件，结果写到 {out}")
    handle = open_log(out)  # tidypptsdm.log in the results folder, as tidypptsdm does
    sink = TeeSink(LogSink(log), FileSink(handle) if handle else None)
    try:
        args = sdm_gui.App._monitor_args({**sdm_gui.DEFAULTS, **m})
        return run_zh(files, out, sink, format=m.get("format", "xlsx"), **args)
    except Exception as error:  # noqa: BLE001 - a scheduled run only leaves the log
        log(f"✗ 数据监控出错：{type(error).__name__}: {error}")
        return None
    finally:
        if handle:
            handle.write("\n")
            handle.close()
