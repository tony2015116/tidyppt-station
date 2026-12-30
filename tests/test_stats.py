"""运行统计 (runlog, runstats, statspage) and 当天自动重试 (retry)."""
import datetime as dt
import json
import os

import pytest

from conftest import has_display

NOW = dt.datetime(2026, 12, 29, 12, 0)


def day(n: int) -> str:
    return (NOW.date() - dt.timedelta(days=n)).isoformat()


def at(n: int, time: str = "07:30:00") -> str:
    return f"{day(n)}T{time}"


@pytest.fixture
def farm(appdata):
    """一场 with two sites and a daily task for each: batch1 (101, 102) and batch2 (301, 302)."""
    from tidypptsdd.config import Config, Profile

    from tidyppt_station import settings

    settings.use_own_folder()
    s = {**settings.load(), "farms": {"西区": "一场"}}
    settings.save(s)
    config = Config(profiles=[Profile(name="一场", url="http://a", username="a"), Profile(name="西区", url="http://b", username="b")],
                    active_profile="一场", download_path=str(appdata / "data"),
                    schedules=[{"name": "batch1", "time": "07:30", "profile": "一场", "locations": "101-102"},
                               {"name": "batch2", "time": "07:40", "profile": "西区", "locations": "301-302"}])
    config.save()

    class Farm:
        records: list = []
        root = str(appdata / "data")

        def __init__(self):
            self.records = [{"kind": "plan", "at": at(10, "07:00:00"), "monitor": True, "tasks": [
                {"name": "batch1", "time": "07:30", "farm": "一场", "sites": {"一场": ["101", "102"]}},
                {"name": "batch2", "time": "07:40", "farm": "一场", "sites": {"西区": ["301", "302"]}}]}]

        def file(self, site, station, data, downloaded, rows=2, cut=False):
            raw = settings.raw_folder(self.root, site, s) / ("NonEmptyCSVs" if rows else "EmptyCSVs") / station
            raw.mkdir(parents=True, exist_ok=True)
            text = "a,b,c\n" + "1,2,3\n" * rows + ("1\n" if cut else "")
            (raw / f"location{station}_{data}data_{downloaded}download.csv").write_text(text, encoding="utf-8")

        def run(self, n, task, fail=(), how="定时", reason="网站响应超时", days=None, end=True, retry="", **sites):
            """A download on the day n days ago; its files are written, but for the stations in `fail`."""
            sites = sites or ({"一场": ["101", "102"]} if task != "batch2" else {"西区": ["301", "302"]})
            days = days or [day(n + 1)]
            key = f"{n}-{task}-{len(self.records)}"
            time = f"08:{len(self.records) % 60:02d}:00"
            self.records.append({"kind": "download", "id": key, "at": at(n, time), "how": how, "task": task,
                                 "farm": "一场", "days": days, "sites": sites})
            files = {}
            for site, stations in sites.items():
                for station in stations:
                    for d in days:
                        files[f"{site}|{station}|{d}"] = ["fail", reason] if station in fail else ["ok", ""]
                        if station not in fail:
                            self.file(site, station, d, day(n))
            if end:
                self.records.append({"kind": "download-end", "id": key, "at": at(n, time), "files": files,
                                     "stopped": False, "retry": retry})

        def monitor(self, n, ok=True, how="自动", reason=""):
            self.records.append({"kind": "monitor", "at": at(n, "09:00:00"), "how": how, "farm": "一场", "ok": ok,
                                 "reason": reason, "from": day(n + 7) if ok else "", "to": day(n + 1) if ok else "",
                                 "alerts": 2 if ok else None})

        def good(self, *days):
            for n in days:
                self.run(n, "batch1")
                self.run(n, "batch2")
                self.monitor(n)

        def result(self, days=5, batch="", now=NOW):
            from tidyppt_station import runstats

            return runstats.compute(self.root, "一场", config, s, sorted(self.records, key=lambda r: r["at"]), days, batch, now)

    farm = Farm()
    farm.config = config
    return farm


def states(result):
    return [d.download for d in result.days], [d.monitor for d in result.days]


def test_good_days(farm):
    farm.good(4, 3, 2, 1, 0)
    r = farm.result()
    assert states(r) == (["ok"] * 5, ["ok"] * 5)
    assert not r.rows and not r.missing()
    assert (r.days[0].ok, r.days[0].empty, r.days[0].fail, r.days[0].alerts) == (4, 0, 0, 2)


def test_failed_then_fetched_later(farm):
    farm.good(4, 2, 1, 0)
    farm.run(3, "batch1", fail=["102"])
    farm.run(3, "batch2")
    farm.monitor(3)
    r = farm.result()
    assert states(r)[0] == ["ok", "fail", "ok", "ok", "ok"]
    assert r.missing() == {"102": [day(4)]}
    row = r.rows[0]
    assert (row.day, row.batch, row.stations, row.state) == (day(3), "batch1", "102", "fail")
    assert row.now == "还缺，下次定时自动补下"

    farm.run(1, "", how="手动", days=[day(4)], **{"一场": ["102"]})      # by hand in the window
    r = farm.result()
    assert states(r)[0] == ["ok", "late", "ok", "ok", "ok"]
    assert r.rows[0].now == f"{day(1)[5:]} 手动补上" and not r.missing()
    assert r.count("数据下载") == {"ok": 4, "late": 1, "fail": 0, "off": 0}
    assert {b.name: b.count["late"] for b in r.batches} == {"batch1": 1, "batch2": 0}
    assert r.batches[0].worst == "102（1 天）" and r.batches[0].last_failure == day(3)


def test_every_file_must_be_there(farm):
    """已补上 only when nothing is missing; a cut-off file is missing, one without data is not."""
    farm.good(4, 2, 1, 0)
    farm.run(3, "batch1", fail=["101", "102"])
    farm.run(3, "batch2")
    farm.file("一场", "101", day(4), day(2), rows=0)
    farm.file("一场", "102", day(4), day(2), cut=True)
    r = farm.result()
    assert states(r)[0][1] == "fail"
    assert r.rows[0].now == "还缺 102，其余已补上" and r.missing() == {"102": [day(4)]}
    farm.file("一场", "102", day(4), day(1))
    r = farm.result()
    assert states(r)[0][1] == "late" and "1 个无数据" in r.rows[0].now
    # a file that was downloaded on the day itself lacks the rest of that day
    farm.run(0, "batch1", fail=["101"])
    farm.records = [x for x in farm.records if x["at"][:10] != day(0)] + farm.records[-2:]
    for f in (farm_folder(farm) / "101").glob(f"*_{day(1)}data_*"):
        f.unlink()
    farm.file("一场", "101", day(1), day(1))
    assert farm.result(batch="batch1").missing() == {"101": [day(1)]}


def farm_folder(farm):
    from pathlib import Path

    return Path(farm.root) / "一场" / "原始数据" / "NonEmptyCSVs"


def test_fixed_on_the_same_day_is_ok(farm):
    farm.good(4, 3, 2, 1)
    farm.run(0, "batch1", fail=["102"])
    farm.run(0, "batch1", how="重试")
    farm.run(0, "batch2")
    farm.monitor(0, ok=False, reason="写出表格时文件被占用")
    farm.monitor(0)
    assert states(farm.result()) == (["ok"] * 5, ["ok"] * 5)


def test_day_without_a_run(farm):
    farm.good(4, 3, 1)
    farm.run(0, "batch1", days=[day(1), day(3)])
    farm.run(0, "batch2")
    farm.monitor(0)
    r = farm.result()
    assert states(r) == (["ok", "ok", "off", "ok", "ok"], ["ok", "ok", "late", "ok", "ok"])
    download, monitor = r.rows
    assert (download.batch, download.now) == ("全部", "还缺 301、302，其余已补上")   # batch1 was fetched today
    assert "没有运行记录" in monitor.reason and monitor.now.endswith("自动补上")
    farm.run(0, "batch2", days=[day(3)])
    r = farm.result()
    assert states(r)[0][2] == "late" and r.days[2].ok is None
    assert r.rows[0].batch == "全部" and r.rows[0].stations == "全部 4 台"


def test_login_failed_so_no_monitor(farm):
    farm.good(4, 3, 1, 0)
    farm.run(2, "batch1")
    farm.run(2, "batch2", fail=["301", "302"], reason="登录失败，请检查网址、用户名和密码。")
    r = farm.result()
    assert (r.days[2].download, r.days[2].monitor) == ("fail", "late")
    assert [row.stations for row in r.rows] == ["全部 2 台", ""]
    assert r.rows[1].reason == "batch2 没有下载完，没有开始监控"
    assert [d.download for d in farm.result(batch="batch1").days] == ["ok"] * 5
    assert farm.result(batch="batch2").days[2].download == "fail"


def test_today_is_not_judged_before_it_is_over(farm):
    farm.good(4, 3, 2, 1)
    early = NOW.replace(hour=8, minute=0)
    assert states(farm.result(now=early)) == (["ok"] * 4 + [None], ["ok"] * 4 + [None])
    assert states(farm.result()) == (["ok"] * 4 + ["off"], ["ok"] * 4 + ["off"])
    farm.run(0, "batch1", fail=["102"], retry="12:30")
    farm.run(0, "batch2", fail=["301", "302"], retry="12:30")
    r = farm.result()
    assert (r.days[-1].download, r.days[-1].monitor) == ("fail", None)
    assert r.rows[0].now == "还缺，12:30 自动重试"


def test_task_added_after_its_time_is_not_missed_that_day(farm):
    farm.good(4, 3, 2, 1)
    farm.records[0]["at"] = at(0, "10:00:00")
    assert states(farm.result())[0][-1] is None and states(farm.result())[1][-1] is None
    farm.records[0]["at"] = at(0, "07:35:00")            # batch1 was too late for today, batch2 was not
    r = farm.result()
    assert r.days[-1].download == "off" and [row.batch for row in r.rows if row.stations] == ["batch2"]


def test_batches_of_one_farm_task(farm):
    """One task downloads both batches; each has its own days, failures and rows."""
    both = {"一场": ["101", "102"], "西区": ["301", "302"]}
    parts = {"b1": {"一场": ["101"]}, "b2": {"一场": ["102"], "西区": ["301", "302"]}}
    task = {"name": "全场", "time": "07:30", "farm": "一场", "sites": both}
    farm.records = [{"kind": "plan", "at": at(10, "07:00:00"), "monitor": True, "tasks": [{**task, "batches": parts}]}]
    farm.config.schedules = [{"name": "全场", "time": "07:30", "profile": "一场", "sites": [
        {"profile": site, "batch": batch, "locations": " ".join(stations)}
        for batch, sites in parts.items() for site, stations in sites.items()]}]
    for n in (4, 3, 2, 0):                                 # nothing ran yesterday
        farm.run(n, "全场", fail=["102"] if n == 3 else [], **both)
    r = farm.result()
    assert [(b.name, b.sites, b.count["ok"], b.count["fail"], b.count["off"], b.worst) for b in r.batches] == [
        ("b1", "一场", 4, 0, 1, ""), ("b2", "一场、西区", 3, 1, 1, "102（1 天）")]
    assert [(row.batch, row.stations, row.state) for row in r.rows if row.stations] == [
        ("全部", "全部 4 台", "off"), ("b2", "102", "fail")]
    assert states(farm.result(batch="b1"))[0] == ["ok", "ok", "ok", "off", "ok"]
    assert states(farm.result(batch="b2"))[0] == ["ok", "fail", "ok", "off", "ok"]
    # a batch that was added after the run of today is not missed today
    farm.records.append({"kind": "plan", "at": at(0, "20:00:00"), "monitor": True, "tasks": [
        {**task, "sites": {**both, "西区": ["301", "302", "303"]}, "batches": {**parts, "b3": {"西区": ["303"]}}}]})
    assert farm.result().days[-1].download == "ok" and farm.result(batch="b3").days[-1].download is None


def test_run_that_was_cut_off(farm):
    from tidyppt_station import runstats

    farm.good(4, 2, 1, 0)
    farm.run(3, "batch2")
    farm.run(3, "batch1", fail=["102"], end=False)
    r = farm.result()
    assert r.days[1].download == "fail"
    assert r.rows[-1].reason == runstats.CUT or r.rows[-2].reason == runstats.CUT


def test_days_before_the_records_come_from_the_files(farm):
    farm.records = []
    farm.file("一场", "101", day(4), day(3))
    farm.file("一场", "102", day(4), day(3), rows=0)
    r = farm.result()
    assert states(r) == ([None, "ok", None, None, None], [None] * 5)
    assert (r.days[1].ok, r.days[1].empty) == (1, 1) and "推算" in r.days[1].note


def test_records_of_a_log(appdata):
    from tidyppt_station import runlog, settings

    settings.use_own_folder()
    lines = ["[2026-12-29 07:30:00] —— 站点 1/3：一场（101 102）——",
             "[2026-12-29 07:30:10] ✓ 测定站 101，2026-12-28：有数据 → a.csv",
             "[2026-12-29 07:30:20] 测定站 102，2026-12-28 没有下载成功：Timeout 20000ms exceeded.",
             "[2026-12-29 07:30:30] ✗ 测定站 102，2026-12-28 失败：Timeout 20000ms exceeded.",
             "测定站 102，2026-12-28：Timeout 20000ms exceeded.",
             "[2026-12-29 07:31:00] —— 站点 2/3：西区（301）——",
             "[2026-12-29 07:31:30] ✗ 站点“西区”没有下载：登录失败，请检查网址、用户名和密码。",
             "[2026-12-29 07:31:00] —— 站点 3/3：东区（401）——",
             "[2026-12-29 07:31:30] ✗ 站点“东区”没有保存密码，跳过。"]
    record = runlog.Download("定时", "全场", "一场", {
        "一场": (appdata / "a", ["101", "102"]), "西区": (appdata / "b", ["301"]), "东区": (appdata / "c", ["401"])},
        ["2026-12-28"])
    files = record.end(lines, retry="08:31")["files"]
    assert files == {"一场|101|2026-12-28": ["ok", ""],
                     "一场|102|2026-12-28": ["fail", "网站响应超时（Timeout 20000ms exceeded.）"],
                     "西区|301|2026-12-28": ["fail", "登录失败，请检查网址、用户名和密码"],
                     "东区|401|2026-12-28": ["fail", "没有保存密码"]}
    assert [r["kind"] for r in runlog.read()] == ["download", "download-end"]
    runlog.monitor_done("自动", "一场", ["① 读取数据", "✗ 没有完成（⑤ 写出表格）：文件被占用或没有写入权限：a.xlsx", "   怎么办：关闭"],
                        ok=False)
    assert runlog.read()[-1]["reason"] == "写出表格时：文件被占用或没有写入权限：a.xlsx"
    assert not runlog.monitored_today("一场")
    with open(runlog.path(), "a", encoding="utf-8") as handle:
        handle.write('{"kind": "monitor", "at"\n')
    assert len(runlog.read()) == 3


def test_plan_is_noted_when_it_changes(farm):
    from tidypptsdd.config import Config

    from tidyppt_station import runlog, settings

    config, s = Config.load(), settings.load()
    runlog.note_plan(config, s)
    runlog.note_plan(config, s)
    assert len(runlog.read()) == 1
    config.schedules[1]["paused"] = "2026-12-28"
    runlog.note_plan(config, s)
    assert [[t["name"] for t in r["tasks"]] for r in runlog.read()] == [["batch1", "batch2"], ["batch1"]]


def test_records_never_stop_a_download(appdata, monkeypatch):
    from tidyppt_station import runlog

    monkeypatch.setattr(runlog, "_append", lambda record: 1 / 0)
    record = runlog.Download("手动", "", "一场", {"一场": (appdata, ["1"])}, ["2026-12-28"])
    assert record.end([]) is None
    runlog.monitor_done("手动", "一场", [])


# ---------------------------------------------------------------- 当天自动重试

def test_retry_times():
    from tidyppt_station import retry

    assert retry.next_time(0, NOW) == NOW + dt.timedelta(hours=1)
    assert retry.next_time(2, NOW) and retry.next_time(3, NOW) is None
    assert retry.next_time(0, NOW.replace(hour=23, minute=30)) is None         # tomorrow's run fetches it
    assert retry.take(["run", "--log", "a", "--retry", "2"]) == (["run", "--log", "a"], 2)
    assert retry.take(["run"]) == (["run"], 0)


def test_retry_task_xml():
    from xml.etree import ElementTree

    from tidyppt_station import retry

    xml = retry.task_xml(NOW, ["C:\\a b\\x.exe", "run", "--log", "batch1", "--retry", "1"])
    root = ElementTree.fromstring(xml.replace('encoding="UTF-16"', ""))
    ns = "{http://schemas.microsoft.com/windows/2004/02/mit/task}"
    trigger = root.find(f"{ns}Triggers/{ns}TimeTrigger")
    assert trigger.find(f"{ns}StartBoundary").text == "2026-12-29T12:00:00"
    assert trigger.find(f"{ns}EndBoundary").text == "2026-12-29T23:59:59"
    assert root.find(f"{ns}Settings/{ns}DeleteExpiredTaskAfter").text == "PT0S"
    assert root.find(f"{ns}Triggers/{ns}CalendarTrigger") is None
    assert root.find(f"{ns}Actions/{ns}Exec/{ns}Arguments").text == "run --log batch1 --retry 1"


@pytest.mark.skipif(os.name != "nt", reason="Windows Task Scheduler")
def test_retry_task_is_accepted_by_windows(appdata, monkeypatch):
    import subprocess

    from tidypptsdd import schedule

    from tidyppt_station import retry, settings

    settings.use_own_folder()
    monkeypatch.setattr(schedule, "TASK_FOLDER", "tidyppt-station-test")
    monkeypatch.setattr(retry, "next_time", lambda done: dt.datetime.now().replace(hour=23, minute=58, second=0))
    lines = []
    name = schedule.task_name("重试\\batch1-1")
    try:
        assert retry.plan("batch1", ["run", "--log", "batch1"], 0, lines.append) == "23:58", lines
        assert subprocess.run(["schtasks", "/Query", "/TN", name], capture_output=True).returncode == 0
    finally:
        subprocess.run(["schtasks", "/Delete", "/F", "/TN", name], capture_output=True)


def test_failed_run_is_tried_again(farm, monkeypatch):
    """What the scheduled task does: fail, retry an hour later, monitor when something new came."""
    from tidypptsdd import cli as sdd_cli
    from tidypptsdd.config import Config

    from tidyppt_station import cli, retry, runlog, settings

    config = Config.load()
    config.schedules = config.schedules[:1]
    config.save()
    planned, monitored = [], []
    monkeypatch.setattr(retry, "plan", lambda name, argv, tried, log: planned.append((name, argv, tried)) or "08:31")
    monkeypatch.setattr(settings, "monitor_farm", lambda *a, **k: monitored.append(1) or {"report": "r"})
    yesterday = (dt.date.today() - dt.timedelta(days=1)).isoformat()
    script = []

    def download(argv):
        handle, log = sdd_cli._open_log("batch1")
        with handle:
            code, lines = script.pop(0)
            for line in lines:
                log(line)
        return code

    monkeypatch.setattr(sdd_cli, "main", download)
    argv = ["run", "--days-ago", "1", "--log", "batch1", "--profile", "一场", "--locations", "101-102"]
    good, bad = (f"✓ 测定站 101，{yesterday}：有数据 → a", f"✗ 测定站 102，{yesterday} 失败：Timeout 20000ms exceeded.")
    script[:] = [(2, ["错误：登录失败"]), (1, [good, bad]), (1, [bad]), (0, [good.replace("101", "102")])]
    assert cli.main(argv) == 2 and not monitored
    assert cli.main([*argv, "--retry", "1"]) == 1 and len(monitored) == 1
    assert cli.main([*argv, "--retry", "2"]) == 1 and len(monitored) == 1        # nothing new
    assert cli.main([*argv, "--retry", "3"]) == 0 and len(monitored) == 2
    assert planned == [("batch1", argv, 0), ("batch1", argv, 1), ("batch1", argv, 2)]
    ends = [r for r in runlog.read() if r["kind"] == "download-end"]
    assert ends[0]["files"] == {f"一场|{s}|{yesterday}": ["fail", "登录失败"] for s in ("101", "102")}
    assert ends[0]["retry"] == "08:31" and ends[3]["retry"] == ""
    assert [r["how"] for r in runlog.read() if r["kind"] == "download"] == ["定时"] + ["重试"] * 3
    log = runlog.day_log(dt.date.today().isoformat()).read_text(encoding="utf-8")
    assert log.count("━━━━ 定时下载 batch1") == 4 and "登录失败" in log
    # the task was paused in the meantime
    config.schedules[0]["paused"] = yesterday
    config.save()
    assert cli.main([*argv, "--retry", "1"]) == 0 and not script


# ---------------------------------------------------------------- the page

@pytest.mark.skipif(not has_display(), reason="no display")
def test_stats_page(farm, monkeypatch, tmp_path):
    from tkinter import filedialog

    from tidypptsdd import gui as sdd_gui

    from tidyppt_station import gui, runlog

    today = dt.date.today()
    farm.records[0]["at"] = at(4, "07:00:00")
    farm.good(4, 2, 1, 0)
    farm.run(3, "batch1", fail=["102"])
    farm.run(3, "batch2", fail=["301"])
    farm.monitor(3)

    def moved(text):      # the records and files of NOW, as if it were today
        for n in range(13):
            text = text.replace(day(n), f"@{n}@")
        for n in range(13):
            text = text.replace(f"@{n}@", (today - dt.timedelta(days=n)).isoformat())
        return text

    runlog.path().parent.mkdir(parents=True, exist_ok=True)
    runlog.path().write_text(moved("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in farm.records)), encoding="utf-8")
    files = [(f.rename(f.with_name(f"{f.name}.old")), f.with_name(moved(f.name)))      # first all away: the days overlap
             for f in list(farm_folder(farm).parent.rglob("*.csv"))]
    for old, new in files:
        assert not new.exists()
        old.rename(new)
    out, jobs = {}, []

    def download(job, log, stop):
        jobs.append((job.url, job.locations, job.date_start, job.date_end))
        log("本次下载 = 1 个文件。")
        return 1, 0, []

    monkeypatch.setattr(sdd_gui, "run_download", download)
    from tidypptsdd.config import Profile
    from tkinter import messagebox

    monkeypatch.setattr(Profile, "password", lambda self: "pw")
    for name in ("showinfo", "showwarning"):
        monkeypatch.setattr(messagebox, name, lambda *a, **k: out.setdefault("boxes", []).append(a))

    def wait(app, done, seconds=15):
        import time

        end = time.monotonic() + seconds
        while not done() and time.monotonic() < end:
            app.root.update()
            time.sleep(0.02)
        assert done()

    def ready(app):
        app.auto_monitor.set(False)
        app.tabs.select(gui.STATS)
        page = app.stats
        wait(app, lambda: page.result is not None)
        out["summary"] = app.stats_text["数据下载"].get()
        out["head"] = page.head_text.get()
        fails = page.trees["失败和没运行"]
        out["fails"] = [fails.item(i, "values")[2:4] for i in fails.get_children()]
        out["cells"] = len(page.cells.canvas.find_all())
        page.pick(page.result.days[-1].day)
        out["one_day"] = (len(fails.get_children()), len(page.trees["每日汇总"].get_children()))
        page.pick("")
        monkeypatch.setattr(filedialog, "asksaveasfilename", lambda **k: str(tmp_path / "x.csv"))
        page.export()
        page.set_days(7)
        wait(app, lambda: len(page.result.days) == 7)
        out["before"] = str(page.fill_button.cget("state"))
        fails.selection_set(fails.get_children())
        app.root.update()
        out["after"] = str(page.fill_button.cget("state"))
        app.v["locations"].set("999")
        page.fill()
        wait(app, lambda: len(jobs) == 2 and app.before_fill is None)
        out["typed"] = (app.v["profile"].get(), app.v["locations"].get())

    gui.run_gui(autoclose_ms=300, on_ready=ready)
    data = (today - dt.timedelta(days=4)).isoformat()
    assert out["summary"].startswith("近30天　成功 4 天 · 已补上 0 天 · 失败 1 天")
    assert "还有 2 台测定站的数据没补上：102（" in out["head"]
    assert out["fails"] == [("batch1", "102"), ("batch2", "301")]
    assert out["cells"] > 60 and out["one_day"] == (0, 1)
    assert (out["before"], out["after"]) == ("disabled", "normal")
    assert sorted(jobs) == [("http://a", "102", data, data), ("http://b", "301", data, data)]
    assert out["typed"] == ("一场", "999")
    assert "batch1,102" in (tmp_path / "x.csv").read_text(encoding="utf-8-sig")
    assert [r["how"] for r in runlog.read() if r["kind"] == "download" and not r["task"]] == ["手动", "手动"]
