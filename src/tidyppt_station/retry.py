"""当天自动重试: a daily download that failed runs again an hour later, up to three times
on the same day, for the files that are still missing.

The next try is a one-time task in the Task Scheduler folder \\tidyppt-station\\重试. A run
that ends with failures makes it, so the daily tasks that exist already need no change, and
Windows removes it after midnight. The window does not list it.
"""

from __future__ import annotations

import datetime as dt
import os
import re
import tempfile
from pathlib import Path

ARG = "--retry"
TIMES, MINUTES = 3, 60
FOLDER = "重试"


def take(argv: list[str]) -> tuple[list[str], int]:
    """The arguments without --retry N, and N (0: the daily run itself)."""
    if ARG not in argv:
        return list(argv), 0
    i = argv.index(ARG)
    try:
        return argv[:i] + argv[i + 2:], int(argv[i + 1])
    except (IndexError, ValueError):
        return argv[:i], TIMES


def next_time(done: int, now: dt.datetime | None = None) -> dt.datetime | None:
    """When to try again after `done` retries; None after the last one, or when it is another day."""
    now = now or dt.datetime.now()
    at = now + dt.timedelta(minutes=MINUTES)
    return at if done < TIMES and at.date() == now.date() else None


def task_xml(at: dt.datetime, command: list[str]) -> str:
    from tidypptsdd import schedule

    from . import zone

    trigger = f"""<TimeTrigger>
      <StartBoundary>{zone.stamp(at)}</StartBoundary>
      <EndBoundary>{zone.stamp(at.replace(hour=23, minute=59, second=59))}</EndBoundary>
      <Enabled>true</Enabled>
    </TimeTrigger>"""
    xml = re.sub(r"<CalendarTrigger>.*</CalendarTrigger>", lambda m: trigger,
                 schedule.task_xml(f"{at:%H:%M}", command), flags=re.S)
    return xml.replace("<Settings>", "<Settings>\n    <DeleteExpiredTaskAfter>PT0S</DeleteExpiredTaskAfter>", 1)


def plan(name: str, argv: list[str], done: int, log) -> str:
    """Make the next try of the task `name` (argv: the arguments of this run). Returns its time
    ("08:31"), or "" when there is none."""
    from tidypptsdd import schedule

    at = next_time(done)
    if at is None or os.name != "nt":
        return ""
    command = schedule.exe_command([*argv, ARG, str(done + 1)])
    try:
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "task.xml"
            file.write_text(task_xml(at, command), encoding="utf-16")
            result = schedule._schtasks(["/Create", "/F", "/TN", schedule.task_name(f"{FOLDER}\\{name}-{done + 1}"),
                                         "/XML", str(file)])
        problem = (result.stderr or result.stdout).strip() if result.returncode else ""
    except OSError as error:
        problem = str(error)
    if problem:
        log(f"没有设成自动重试：{problem}")
        return ""
    log(f"还有没下载成功的，{at:%H:%M} 自动重试（第 {done + 1} 次，共 {TIMES} 次），只下载还缺的。")
    return f"{at:%H:%M}"
