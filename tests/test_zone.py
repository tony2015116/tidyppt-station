"""时区: the clock of the program, the daily tasks, and the setting."""
import datetime as dt
import os
import re
import subprocess
import time
from zoneinfo import ZoneInfo

import pytest

from conftest import has_display

needs_window = pytest.mark.skipif(not has_display(), reason="no display")
NY, BEIJING = "America/New_York", "Asia/Shanghai"


@pytest.fixture(autouse=True)
def computers_clock():
    from tidyppt_station import zone

    yield
    zone.use("")


def there(name):
    return dt.datetime.now(ZoneInfo(name)).replace(tzinfo=None)


def near(a, b):
    return abs(a - b) < dt.timedelta(seconds=5)


def test_the_whole_process_has_the_chosen_clock_and_then_its_own_again(tmp_path):
    import pandas as pd

    from tidyppt_station import zone

    before, variable = dt.datetime.now(), os.environ.get("TZ")
    for name in (NY, "Asia/Kolkata", "Pacific/Auckland", "UTC", BEIJING):
        assert zone.use(name)
        assert near(dt.datetime.now(), there(name)), name
        assert near(pd.Timestamp.now().to_pydatetime(), there(name))
        assert dt.date.today() == there(name).date()
        file = tmp_path / "a"
        file.write_text("x")
        assert near(dt.datetime.fromtimestamp(file.stat().st_mtime), there(name))
        assert abs(dt.datetime.now().timestamp() - time.time()) < 5
    if os.name == "nt":         # the browser keeps the clock of the computer
        assert os.environ.get("TZ") == variable
    zone.use("")
    assert near(dt.datetime.now(), before) and os.environ.get("TZ") == variable


def test_an_unknown_zone_is_the_computers_clock():
    from tidyppt_station import zone

    before = dt.datetime.now()
    assert not zone.use("Mars/Olympus") and zone.name == ""
    assert near(dt.datetime.now(), before)
    assert zone.works() == ""


def test_every_start_uses_the_saved_zone(appdata):
    from tidyppt_station import settings, zone

    settings.save({**settings.load(), "zone": NY})
    settings.use_own_folder()
    assert zone.name == NY and near(dt.datetime.now(), there(NY))


def test_every_zone_of_the_list_is_known():
    from tidyppt_station import zone

    found = zone.choices()
    assert list(found.values()) == ["", *zone.ZONES.values()]
    assert found["北京（UTC+08:00）"] == BEIJING and found["新德里（UTC+05:30）"] == "Asia/Kolkata"


# ---------------------------------------------------------------- tasks

def triggers(xml):
    return [(dt.datetime.fromisoformat(a), dt.datetime.fromisoformat(b) if b else None) for a, b in re.findall(
        r"<CalendarTrigger>\s*<StartBoundary>(.*?)</StartBoundary>(?:<EndBoundary>(.*?)</EndBoundary>)?", xml)]


def runs(found, days):
    """The moments at which Windows starts the task: every 24 hours from each start to its end."""
    out = []
    for start, end in found:
        at, limit = start, end or start + dt.timedelta(days=days)
        while at <= limit and at < found[0][0] + dt.timedelta(days=days):
            out.append(at)
            at += dt.timedelta(days=1)
    return sorted(out)


def test_without_a_zone_tasks_are_as_before():
    from tidypptsdd import schedule

    from tidyppt_station import zone

    original = getattr(schedule.task_xml, "__wrapped__", schedule.task_xml)
    zone.patch(schedule)
    zone.patch(schedule)
    assert schedule.task_xml.__wrapped__ is original
    assert schedule.task_xml("07:30", ["x.exe", "run"]) == original("07:30", ["x.exe", "run"])
    assert zone.shown("2027-01-01 07:30") == "2027-01-01 07:30"


def test_a_daily_task_runs_at_its_time_on_the_chosen_clock():
    from tidypptsdd import schedule

    from tidyppt_station import zone

    zone.patch(schedule)
    zone.use(BEIJING)
    (start, end), = triggers(schedule.task_xml("07:30", ["x.exe"]))
    assert end is None and start.isoformat() == f"{dt.date.today()}T07:30:00+08:00"
    every = schedule.task_xml("07:30", ["x.exe"], every_minutes=10)
    assert f"{dt.date.today()}T07:30:00+08:00</StartBoundary>" in every and "PT10M" in every


@pytest.mark.parametrize("name", [NY, "Europe/Berlin", "Australia/Sydney", "America/Sao_Paulo"])
@pytest.mark.parametrize("at", ["00:30", "02:30", "07:30", "23:45"])
def test_once_a_day_at_the_same_time_also_when_summer_time_begins_or_ends(name, at):
    from tidypptsdd import schedule

    from tidyppt_station import zone

    zone.patch(schedule)
    zone.use(name)
    found = triggers(schedule.task_xml(at, ["x.exe"]))
    assert len(found) <= 48
    days = 3 * 365
    times = [run.astimezone(dt.timezone.utc).astimezone(ZoneInfo(name)) for run in runs(found, days)]
    assert len({t.date() for t in times}) == len(times) >= days - 1
    wrong = [t for t in times if f"{t:%H:%M}" != at]
    assert all(at == "02:30" and f"{t:%H:%M}" in ("03:30", "01:30") for t in wrong) and len(wrong) <= 3


def test_a_retry_is_one_run_on_the_chosen_clock():
    from tidypptsdd import schedule

    from tidyppt_station import retry, zone

    zone.patch(schedule)
    zone.use(NY)
    xml = retry.task_xml(dt.datetime(2027, 1, 5, 8, 31), ["x.exe"])
    assert "CalendarTrigger" not in xml and xml.count("<TimeTrigger>") == 1
    assert "2027-01-05T08:31:00-05:00" in xml and "2027-01-05T23:59:59-05:00" in xml


def test_times_that_windows_tells_are_converted(monkeypatch):
    from tidypptsdd import schedule

    from tidyppt_station import alerttasks, zone

    now = dt.datetime.now().replace(second=0, microsecond=0)          # the computer's clock
    want = now.astimezone(ZoneInfo(NY))
    monkeypatch.setattr(schedule, "task_status", lambda: {"a": {"next": f"{now:%Y-%m-%d %H:%M}", "last": ""}})
    zone.patch(schedule)
    zone.use(NY)
    assert schedule.task_status() == {"a": {"next": f"{want:%Y-%m-%d %H:%M}", "last": ""}}
    row, = alerttasks.parse('{"name": "%s一场", "folder": "x", "next": "%s"}' % (alerttasks.PREFIX, f"{now:%Y-%m-%d %H:%M}"))
    assert row["next"] == f"{want:%Y-%m-%d %H:%M}"
    # a record from before the choice has the computer's clock, a new one says its moment
    assert abs(zone.moment({"at": now.isoformat()}) - time.time()) < 65
    assert zone.moment({"at": "2020-01-01T00:00:00", "t": 5}) == 5


@pytest.mark.skipif(os.name != "nt", reason="Windows Task Scheduler")
def test_windows_takes_the_task(monkeypatch):
    from tidypptsdd import schedule

    from tidyppt_station import zone

    monkeypatch.setattr(schedule, "TASK_FOLDER", "tidyppt-station-test")
    zone.patch(schedule)
    zone.use(NY)
    try:
        schedule.schedule_daily("zone", "07:30")
        following = schedule.task_status()["zone"]["next"]
        assert following[11:] == "07:30"
        assert dt.timedelta(0) < dt.datetime.fromisoformat(following) - there(NY) <= dt.timedelta(days=1, minutes=1)
    finally:
        schedule.unschedule("zone")
        subprocess.run(["schtasks", "/Delete", "/F", "/TN", "\\tidyppt-station-test"], capture_output=True)


# ---------------------------------------------------------------- data and window

def test_exports_with_a_zone_of_their_own(appdata):
    from tidyppt_station import gui, zone

    given = {**gui.sdm_gui.DEFAULTS}
    assert gui.MonitorPanel._monitor_args(given)["time_zone"] == "+08:00"        # as before
    zone.use(NY)
    assert gui.MonitorPanel._monitor_args(given)["time_zone"] == NY


@needs_window
def test_choosing_a_zone_in_the_window(appdata, monkeypatch):
    from tidyppt_station import gui, settings, zone

    settings.use_own_folder()
    seen = {}

    def ready(app):
        try:
            assert app.zone_box.get() == zone.COMPUTER
            renewed = []
            monkeypatch.setattr(app, "renew_tasks", lambda: renewed.append(zone.name) or [])
            app.quick_dates(1, 1)
            app.zone_box.set(next(text for text in app.zones if text.startswith("奥克兰")))
            app.set_zone()
            seen.update(renewed=renewed, date=app.v["date_end"].get(), today=dt.date.today(), clock=app.clock.get())
        finally:
            app.root.destroy()

    gui.run_gui(on_ready=ready)
    auckland = there("Pacific/Auckland")
    assert seen["renewed"] == ["Pacific/Auckland"] and seen["today"] == auckland.date()
    assert seen["date"] == (auckland.date() - dt.timedelta(days=1)).isoformat()
    assert seen["clock"].startswith(f"现在 {auckland:%m-%d}")
    assert settings.load()["zone"] == "Pacific/Auckland"
