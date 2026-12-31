"""The numbers of 运行统计, from the records of the runs (runlog.py) and the files on the disk.

A day is the day of the run (the data are those of the day before). For 数据下载 and for
数据监控 each day is one of

    ok     every file that was asked for came (无数据 is fine too); the monitor was done
    late   已补上: it failed or did not run, but all of its files are there now, whoever fetched
           them; a later monitor covered the data of that day
    fail   at least one file could not be downloaded, and is still missing; the monitor failed
    off    a daily task did not run, and its data are still missing; the monitor did not run
    None   nothing to say: no records and no files, no daily tasks, or today's are not due yet

Days before the first record (before this version) are judged by the files alone: a day on
which files were downloaded is ok. Why something failed then is not known.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from pathlib import Path

from . import fill, runlog, settings

STATES = ("ok", "late", "fail", "off")
NAMES = {"ok": "成功", "late": "已补上", "fail": "失败", "off": "没运行", None: ""}
OFF = "这一天没有运行记录，可能电脑没开机"
CUT = "运行到一半中断了（可能关机或程序被关闭）"
RUNNING = dt.timedelta(hours=3)      # a download without an end may still be going on for this long
DUE = dt.timedelta(hours=1)          # a daily task that did not start this long after its time did not run
DOWNLOAD, MONITOR = "数据下载", "数据监控"


@dataclass
class Row:
    """A line of 失败和没运行."""
    day: str
    kind: str
    batch: str
    stations: str
    data_days: str
    reason: str
    now: str
    state: str                                               # late, fail or off
    missing: list[tuple[str, str, str]] = field(default_factory=list)   # (site, station, data day)


@dataclass
class Day:
    day: str
    download: str | None = None
    monitor: str | None = None
    ok: int | None = None
    empty: int | None = None
    fail: int | None = None
    alerts: int | None = None
    note: str = ""
    monitored: str = ""                  # when, and by hand or not, for the mouse over the day


@dataclass
class Batch:
    name: str
    sites: str
    count: dict
    last_failure: str
    worst: str


@dataclass
class Result:
    farm: str
    batch: str
    days: list[Day]                  # oldest first
    rows: list[Row]                  # newest first
    batches: list[Batch]

    def count(self, kind: str) -> dict:
        states = [d.download if kind == DOWNLOAD else d.monitor for d in self.days]
        return {state: states.count(state) for state in STATES}

    def missing(self) -> dict[str, list[str]]:
        """{station: [data day, ...]} that are not there yet."""
        out: dict[str, set] = {}
        for row in self.rows:
            for _, station, day in row.missing:
                out.setdefault(station, set()).add(day)
        return {station: sorted(days) for station, days in sorted(out.items())}


def summary(result: Result, kind: str) -> str:
    count = result.count(kind)
    if not any(count.values()):
        return ""
    return f"近{len(result.days)}天　" + " · ".join(f"{NAMES[s]} {count[s]} 天" for s in STATES)


def short(day: str) -> str:
    return day[5:]


def moment(run: dict) -> str:
    """'07:50 自动'"""
    return f"{run['at'][11:16]} {'手动' if run['how'] == '手动' else '自动'}"


def times(runs: list[dict]) -> str:
    """When the monitors of a day ran: all of up to three, else the first and the last."""
    if len(runs) == 1:
        return f"，{moment(runs[0])}"
    texts = [moment(run) for run in runs]
    return f" {len(runs)} 次：" + ("、".join(texts) if len(runs) < 4 else f"{texts[0]} … {texts[-1]}")


def join(items, limit: int = 6) -> str:
    items = list(items)
    return "、".join(items[:limit]) + (f" 等 {len(items)} 个" if len(items) > limit else "")


class _Files:
    """The files of a farm's sites, each folder read once."""

    def __init__(self, root: str, s: dict):
        self.root, self.s = root, s
        self.saved: dict[tuple[str, str], dict] = {}
        self.known: dict[tuple[str, str, str], tuple | None] = {}

    def of(self, site: str, station: str) -> dict:
        key = site, station
        if key not in self.saved:
            self.saved[key] = runlog._saved(settings.raw_folder(self.root, site, self.s), station) if self.root else {}
        return self.saved[key]

    def filled(self, unit: tuple[str, str, str]) -> tuple[str, bool] | None:
        if unit not in self.known:
            self.known[unit] = runlog.filled(self.of(*unit[:2]), unit[2])
        return self.known[unit]

    def stations(self, site: str) -> list[str]:
        from tidypptsdd.downloader import REPORT_FOLDERS

        folder = settings.raw_folder(self.root, site, self.s)
        return sorted({p.name for kind in REPORT_FOLDERS if (folder / kind).is_dir()
                       for p in (folder / kind).iterdir() if p.is_dir()})


def compute(root: str, farm: str, config, s: dict, records: list[dict], days: int = 30, batch: str = "",
            now: dt.datetime | None = None) -> Result:
    """The last `days` days of a farm; batch: only the batch of this name (see batches.py)."""
    return _Farm(root, farm, config, s, records, days, now or dt.datetime.now()).result(batch)


class _Farm:
    def __init__(self, root, farm, config, s, records, days, now):
        self.farm, self.now, self.today = farm, now, now.date().isoformat()
        self.dates = [(now.date() - dt.timedelta(days=n)).isoformat() for n in range(days - 1, -1, -1)]
        self.files = _Files(root, s)
        self.config, self.s, self.rules = config, s, {}
        self.sites = settings.sites_of(farm, [p.name for p in config.profiles], s) or [farm]
        self.plans = [r for r in records if r["kind"] == "plan"]
        self.since = records[0]["at"][:10] if records else "9999"
        self.current = [t for t in runlog.by_batch(runlog.tasks_now(config, s)) if t["farm"] == farm]
        ends = {r["id"]: r for r in records if r["kind"] == "download-end"}
        self.runs: dict[str, list[tuple[dict, dict | None]]] = {}
        for r in records:
            if r["kind"] == "download" and r.get("farm") == farm:
                self.runs.setdefault(r["at"][:10], []).append((r, ends.get(r["id"])))
        self.monitors = [r for r in records if r["kind"] == "monitor" and r.get("farm") == farm]
        self.root = root
        self._old: dict | None = None

    # ------------------------------------------------------------ what was planned
    def plan(self, day: str) -> dict:
        """The daily tasks of the farm on a day, by batch: the last ones noted up to its end."""
        found = next((p for p in reversed(self.plans) if p["at"][:10] <= day), None)
        if found is None:
            return {"tasks": [], "monitor": False}
        return {"tasks": [t for t in runlog.by_batch(found["tasks"]) if t["farm"] == self.farm],
                "monitor": found["monitor"]}

    def planned(self, task: dict, day: str) -> bool:
        """Whether the task was there at its time of the day: one added at noon runs from tomorrow on."""
        moment = f"{day}T{task['time'].zfill(5)}:59"
        before = next((p for p in reversed(self.plans) if p["at"] <= moment), None)
        return bool(before) and any(
            (t["task"], t["name"]) == (task["task"], task["name"]) for t in runlog.by_batch(before["tasks"]))

    def due(self, task: dict, day: str) -> bool:
        if day < self.today:
            return True
        try:
            hour, minute = map(int, task["time"].split(":"))
        except ValueError:
            return True
        return self.now >= dt.datetime.combine(self.now.date(), dt.time(hour, minute)) + DUE

    def batch_of(self, run: dict, unit: tuple[str, str, str], tasks: list[dict]) -> str:
        site, station, _ = unit
        here = [t for t in tasks if station in t["sites"].get(site, [])]
        if run.get("task"):
            return next((t["name"] for t in here if t["task"] == run["task"]), run["task"])
        return next((t["name"] for t in here), "手动")

    # ------------------------------------------------------------ downloads
    def download(self, day: str, only: str) -> tuple[Day, list[Row], set[str], bool]:
        """The day, its rows, the batches that did not finish, and whether something is still to come."""
        out, plan = Day(day), self.plan(day)
        units: dict[tuple, tuple[str, str, str]] = {}          # unit -> (state, reason, batch)
        waiting, retry = False, ""
        ran: dict[str, set[tuple[str, str]]] = {}             # task -> its (site, station)
        for run, end in self.runs.get(day, []):
            began = dt.datetime.fromisoformat(run["at"])
            if run.get("task"):
                ran.setdefault(run["task"], set()).update(
                    (site, station) for site, stations in run["sites"].items() for station in stations)
            if end is None and self.now - began < RUNNING:
                waiting = True
                continue
            if end is None:
                found = {(site, station, d): ("fail", CUT) for site, stations in run["sites"].items()
                         for station in stations for d in run["days"]}
            else:
                found = {tuple(key.split("|")): tuple(value) for key, value in end["files"].items()}
                retry = end.get("retry", "") if run.get("task") else retry
            for unit, (state, reason) in found.items():
                if len(unit) == 3 and not (state == "fail" and units.get(unit, ("",))[0] in ("ok", "empty")):
                    units[unit] = state, reason, self.batch_of(run, unit, plan["tasks"])
        if retry and day == self.today and f"{self.now:%H:%M}" < retry:
            waiting = True
        else:
            retry = ""
        before = (dt.date.fromisoformat(day) - dt.timedelta(days=1)).isoformat()
        expected = set()
        for task in plan["tasks"]:
            if task["task"] in ran:       # a batch that was added after the run is not missed that day
                own = {(site, station) for site, stations in task["sites"].items() for station in stations}
                if task["name"] == task["task"] or own & ran[task["task"]]:
                    expected.add(task["name"])
                continue
            if not self.planned(task, day):
                continue
            if not self.due(task, day):
                waiting = True
                continue
            expected.add(task["name"])
            for site, stations in task["sites"].items():
                for station in stations:
                    if (site, station, before) not in units:
                        units[site, station, before] = "off", OFF, task["name"]
        # a file that was there by the end of the day: it came some other way, or was complete before
        bad = {}
        for unit, (state, reason, name) in units.items():
            if state in ("fail", "off"):
                file = self.files.filled(unit)
                if not (file and file[0] <= day):
                    bad[unit] = state, reason, name, file
        open_batches = {name for state, _, name, _ in bad.values() if state == "off"}
        for name in expected & {b[2] for b in bad.values()}:     # not one file of it came
            if not any(u[2] == name and u[0] in ("ok", "empty") for u in units.values()):
                open_batches.add(name)
        if only:
            units = {unit: u for unit, u in units.items() if u[2] == only}
            bad = {unit: b for unit, b in bad.items() if b[2] == only}
            expected &= {only}
        tried = [u[0] for unit, u in units.items() if unit not in bad and u[0] in ("ok", "empty")]
        out.ok, out.empty = tried.count("ok"), tried.count("empty")
        out.fail = sum(b[0] == "fail" for b in bad.values())
        if bad:
            states = {b[0] for b in bad.values() if b[3] is None}
            out.download = "late" if not states else "fail" if "fail" in states else "off"
        elif expected or any(not only or run.get("task") == only for run, _ in self.runs.get(day, [])) or tried:
            out.download = "ok"
        elif day <= self.since:
            self.from_files(out, only)
        if waiting and out.download in ("ok", "off") and day == self.today:
            out.download = None       # not all of today's downloads are done
        if out.download is None or (out.download in ("off", "late") and not (tried or out.fail)):
            out.ok = out.empty = out.fail = None
        elif day <= self.since and not (tried or bad) and out.ok == 0:
            self.from_files(out, only)
        return out, self.rows(day, bad, expected, retry, only), open_batches, waiting

    def from_files(self, out: Day, only: str) -> None:
        """A day without records: the files that were downloaded on it."""
        if self._old is None:
            self._old = {}
            for site in self.sites if self.root else []:
                for station in self.files.stations(site):
                    for found in self.files.of(site, station).values():
                        for date, file in found:
                            self._old.setdefault(date, []).append((site, station, file.parent.parent.name == "EmptyCSVs"))
        wanted = {(site, station) for t in self.current if t["name"] == only
                  for site, stations in t["sites"].items() for station in stations}
        files = [f for f in self._old.get(out.day, []) if not only or f[:2] in wanted]
        if files:
            out.download, out.fail, out.note = "ok", 0, "按已保存的文件推算"
            out.empty = sum(f[2] for f in files)
            out.ok = len(files) - out.empty

    def rows(self, day: str, bad: dict, expected: set, retry: str, only: str) -> list[Row]:
        groups: dict[tuple, dict] = {}
        off = {b[2] for b in bad.values() if b[0] == "off"}
        for unit, (state, reason, name, file) in bad.items():
            if state == "off" and len(off) > 1 and off == expected:
                name = "全部"
            groups.setdefault((state, name, reason), {})[unit] = file
        out = []
        for (state, name, reason), units in groups.items():
            stations = list(dict.fromkeys(u[1] for u in units))
            whole = {st for t in self.plan(day)["tasks"] if name in ("全部", t["name"])
                     for sts in t["sites"].values() for st in sts}
            missing = [u for u, file in units.items() if file is None]
            text = (f"全部 {len(stations)} 台" if len(stations) > 1 and whole == set(stations) else join(stations))
            out.append(Row(day, DOWNLOAD, name, text, join(sorted({short(u[2]) for u in units}), 4), reason,
                           self.now_text(day, units, missing, retry), "late" if not missing else state, missing))
        return sorted(out, key=lambda r: r.state != "fail")

    def now_text(self, day: str, units: dict, missing: list, retry: str) -> str:
        if not missing:
            last = max(date for date, _ in units.values())
            empty = sum(nothing for _, nothing in units.values())
            note = "" if not empty else "（无数据）" if empty == len(units) else f"（{empty} 个无数据）"
            return f"{short(last)} {self.how(last, next(u for u, f in units.items() if f[0] == last))}补上{note}"
        if len(missing) < len(units):
            return f"还缺 {join(dict.fromkeys(u[1] for u in missing), 3)}，其余已补上"
        if retry:
            return f"还缺，{retry} 自动重试"
        return "还缺，下次定时自动补下" if all(map(self.comes_again, missing)) else "还缺，请手动补下"

    def comes_again(self, unit: tuple[str, str, str]) -> bool:
        """Whether tomorrow's daily run fetches this file (the rule is in fill.py)."""
        site, station, day = unit
        if site not in self.rules:
            self.rules[site] = fill.Rule(site, self.config, self.s)
        return (self.rules[site].wants(station, day, self.files.of(site, station), self.today)
                and any(station in t["sites"].get(site, []) for t in self.current))

    def how(self, date: str, unit: tuple) -> str:
        key = "|".join(unit)
        for run, end in self.runs.get(date, []):
            if end and end["files"].get(key, [""])[0] in ("ok", "empty"):
                return "手动" if run["how"] == "手动" else "自动"
        return "已"

    # ------------------------------------------------------------ monitor
    def monitor(self, day: Day, open_batches: set[str], waiting: bool) -> Row | None:
        here = [r for r in self.monitors if r["at"][:10] == day.day]
        plan = self.plan(day.day)
        if done := [r for r in here if r["ok"]]:
            day.monitor, day.alerts = "ok", done[-1].get("alerts")
            day.monitored = times(done)
            return None
        if day.day <= self.since and not here and self.report_of(day.day):
            day.monitor, day.monitored = "ok", "（按报告推算，没有记下时间）"
            return None
        if here:
            state, reason = "fail", here[-1]["reason"]
        elif not plan["monitor"] or waiting or not any(self.planned(t, day.day) for t in plan["tasks"]):
            return None
        else:
            state, reason = "off", (f"{join(sorted(open_batches), 3)} 没有下载完，没有开始监控"
                                    if open_batches and self.runs.get(day.day) else OFF)
        data = (dt.date.fromisoformat(day.day) - dt.timedelta(days=1)).isoformat()
        later = next((r for r in self.monitors if r["ok"] and r["at"][:10] > day.day
                      and r.get("from") and r["from"] <= data <= r["to"]), None)
        day.monitor = "late" if later else state
        day.monitored = f"，{short(later['at'][:10])} {moment(later)}" if later else times(here) if here else ""
        now = (f"{short(later['at'][:10])} {'手动' if later['how'] == '手动' else '自动'}补上" if later
               else "还没补上，下次监控时补" if self.monitored_again(data) else "还没补上，请手动运行监控")
        return Row(day.day, MONITOR, "全场", "", "", reason, now, day.monitor)

    def monitored_again(self, data: str) -> bool:
        """Whether the days of the next monitor (as many as last time) still include this one."""
        last = next((r for r in reversed(self.monitors) if r["ok"] and r.get("from")), None)
        span = (dt.date.fromisoformat(last["to"]) - dt.date.fromisoformat(last["from"])).days + 1 if last else 7
        return data >= (self.now.date() - dt.timedelta(days=span)).isoformat()

    def report_of(self, day: str) -> bool:
        if self._reports is None:
            self._reports = set()
            folder = settings.results_folder(self.root, self.farm) if self.root else Path("-")
            for report in folder.glob("????-??-??/index.html"):
                self._reports.add(dt.date.fromtimestamp(report.stat().st_mtime).isoformat())
        return day in self._reports

    _reports: set | None = None

    # ------------------------------------------------------------ all of it
    def result(self, only: str) -> Result:
        days, rows, per_batch = [], [], {t["name"]: [] for t in self.current}
        for date in self.dates:
            day, found, open_batches, waiting = self.download(date, only)
            monitor = self.monitor(day, open_batches, waiting)
            here = found + ([monitor] if monitor else [])
            if not day.note:
                day.note = "；".join(dict.fromkeys(
                    (f"{r.stations}：" if r.kind == DOWNLOAD and r.reason != OFF else "") + r.reason.rstrip("。")
                    for r in here))
            days.append(day)
            rows = here + rows
            for name in per_batch:
                if not only or name == only:
                    per_batch[name].append(self.download(date, name)[:2])
        return Result(self.farm, only, days, rows, [self.batch(name, found) for name, found in per_batch.items() if found])

    def batch(self, name: str, days: list[tuple[Day, list[Row]]]) -> Batch:
        states = [d.download for d, _ in days]
        failed: dict[str, int] = {}
        last = ""
        for day, rows in days:
            hit = {u for r, u in self.failed_units(day.day, name)}
            for station in hit:
                failed[station] = failed.get(station, 0) + 1
            last = day.day if hit else last
        worst = sorted(failed.items(), key=lambda kv: (-kv[1], kv[0]))
        sites = dict.fromkeys(site for t in self.current if t["name"] == name for site in t["sites"])
        return Batch(name, "、".join(sites), {s: states.count(s) for s in STATES}, last,
                     join((f"{station}（{n} 天）" for station, n in worst), 4))

    def failed_units(self, day: str, name: str):
        """(run, station) of a batch that failed on a day, whether it was fetched later or not."""
        tasks = self.plan(day)["tasks"]
        for run, end in self.runs.get(day, []):
            if not run.get("task") or end is None:
                continue
            for key, (state, _) in end["files"].items():
                if state == "fail" and key.count("|") == 2:
                    site, station, data = key.split("|")
                    if self.batch_of(run, (site, station, data), tasks) != name:
                        continue
                    file = self.files.filled((site, station, data))
                    if not (file and file[0] <= day):
                        yield run["id"], station
