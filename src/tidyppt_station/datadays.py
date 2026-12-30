"""运行统计 按数据日期: is the file of every station there for each data day, and was it monitored.

The other half (runstats.py) counts the days on which something ran. Here a day is a day of
data: who downloaded it, and when, does not matter. What is expected are the stations of the
daily tasks, from 始测日期 to 结测日期 of their batch; without 始测日期 from the first day of
which the farm has any data. States of a file: ok, empty (无数据, fine too), miss.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

from . import batches, runlog, runstats

STATES = ("ok", "part", "miss")
NAMES = {"ok": "完成", "part": "部分", "miss": "没有", None: ""}


@dataclass
class Station:
    name: str
    site: str
    batch: str
    days: list[str | None]           # ok, empty, miss or None (not expected), one for each day


@dataclass
class DataDay:
    day: str
    download: str | None = None
    monitor: str | None = None
    ok: int = 0
    empty: int = 0
    miss: int = 0


@dataclass
class DataResult:
    farm: str
    days: list[DataDay] = field(default_factory=list)
    stations: list[Station] = field(default_factory=list)

    def count(self, kind: str) -> dict:
        states = [d.download if kind == runstats.DOWNLOAD else d.monitor for d in self.days]
        return {state: states.count(state) for state in STATES}

    def rows(self, merged: bool = True) -> list[tuple[str, list[Station]]]:
        """(batch, stations): the stations of a batch with the same days together; most missing first."""
        groups: dict[tuple, list[Station]] = {}
        for i, s in enumerate(self.stations):
            groups.setdefault((s.batch, tuple(s.days)) if merged else (i,), []).append(s)
        return sorted(((g[0].batch, g) for g in groups.values()), key=lambda r: -r[1][0].days.count("miss"))


def compute(root: str, farm: str, config, s: dict, records: list[dict], days: int = 30, batch: str = "",
            now: dt.datetime | None = None) -> DataResult:
    now = now or dt.datetime.now()
    dates = [(now.date() - dt.timedelta(days=n)).isoformat() for n in range(days, 0, -1)]
    files = runstats._Files(root, s)
    starts, ends = (batches.of_farm(farm, config.schedules, s, key) for key in (batches.KEY, batches.ENDS))
    units: dict[tuple[str, str], list[str]] = {}
    for task in runlog.by_batch(runlog.tasks_now(config, s)):
        if task["farm"] == farm:
            for site, stations in task["sites"].items():
                for station in stations:
                    units.setdefault((site, station), []).append(task["name"])
    first = min((min(saved) for unit in units if (saved := files.of(*unit))), default="9999")
    out = DataResult(farm, [DataDay(day) for day in dates])
    came: dict[str, float] = {}           # data day -> when its last file was written
    for (site, station), names in units.items():
        if batch and batch not in names:
            continue
        states: list[str | None] = []
        for day in out.days:
            due = any(starts.get(n, first) <= day.day <= ends.get(n, "9999") for n in names if not batch or n == batch)
            file = files.filled((site, station, day.day)) if due else None
            state = None if not due else "miss" if file is None else "empty" if file[1] else "ok"
            states.append(state)
            if state:
                setattr(day, state, getattr(day, state) + 1)
            if file:
                came[day.day] = max(came.get(day.day, 0), *(
                    f.stat().st_mtime for _, f in files.of(site, station)[day.day]))
        out.stations.append(Station(station, site, names[0], states))
    done = [r for r in records if r["kind"] == "monitor" and r.get("ok") and r.get("farm") == farm and r.get("from")]
    for day in out.days:
        there = day.ok + day.empty
        if not there + day.miss:
            continue
        day.download = "miss" if not there else "part" if day.miss else "ok"
        last = max((r["at"] for r in done if r["from"] <= day.day <= r["to"]), default="")
        if not last:
            day.monitor = "miss"
        else:         # files that came after the last monitor are not in it
            late = came.get(day.day, 0) > dt.datetime.fromisoformat(last).timestamp()
            day.monitor = "part" if late else "ok"
    return out
