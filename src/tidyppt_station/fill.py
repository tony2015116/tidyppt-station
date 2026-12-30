"""自动补下: which older files a daily download fetches besides those of yesterday, and when.

A batch with a 始测日期 is filled from that day on, also at a station that has no older file here,
and up to its 结测日期. A station without a 始测日期 gets what is missing in the last 30 days,
after its first file (as tidypptsdd's plan_download). 运行统计 asks the same rule.

Windows ends a daily task after two hours, and 75 days of 72 stations take longer. So yesterday
and the newest FIRST missing files come first, then the farm is monitored, and only then the
rest, the newest first, until BUDGET is over; the next daily run goes on from there.
"""

from __future__ import annotations

import datetime as dt
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from . import batches, groups, runlog, settings

FIRST = 300              # older files before the monitor: some 7 minutes
BUDGET = 90 * 60         # seconds since the start of the run; the task is ended after 120 minutes
BEFORE_RETRY = 50 * 60   # a run that is tried again an hour later is done by then
CHUNK = 200              # files, then another download of the site may go first
PAUSE = 3                # seconds between them: a waiting download looks every second
LONGEST = 366            # days back, whatever the 始测日期 says

_started = time.monotonic()


def _day(date: str, back: int = 0) -> str:
    return (dt.date.fromisoformat(date) - dt.timedelta(days=back)).isoformat()


class Rule:
    """Which days of the stations of a site belong here."""

    def __init__(self, site: str, config, s: dict):
        self.periods: dict[str, list[tuple[str, str, bool]]] = {}   # (first, last day, 始测日期 is given)
        farm = settings.farm_of(site, s)
        starts, ends = (batches.of_farm(farm, config.schedules, s, key) for key in (batches.KEY, batches.ENDS))
        found: dict[str, dict[str, tuple]] = {}
        known = groups.for_site(site, config, s)
        for task in config.schedules:
            for batch, at, locations in batches.rows_of(task):
                if at == site:
                    for station in runlog.expand(locations, known):
                        found.setdefault(station, {})[batch] = starts.get(batch), ends.get(batch)
        dated = {station: list(x.values()) for station, x in found.items() if any(map(any, x.values()))}
        if dated:
            import pandas as pd
            from tidypptsdm._monitor import settle_periods

            for station, days in dated.items():
                settled = settle_periods([tuple(pd.Timestamp(d) if d else None for d in x) for x in days])
                self.periods[station] = [(str(a.date()), str(b.date()), bool(days[i][0])) for a, b, i in settled]

    def wants(self, station: str, day: str, saved: dict, data_day: str) -> bool:
        """Whether the daily download of data_day also fetches this older day when it is missing.
        saved: the files of the station (tidypptsdd's saved_reports)."""
        recent = bool(saved) and _day(data_day, settings.CATCH_UP_DAYS) <= day and day > min(saved)
        if station not in self.periods:
            return recent
        given = next((given for first, last, given in self.periods[station] if first <= day <= last), None)
        return False if given is None else day >= _day(data_day, LONGEST) if given else recent


def _missing(folder: Path, pairs) -> list[tuple[str, str]]:
    """Of (day, station), those without a complete file."""
    from tidypptsdd.downloader import is_complete

    saved: dict[str, dict] = {}
    out = []
    for day, station in pairs:
        if station not in saved:
            saved[station] = runlog._saved(folder, station)
        if not any(is_complete(day, date, path) for date, path in saved[station].get(day, [])):
            out.append((day, station))
    return out


@contextmanager
def _planning(plan):
    from tidypptsdd import downloader

    before, downloader.plan_download = downloader.plan_download, plan
    try:
        yield
    finally:
        downloader.plan_download = before


class Fill:
    """The daily download of one site: first() around it, then rest() after the monitor."""

    def __init__(self, site: str, config, s: dict, data_day: str):
        self.site, self.data_day, self.rule = site, data_day, Rule(site, config, s)
        self.later: list[tuple[str, str]] = []

    def older(self, folder: Path, stations: list[str]) -> list[tuple[str, str]]:
        """(day, station) of the missing older files, the newest day first."""
        saved = {station: runlog._saved(folder, station) for station in stations}
        days = [_day(self.data_day, n) for n in range(1, LONGEST + 1)]
        return _missing(folder, ((day, station) for day in days for station in stations
                                 if self.rule.wants(station, day, saved[station], self.data_day)))

    def first(self):
        """With this around it, run_download() takes the newest of the older files along."""
        from tidypptsdd.downloader import plan_download

        def plan(folder, stations, days, again=False, catch_up=0):
            todo, skipped, _ = plan_download(folder, stations, days, again)
            older, since = self.older(folder, stations), _day(self.data_day, settings.CATCH_UP_DAYS)
            now = [pair for pair in older if pair[0] >= since][:FIRST]
            taken = set(now)
            self.later = [pair for pair in older if pair not in taken]
            return todo + now, skipped, len(now)

        return _planning(plan)

    def rest(self, job, log, record, until: float) -> bool:
        """Download the others until the time is over. record(lines): after each part. Returns
        whether there is time for another site."""
        from tidypptsdd.downloader import DownloadError, run_download

        if not self.later:
            return True
        total = len(self.later)
        log(f"接着补站点“{self.site}”更早的数据：还缺 {total} 个，从 {self.later[0][0]} 往前补。")
        job.again, came, tried = False, 0, []
        while self.later and time.monotonic() < until:
            part = self.later[:CHUNK]
            stop, lines = threading.Event(), []
            timer = threading.Timer(until - time.monotonic(), stop.set)
            timer.daemon = True
            timer.start()
            try:
                with _planning(lambda folder, *_: (_missing(folder, part), 0, 0)):
                    ok, empty, failures = run_download(job, runlog.tee(log, lines), stop)
            except (ValueError, DownloadError) as error:
                log(f"更早的数据没有补下：{error}")
                break
            except Exception as error:  # noqa: BLE001 - yesterday is downloaded and monitored
                log(f"更早的数据没有补下：{type(error).__name__}: {error}")
                break
            finally:
                timer.cancel()
            record(lines)
            came += ok + empty
            if stop.is_set() or (failures and not ok + empty):
                break
            tried += part
            self.later = self.later[CHUNK:]
            time.sleep(PAUSE if self.later else 0)
        left = len(_missing(Path(job.download_path), tried + self.later))
        log(f"更早的数据：站点“{self.site}”这次补下 {came} 个"
            + (f"，还差 {left} 个，下次定时下载接着补。" if left else "，已经补齐。"))
        return time.monotonic() < until


def record(how: str, task: str, farm: str, site: str, job, retry: str):
    """For rest(): what came of a part, for 运行统计. Written afterwards, so that a computer that is
    switched off meanwhile does not count as a download that was cut off."""
    def write(lines: list[str]) -> None:
        runlog.Download(how, task, farm, {site: (job.download_path, [])}, []).end(lines, stopped=True, retry=retry)
    return write


def until(again: str) -> float:
    """When rest() must be over. again: the time of the next try of this run, or ''."""
    end = _started + BUDGET
    return min(end, time.monotonic() + BEFORE_RETRY) if again else end


make = runlog.quiet(Fill)     # a mistake in the dates must not stop the download
