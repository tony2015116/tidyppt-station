"""清除记录…: take the alerts and checks of one site out of tidypptsdd's files on this computer
(系统关注历史.csv and 系统关注运行记录.csv). The website of the station is not touched."""

from __future__ import annotations

import csv
import datetime as dt
import os
from pathlib import Path

from tidypptsdd import alerts


def _files() -> tuple[tuple[Path, str], tuple[Path, str]]:
    """The two files, and the column with the day that 历史统计 counts a row under."""
    return (alerts.history_path(), "日期"), (alerts.runs_path(), "开始时间")


def _split(path: Path, column: str, site: str, days: int | None) -> tuple[list[str], list[dict], int]:
    """(the columns, the rows to keep, how many go). days: only what is older; None: all.
    OSError when rows wait beside a file that is open in Excel."""
    try:
        alerts.merge_waiting(path, alerts.HISTORY_FIELDS if path == alerts.history_path() else alerts.RUN_FIELDS)
        with open(path, encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            rows, fields = list(reader), list(reader.fieldnames or [])
    except FileNotFoundError:
        return [], [], 0
    keep = [row for row in rows if not _goes(row, column, site, days)]
    return fields, keep, len(rows) - len(keep)


def _goes(row: dict, column: str, site: str, days: int | None) -> bool:
    if row.get("站点") != site:
        return False
    if days is None:
        return True
    first = (dt.date.today() - dt.timedelta(days=days)).isoformat()
    for text in (alerts.iso_date(row.get(column) or ""), row.get("记录时间") or ""):
        try:
            return dt.date.fromisoformat(text[:10]).isoformat() < first
        except ValueError:      # not a date: the time when it was recorded
            pass
    return False


SHOWN = 2000        # the rows of 全部记录; all of them are in the file


def stamp() -> tuple:
    """Changes when there is something new to read."""
    out = [dt.date.today()]
    for path, _ in _files():
        for file in (path, alerts.waiting_path(path)):
            try:
                out.append((file.stat().st_mtime_ns, file.stat().st_size))
            except OSError:
                out.append(None)
    return tuple(out)


def statistics(site: str, sites: list[str]) -> dict:
    """All that 历史统计 shows of a site, and which of the other sites have 反复报警. It takes a
    second when there are tens of thousands of alerts, so the window calls it in the background."""
    rows, runs = alerts.read_history(), alerts.read_runs()
    today = [r for r in runs if r.get("站点") == site
             and r.get("开始时间", "").startswith(dt.date.today().isoformat())]
    mine = sorted((r for r in rows if r.get("站点") == site), key=lambda r: r.get("日期", ""), reverse=True)
    return {"site": site, "checks": len(today), "deleted": sum(int(r.get("删除") or 0) for r in today),
            **alerts.statistics(rows, site), "repeated": alerts.repeated_alerts(rows, site),
            "others": [name for name in sites if name != site and alerts.repeated_alerts(rows, name)],
            "days": alerts.daily_summary(runs, rows, site), "recent": mine[:SHOWN]}


def count(site: str, days: int | None = None) -> tuple[int, int]:
    """How many alerts and checks clear() would remove, with the rows that wait while a file is open in Excel."""
    return tuple(sum(_goes(row, column, site, days) for row in alerts._read_rows(path)) for path, column in _files())


def clear(site: str, days: int | None = None) -> tuple[int, int]:
    """Remove them. Each file is written next to the old one and then put in its place, so that
    it is never half written; OSError when that is not possible (open in Excel)."""
    gone = []
    for path, column in _files():
        fields, keep, n = _split(path, column, site, days)
        gone.append(n)
        if not n:
            continue
        new = path.with_name(path.name + ".new")
        try:
            with open(new, "w", encoding="utf-8-sig", newline="") as handle:
                writer = csv.DictWriter(handle, fields, extrasaction="ignore")
                writer.writeheader()
                writer.writerows(keep)
            os.replace(new, path)
        finally:
            new.unlink(missing_ok=True)
    return gone[0], gone[1]
