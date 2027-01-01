"""运行记录: what each download and each monitor did, for 运行统计 (runstats.py, statspage.py).

One JSON line per event in %APPDATA%\\tidyppt-station\\运行记录.jsonl:

    plan          the daily tasks as they are from now on (a new line only when they change)
    download      a download starts: which stations and days it is asked for
    download-end  the same id: what came of every file that was tried, or is still missing
    monitor       a monitor is done, or failed with a reason

A download without its end was cut off (computer switched off, program closed). The lines of
each run are also kept per day in logs\\每天\\<date>.log, because the log of a task only has
its last run. Nothing here may stop a download: every writer swallows its own errors.
"""

from __future__ import annotations

import datetime as dt
import functools
import json
import os
import re
import time
from pathlib import Path

from . import settings
from .progress import KINDS, LINE

FILE = "运行记录.jsonl"
DAILY = "每天"
KEEP_DAYS = 400          # of the records; the logs of a day are kept for LOG_DAYS
LOG_DAYS = 100
SITE_LINE = re.compile(r"—— 站点 \d+/\d+：(.+?)（")
SITE_ERROR = re.compile(r"✗ 站点“(.+?)”(?:没有下载：|出错：)?(.*)", re.S)
STAMP = re.compile(r"^\[[\d\- :]+\]\s?")


def quiet(function):
    """The records are for the statistics only: a full disk or a locked file must not stop a run."""
    @functools.wraps(function)
    def call(*args, **kwargs):
        try:
            return function(*args, **kwargs)
        except Exception:  # noqa: BLE001
            return None
    return call


def path() -> Path:
    return settings.folder() / FILE


def _append(record: dict) -> None:
    path().parent.mkdir(parents=True, exist_ok=True)
    with open(path(), "a", encoding="utf-8") as handle:
        # "at" is on the chosen clock (时区), "t" the same moment on every clock
        handle.write(json.dumps({**record, "t": round(time.time())}, ensure_ascii=False) + "\n")


def read() -> list[dict]:
    """All records, oldest first; a damaged line is left out."""
    try:
        lines = path().read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    out = []
    for line in lines:
        try:
            record = json.loads(line)
            dt.datetime.fromisoformat(record["at"])
        except (ValueError, KeyError, TypeError):
            continue
        out.append(record)
    return sorted(out, key=lambda r: r["at"])


def _now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


@quiet
def tidy() -> None:
    """Called when the window opens: leave out what is too old to be shown."""
    records, first = read(), (dt.date.today() - dt.timedelta(days=KEEP_DAYS)).isoformat()
    old = [r for r in records if r["at"] < first]
    plans = [r for r in old if r["kind"] == "plan"]
    if len(old) > len(plans[-1:]):
        keep = plans[-1:] + [r for r in records if r["at"] >= first]
        tmp = path().with_suffix(".tmp")
        tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in keep), encoding="utf-8")
        tmp.replace(path())
    oldest = (dt.date.today() - dt.timedelta(days=LOG_DAYS)).isoformat()
    for log in (settings.folder() / "logs" / DAILY).glob("????-??-??.log"):
        if log.stem < oldest:
            log.unlink()


# ---------------------------------------------------------------- the tasks

def expand(locations: str, groups: dict) -> list[str]:
    from tidypptsdd.downloader import parse_locations

    try:
        return parse_locations(locations, groups)
    except ValueError:
        return []


def tasks_now(config, s: dict) -> list[dict]:
    """The daily tasks that run (paused ones do not), with the stations of each site; "batches"
    ({batch: the same}) only when they are not simply the task."""
    from . import batches, groups

    out = []
    for task in config.schedules:
        if not task.get("name") or task.get("paused"):
            continue
        sites: dict[str, list[str]] = {}
        parts: dict[str, dict[str, list[str]]] = {}
        for batch, site, locations in batches.rows_of(task):
            stations = expand(locations, groups.for_site(site, config, s))
            for found in (sites, parts.setdefault(batch, {})):
                found[site] = list(dict.fromkeys(found.get(site, []) + stations))
        out.append({"name": task["name"], "time": task.get("time", ""),
                    "farm": settings.farm_of(task.get("profile", ""), s), "sites": sites,
                    **({} if list(parts) == [task["name"]] else {"batches": parts})})
    return out


def by_batch(tasks: list[dict]) -> list[dict]:
    """The tasks of tasks_now() or of a plan, one for each batch: "name" is the batch, "task" the task."""
    return [{**task, "name": batch, "task": task["name"], "sites": sites} for task in tasks
            for batch, sites in (task.get("batches") or {task["name"]: task["sites"]}).items()]


@quiet
def note_plan(config, s: dict) -> None:
    plan = {"tasks": tasks_now(config, s), "monitor": bool(s.get("monitor_after_download"))}
    last = next((r for r in reversed(read()) if r["kind"] == "plan"), None)
    if last is None or any(last.get(key) != value for key, value in plan.items()):
        _append({"kind": "plan", "at": _now(), **plan})


# ---------------------------------------------------------------- a download

def is_filled(folder: Path, station: str, day: str) -> bool:
    return filled(_saved(folder, station), day) is not None


def _saved(folder: Path, station: str) -> dict:
    from tidypptsdd.downloader import saved_reports

    return saved_reports(Path(folder), station)


@functools.lru_cache(maxsize=30000)
def _report(file: Path, changed: int, size: int) -> tuple[int, bool]:
    """read_report() of a file, which is read again only when it has changed."""
    from tidypptsdd.downloader import read_report

    return read_report(file)


def filled(saved: dict, day: str) -> tuple[str, bool] | None:
    """(download date, no data) of the complete file of a day, or None. As tidypptsdd's
    is_complete, but a file without data counts too: the site has none for that day."""
    for date, file in sorted(saved.get(day, []), reverse=True):
        if date <= day:      # downloaded on the day itself: the rest of the day is missing
            continue
        try:
            state = file.stat()
            rows, cut_off = _report(file, state.st_mtime_ns, state.st_size)
        except (OSError, ValueError):
            continue
        if not cut_off:
            return date, rows == 0
    return None


def reason_text(text: str) -> str:
    text = " ".join(str(text).split())
    if re.match(r"Timeout \d+ ?ms exceeded", text):
        return f"网站响应超时（{text}）"
    return text


class Download:
    """The record of one download: made when it starts, end() with the lines of its log.

    sites: {site: (folder, [station, ...])}; how: 定时, 重试 or 手动."""

    def __init__(self, how: str, task: str, farm: str, sites: dict, days: list[str]):
        self.sites, self.days = sites, days
        self.id = f"{dt.datetime.now():%Y%m%d%H%M%S%f}-{os.getpid()}"
        self.end = quiet(self._end)
        quiet(_append)({"kind": "download", "id": self.id, "at": _now(), "how": how, "task": task, "farm": farm,
                        "days": days, "sites": {site: stations for site, (_, stations) in sites.items()}})

    def _end(self, lines: list[str], stopped: bool = False, retry: str = "") -> dict:
        files, errors = parse(lines, next(iter(self.sites), ""))
        if not stopped:
            for site, (folder, stations) in self.sites.items():
                reason = errors.get(site) or errors.get("")
                if not reason:
                    continue
                for station in stations:
                    saved = _saved(folder, station)
                    for day in self.days:
                        key = "|".join((site, station, day))
                        if key not in files and filled(saved, day) is None:
                            files[key] = ["fail", reason]
        record = {"kind": "download-end", "id": self.id, "at": _now(), "files": files, "stopped": stopped,
                  "retry": retry}
        _append(record)
        return record


def parse(lines: list[str], site: str) -> tuple[dict, dict]:
    """({"site|station|day": [state, reason]}, {site: why nothing could be downloaded}) of
    the lines of a download log. `site` is the first one; a farm's log names the next ones."""
    files: dict[str, list[str]] = {}
    errors: dict[str, str] = {}
    for line in lines:
        text = STAMP.sub("", line).strip()
        if found := SITE_LINE.match(text):
            site = found.group(1)
        elif found := LINE.match(text):
            station, day, kind, note = found.groups()
            state = KINDS[kind]
            files["|".join((site, station, day))] = (["fail", reason_text(note)] if state in ("fail", "retry")
                                                     else [state, ""])
        elif text.startswith(("错误：", "意外错误：")):
            last = [part for part in text.split("：", 1)[1].splitlines() if part.strip()]
            errors[""] = reason_text(last[-1]) if last else "程序出错"
        elif found := SITE_ERROR.match(text):
            errors[found.group(1)] = reason_text(found.group(2)).rstrip("。").removesuffix("，跳过") or "没有下载"
    return files, errors


# ---------------------------------------------------------------- a monitor

@quiet
def monitor_done(how: str, farm: str, lines: list[str], first: str = "", last: str = "",
                 alerts: int | None = None, ok: bool = True) -> None:
    """first, last: the days that were monitored."""
    reason = ""
    if not ok:
        texts = [STAMP.sub("", line).strip() for line in lines]
        reason = next((t for t in texts if t.startswith("✗")), next((t for t in reversed(texts) if t), "没有完成"))
        reason = re.sub(r"^✗\s*(没有完成（.\s*(.+?)）：)?", lambda m: f"{m.group(2)}时：" if m.group(2) else "", reason)
    _append({"kind": "monitor", "at": _now(), "how": how, "farm": farm, "ok": ok, "reason": reason,
             "from": first, "to": last, "alerts": alerts})


def monitored_today(farm: str) -> bool:
    today = dt.date.today().isoformat()
    return any(r["kind"] == "monitor" and r.get("ok") and r.get("farm") == farm and r["at"] >= today
               for r in read())


# ---------------------------------------------------------------- the log of a day

def day_log(day: str) -> Path:
    return settings.folder() / "logs" / DAILY / f"{day}.log"


def stamped(text: str) -> str:
    return f"[{dt.datetime.now():%Y-%m-%d %H:%M:%S}] {text}"


@quiet
def keep_log(title: str, lines: list[str]) -> None:
    if lines:
        file = day_log(dt.date.today().isoformat())
        file.parent.mkdir(parents=True, exist_ok=True)
        with open(file, "a", encoding="utf-8") as handle:
            handle.write(f"━━━━ {title} ━━━━\n" + "\n".join(lines) + "\n\n")


def tee(log, lines: list[str]):
    """A log function that also keeps its lines."""
    def write(text: str) -> None:
        lines.append(stamped(text))
        log(text)
    return write
