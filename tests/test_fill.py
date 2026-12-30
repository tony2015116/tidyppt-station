"""自动补下 (fill): which older files a daily download fetches, and in which order."""
import datetime as dt
import time

import pytest

TODAY = dt.date.today()


def ago(n: int) -> str:
    return (TODAY - dt.timedelta(days=n)).isoformat()


@pytest.fixture
def site(appdata, monkeypatch):
    """一场 with 101 (batch1), 102 (batch2) and 103 (no dates); fetch() stands for the website."""
    from tidypptsdd import downloader
    from tidypptsdd.config import Config, Profile

    from tidyppt_station import fill, settings

    settings.use_own_folder()
    monkeypatch.setattr(Profile, "password", lambda self: "pw")
    monkeypatch.setattr(fill, "PAUSE", 0)
    monkeypatch.setattr(fill, "_started", time.monotonic())

    class Site:
        got: list = []
        events: list = []
        broken = False
        raw = settings.raw_folder(str(appdata / "data"), "一场", {})
        config = Config(profiles=[Profile(name="一场", url="http://a", username="a", password_blob="x")],
                        active_profile="一场", download_path=str(appdata / "data"), schedules=[
                            {"name": f"batch{i}", "time": "07:30", "profile": "一场", "locations": f"10{i}"}
                            for i in (1, 2, 3)])

        def dates(self, starts=None, ends=None):
            self.config.save()
            settings.save({**settings.load(), "batch_starts": starts or {}, "batch_ends": ends or {}})

        def file(self, station, n, rows=2):
            folder = self.raw / "NonEmptyCSVs" / station
            folder.mkdir(parents=True, exist_ok=True)
            (folder / f"location{station}_{ago(n)}data_{ago(n - 1)}download.csv").write_text("a,b\n" + "1,2\n" * rows)

        def download(self, job, log, stop=None):
            stations = downloader.parse_locations(job.locations, job.groups)
            todo, *_ = downloader.plan_download(self.raw, stations, [job.date_start], job.again, job.catch_up)
            self.events.append(len(todo))
            for day, station in todo:
                if self.broken and len(self.events) > 1:
                    return 0, 0, ["x"]
                n = (TODAY - dt.date.fromisoformat(day)).days
                self.file(station, n)
                self.got.append((station, n))
                log(f"✓ 测定站 {station}，{day}：有数据 → a")
            return len(todo), 0, []

        def of(self, station):
            return [n for s, n in self.got if s == station]

    site = Site()
    site.got, site.events = [], []
    monkeypatch.setattr(downloader, "run_download", site.download)
    from tidypptsdd import cli as sdd_cli

    monkeypatch.setattr(sdd_cli, "run_download", site.download)
    monkeypatch.setattr(settings, "monitor_farm", lambda *a, **k: site.events.append("monitor") or {"report": "r"})
    return site


def run(*args):
    from tidyppt_station import cli

    return cli.main(["run", "--days-ago", "1", *args])


def test_from_the_first_to_the_last_test_day(site):
    site.dates({"batch1": ago(40), "batch2": ago(20)}, {"batch2": ago(10)})
    site.file("103", 5)                            # no dates: after its first file
    assert run("--locations", "101-103") == 0
    assert site.of("101") == list(range(1, 41))     # nothing was there; the newest first
    assert site.of("102") == [1, *range(10, 21)]
    assert site.of("103") == [1, 2, 3, 4]
    site.got.clear()
    assert run("--locations", "101-103") == 0 and site.got == []


def test_without_dates_as_before(site):
    from tidypptsdd.downloader import plan_download

    from tidyppt_station import fill, settings

    site.dates()
    for n in (45, 7, 3):
        site.file("101", n)
    more = fill.Fill("一场", site.config, settings.load(), ago(1))
    todo, *_ = plan_download(site.raw, ["101", "102"], [ago(1)], False, 30)
    with more.first():
        from tidypptsdd import downloader

        assert downloader.plan_download(site.raw, ["101", "102"], [ago(1)], False, 30)[0] == todo
    assert more.later == [] and downloader.plan_download is plan_download


def test_yesterday_and_the_monitor_come_first(site, monkeypatch):
    from tidyppt_station import fill, farmtask, runlog

    monkeypatch.setattr(fill, "FIRST", 5)
    monkeypatch.setattr(fill, "CHUNK", 20)
    site.config.schedules = [farmtask.make_entry("全场", "07:30", "一场", [
        {"profile": "一场", "batch": b, "locations": where} for b, where in (("a", "101"), ("b", "102"))], "edge")]
    site.dates({"全场/a": ago(40)})
    args = ("--log", "全场", "--farm-task", "全场")
    assert run(*args) == 0
    assert site.events == [2 + 5, "monitor", 20, 14] and site.of("101") == list(range(1, 41))
    ends = [r for r in runlog.read() if r["kind"] == "download-end"]
    assert [len(r["files"]) for r in ends] == [7, 20, 14]
    assert {key.split("|")[0] for r in ends for key in r["files"]} == {"一场"}


def test_the_rest_is_for_the_next_day(site, monkeypatch, appdata):
    from tidyppt_station import fill

    monkeypatch.setattr(fill, "FIRST", 5)
    site.dates({"batch1": ago(40)})
    monkeypatch.setattr(fill, "until", lambda again: time.monotonic() - 1)
    args = ("--log", "batch1", "--locations", "101", "--out", str(site.raw))
    assert run(*args) == 0 and len(site.got) == 6
    log = appdata / "appdata" / "tidyppt-station" / "logs" / "batch1.log"
    assert "还差 34 个，下次定时下载接着补" in log.read_text(encoding="utf-8")
    monkeypatch.setattr(fill, "until", lambda again: time.monotonic() + 60)
    site.events.clear()
    site.broken = True                             # the website fails after the monitor
    assert run(*args) == 0 and len(site.got) == 11 and site.events[-1] == 29
    site.events.clear()
    site.broken = False
    assert run(*args) == 0 and len(site.got) == 40
    assert "已经补齐" in log.read_text(encoding="utf-8")


def test_a_given_first_day_is_left_as_it_is(site):
    site.dates({"batch1": ago(40)})
    from tidyppt_station import cli

    assert cli.main(["run", "--start", ago(3), "--end", ago(3), "--locations", "101", "--no-monitor"]) == 0
    assert cli.main(["run", "--catch-up", "0", "--locations", "101", "--no-monitor"]) == 0
    assert site.of("101") == [3, 1]


def test_time_is_up_before_windows_ends_the_task():
    from tidyppt_station import fill

    assert fill.until("") <= fill._started + 110 * 60
    assert fill.until("08:31") <= time.monotonic() + 55 * 60
