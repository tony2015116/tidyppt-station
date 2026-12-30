"""运行统计 按数据日期: is the file of every station there for each data day, and was it monitored.

runstats.py counts the days on which something ran. Here a day is a day of data; who downloaded
it, and when, does not matter. What is expected are the stations of the daily tasks, from 始测日期
to 结测日期 of their batch; without 始测日期 from the first day of which the farm has any data.
A farm without daily tasks: the stations that have a folder.

A file is ok, empty (无数据, which is fine too) or miss. A day of 数据下载 is

    ok     the file of every station is there
    part   of some stations only
    miss   of none
    wait   yesterday, while today's download can still be going on
    None   nothing is expected

and a day of 数据监控

    ok     a monitor covered it, with all the files that are there now
    part   files came after the last monitor that covered it
    miss   no monitor covered it
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

from . import batches, groups, runlog, runstats, settings
from .runstats import DOWNLOAD, MONITOR

STATES = ("ok", "part", "miss")
NAMES = {"ok": "完成", "part": "部分", "miss": "没有", "wait": "等今天下载", None: ""}
MONITORED = {"ok": "监控过", "part": "要再监控", "miss": "没监控", None: ""}
FILES = {"ok": "有数据", "empty": "无数据", "miss": "缺", "wait": "等今天下载", None: ""}
BY_HAND = "手动"


@dataclass
class Station:
    name: str
    site: str
    batch: str
    days: list[str | None]           # ok, empty, miss, wait, or None (not expected), one for each day

    @property
    def missing(self) -> int:
        return self.days.count("miss")


@dataclass
class DataDay:
    day: str
    download: str | None = None
    monitor: str | None = None
    ok: int = 0
    empty: int = 0
    miss: int = 0
    to_come: bool = False            # yesterday, while today's download can still be going on


@dataclass
class DataResult:
    farm: str
    batch: str = ""
    days: list[DataDay] = field(default_factory=list)            # oldest first, up to yesterday
    stations: list[Station] = field(default_factory=list)

    def count(self, kind: str) -> dict:
        states = [d.download if kind == DOWNLOAD else d.monitor for d in self.days]
        return {state: states.count(state) for state in STATES}

    def rows(self, merged: bool = True, day: str = "") -> list[list[Station]]:
        """The stations, those that miss the most first; merged: those of a batch with the same days
        are one row; day: only those that miss this day."""
        at = next((i for i, d in enumerate(self.days) if d.day == day), None)
        groups: dict[tuple, list[Station]] = {}
        for n, s in enumerate(self.stations):
            if at is None or s.days[at] == "miss":
                groups.setdefault((s.batch, s.site, tuple(s.days)) if merged else (n,), []).append(s)
        return sorted(groups.values(), key=lambda group: -group[0].missing)

    def missing(self, day: str = "") -> list[tuple[str, str, str]]:
        """(site, station, data day) of the files that are not there; day: only of this day."""
        return [(s.site, s.name, d.day) for s in self.stations for d, state in zip(self.days, s.days)
                if state == "miss" and day in ("", d.day)]

    def spans(self) -> dict[tuple[str, str], tuple]:
        """{(site, station): the days that are expected}: those with the same ones are downloaded together.
        Yesterday is left out, which may still be to come for some of them."""
        return {(s.site, s.name): tuple(state is not None for state in s.days[:-1]) for s in self.stations}


def names_text(names: list[str], limit: int = 0) -> str:
    """['101', '102', '103', '205'] -> '101-103、205'"""
    out: list[list[str]] = []
    for name in sorted(dict.fromkeys(names), key=lambda n: (not n.isdecimal(), int(n) if n.isdecimal() else 0, n)):
        if out and name.isdecimal() and out[-1][-1].isdecimal() and int(name) == int(out[-1][-1]) + 1:
            out[-1].append(name)
        else:
            out.append([name])
    texts = [run[0] if len(run) == 1 else f"{run[0]}-{run[-1]}" for run in out]
    return "、".join(texts[:limit or None]) + (" 等" if limit and len(texts) > limit else "")


def _expected(farm: str, config, s: dict, files: runstats._Files) -> dict[tuple[str, str], list[tuple]]:
    """{(site, station): [(batch, first or "", last day or "", time of the task), ...]}"""
    out: dict[tuple[str, str], list[tuple]] = {}
    starts, ends = (batches.of_farm(farm, config.schedules, s, key) for key in (batches.KEY, batches.ENDS))
    for task in config.schedules:
        if not task.get("name"):
            continue
        for batch, site, locations in batches.rows_of(task):
            if settings.farm_of(site, s) != farm:
                continue
            end = ends.get(batch, "")
            if task.get("paused"):       # nothing is expected of the days after it was paused
                try:
                    until = dt.date.fromisoformat(str(task["paused"])[:10]) - dt.timedelta(days=2)
                except ValueError:
                    continue
                end = min(end or "9999", until.isoformat())
            for station in runlog.expand(locations, groups.for_site(site, config, s)):
                out.setdefault((site, station), []).append((batch, starts.get(batch, ""), end, task.get("time", "")))
    if not out:
        for site in settings.sites_of(farm, [p.name for p in config.profiles], s) or [farm]:
            for station in files.stations(site) if files.root else []:
                out[site, station] = [(BY_HAND, "", "", "")]
    return out


def _settled(spans: list[tuple]) -> list[tuple]:
    """The days of batches that followed each other on a station, as the monitor and 导出 take them:
    no day is in two of them."""
    if len(spans) < 2:
        return spans
    import pandas as pd

    from tidypptsdm._monitor import settle_periods

    day = lambda text: pd.Timestamp(text) if text else None  # noqa: E731
    text = lambda at, limit: "" if at == limit else at.date().isoformat()  # noqa: E731
    return [(spans[i][0], text(start, pd.Timestamp.min), text(end, pd.Timestamp.max), spans[i][3])
            for start, end, i in settle_periods([(day(start), day(end)) for _, start, end, _ in spans])]


def _to_come(time: str, now: dt.datetime) -> bool:
    """Whether today's download at this time, which fetches yesterday, can still be going on."""
    try:
        hour, minute = map(int, time.split(":"))
        return now < dt.datetime.combine(now.date(), dt.time(hour, minute)) + runstats.DUE
    except ValueError:
        return False


def compute(root: str, farm: str, config, s: dict, records: list[dict], days: int = 30, batch: str = "",
            now: dt.datetime | None = None) -> DataResult:
    """The last `days` days of data, up to yesterday; batch: only the stations of this batch."""
    now = now or dt.datetime.now()
    out = DataResult(farm, batch, [DataDay((now.date() - dt.timedelta(days=n)).isoformat()) for n in range(days, 0, -1)])
    files = runstats._Files(root, s)
    expected = _expected(farm, config, s, files)
    first = min((min(saved) for unit in expected if (saved := files.of(*unit))), default="9999")
    came: dict[str, float] = {}           # data day -> when its newest file was written
    for (site, station), spans in expected.items():
        spans = [span for span in _settled(spans) if batch in ("", span[0])]
        if not spans:
            continue
        states: list[str | None] = []
        name = spans[-1][0]
        for day in out.days:
            here = [x for x in spans if (x[1] or first) <= day.day <= (x[2] or "9999")]
            if not here:
                states.append(None)
                continue
            name = here[-1][0]
            file = files.filled((site, station, day.day))
            if file is None and day is out.days[-1] and any(_to_come(x[3], now) for x in here):
                day.to_come = True
                states.append("wait")
                continue
            state = "miss" if file is None else "empty" if file[1] else "ok"
            states.append(state)
            setattr(day, state, getattr(day, state) + 1)
            for _, path in files.of(site, station).get(day.day, []) if file else []:
                try:
                    came[day.day] = max(came.get(day.day, 0), path.stat().st_mtime)
                except OSError:           # replaced just now
                    pass
        out.stations.append(Station(station, site, name, states))
    done = [(r["from"], r["to"], dt.datetime.fromisoformat(r["at"]).timestamp()) for r in records
            if r["kind"] == "monitor" and r.get("ok") and r.get("farm") == farm and r.get("from")]
    for day in out.days:
        if day.to_come:
            day.download = "wait"
            continue
        there = day.ok + day.empty
        if there + day.miss:
            day.download = "miss" if not there else "part" if day.miss else "ok"
        if not there:
            continue                      # nothing to monitor
        last = max((at for start, end, at in done if start <= day.day <= end), default=None)
        day.monitor = "miss" if last is None else "part" if came.get(day.day, 0) > last + 1 else "ok"
    return out
