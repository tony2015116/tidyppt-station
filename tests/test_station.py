import json
from pathlib import Path

import pytest

from conftest import has_display, write_json


def test_own_folder_takes_over_sites_but_not_tasks(appdata):
    from tidypptsdd import downloader, schedule
    from tidypptsdd.config import Config
    from tidypptsdm import gui as sdm_gui

    from tidyppt_station import settings

    old = appdata / "appdata" / "tidypptsdd"
    write_json(old / "config.json", {
        "profiles": [{"name": "一场", "url": "http://192.168.1.10", "username": "admin", "password_blob": "xx"}],
        "groups": {"batch1": "101-103"}, "download_path": "D:/测定站数据",
        "schedules": [{"name": "batch1", "time": "07:30"}],
        "alert_schedules": [{"name": "系统关注-一场", "minutes": 10}]})
    (old / "系统关注历史.csv").write_text("日期\n", encoding="utf-8")
    write_json(Path(sdm_gui.SETTINGS_FILE), {"days": 9, "out": "D:/监控"})

    settings.use_own_folder()

    here = appdata / "appdata" / "tidyppt-station"
    assert downloader.config_path() == here / "config.json"
    assert schedule.TASK_FOLDER == "tidyppt-station"
    config = Config.load()
    assert [p.name for p in config.profiles] == ["一场"]
    assert config.profiles[0].password_blob == "xx"
    assert config.groups == {"batch1": "101-103"}
    assert config.schedules == [] and config.alert_schedules == []
    assert (here / "系统关注历史.csv").exists()
    assert sdm_gui.load_settings()["days"] == 9
    # the old settings are left as they were
    assert json.loads((old / "config.json").read_text(encoding="utf-8"))["schedules"]


def test_scheduled_task_runs_this_program(appdata):
    from tidypptsdd import schedule

    from tidyppt_station import settings

    settings.use_own_folder()
    cmd = schedule.exe_command(["run", "--log", "batch1"])
    assert cmd[1:] == ["-m", "tidyppt_station", "run", "--log", "batch1"]


def test_farm_folders():
    from tidyppt_station import settings

    s = {"farms": {"西区": "一场"}}
    assert settings.farm_of("一场", s) == "一场"
    assert settings.farm_of("西区", s) == "一场"
    assert settings.farms(["一场", "西区", "二场"], s) == ["一场", "二场"]
    assert settings.sites_of("一场", ["一场", "西区", "二场"], s) == ["一场", "西区"]
    root = Path("D:/data")
    assert settings.raw_folder(root, "一场", s) == root / "一场" / "原始数据"
    assert settings.raw_folder(root, "西区", s) == root / "一场" / "原始数据" / "西区"
    assert settings.results_folder(root, "一场") == root / "一场" / "监控结果"
    with pytest.raises(ValueError):
        settings.check_farm_name("一/场")


def _csv(path: Path, text: str = "a,b\n1,2\n"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_farm_files_all_sites_and_clashes(tmp_path):
    from tidyppt_station import settings

    s = {"farms": {"西区": "一场"}}
    raw = tmp_path / "一场" / "原始数据"
    _csv(raw / "NonEmptyCSVs" / "101" / "location101_2026-12-16.csv")
    _csv(raw / "NonEmptyCSVs" / "102" / "location102_2026-12-16.csv")
    _csv(raw / "EmptyCSVs" / "103" / "location103_2026-12-16.csv")
    _csv(raw / "西区" / "NonEmptyCSVs" / "301" / "location301_2026-12-16.csv")
    _csv(raw / "西区" / "NonEmptyCSVs" / "102" / "location102_2026-12-16.csv")
    _csv(tmp_path / "二场" / "原始数据" / "NonEmptyCSVs" / "501" / "x.csv")
    files, clashes = settings.farm_files(tmp_path, "一场", ["一场", "西区", "二场"], s)
    assert sorted(f.parent.name for f in files) == ["101", "301"]
    assert clashes == {"102": ["一场", "西区"]}
    assert "测定站 102 在 一场、西区" in settings.clash_text(clashes)


def test_monitor_farm_reads_every_site(appdata):
    from tidypptsdm.datasets import write_example

    from tidyppt_station import settings

    settings.use_own_folder()
    s = {"farms": {"西区": "一场"}}
    raw = appdata / "data" / "一场" / "原始数据"
    write_example(raw / "NonEmptyCSVs" / "1", "nedap")
    _csv(raw / "EmptyCSVs" / "9" / "empty.csv", "")   # header-only files are not read
    lines: list[str] = []
    result = settings.monitor_farm(appdata / "data", "一场", ["一场", "西区"], s, lines.append)
    assert result is not None, lines
    assert Path(result["report"]).exists()
    assert Path(result["report"]).is_relative_to(appdata / "data" / "一场" / "监控结果")


def test_day_downloaded_twice_is_monitored_once(appdata):
    from tidypptsdm.datasets import load_example

    from tidyppt_station import settings

    settings.use_own_folder()
    raw = load_example("nedap")
    raw = raw[raw["location"].astype(str) == "101"]
    day = raw["visit_time"].astype(str).str[:10]
    folder = appdata / "data" / "一场" / "原始数据" / "NonEmptyCSVs" / "101"
    folder.mkdir(parents=True)

    def download(d, on):
        raw[day == d].to_csv(folder / f"location101_{d}data_{on}download.csv", index=False)

    def feed():
        lines: list[str] = []
        result = settings.monitor_farm(appdata / "data", "一场", ["一场"], {}, lines.append)
        assert result is not None, lines
        return result["monitor"].stations["feed_kg"].tolist(), lines

    for d in ("2024-05-23", "2024-05-24", "2024-05-25"):
        download(d, "2024-05-26")
    once, _ = feed()
    download("2024-05-25", "2024-05-27")
    twice, lines = feed()
    assert twice == once
    assert any("1 个文件是同一测定站同一天较早下载的" in line for line in lines)


def test_run_downloads_then_monitors_the_farm(appdata, monkeypatch):
    from tidypptsdd import cli as sdd_cli
    from tidypptsdd.config import Config, Profile

    from tidyppt_station import cli, settings

    settings.use_own_folder()
    config = Config(profiles=[Profile(name="西区")], download_path=str(appdata / "data"))
    config.save()
    settings.save({**settings.load(), "farms": {"西区": "一场"}})
    seen = {}
    monkeypatch.setattr(sdd_cli, "main", lambda argv: seen.setdefault("argv", argv) and 0)
    monkeypatch.setattr(settings, "monitor_farm",
                        lambda root, farm, sites, s, log, config=None: seen.update(farm=farm, root=root) or {"report": "r"})
    assert cli.main(["run", "--profile", "西区", "--log", "t"]) == 0
    assert seen["argv"] == ["run", "--profile", "西区", "--log", "t", "--catch-up", "30"]
    assert seen["farm"] == "一场" and seen["root"] == str(appdata / "data")
    seen.clear()
    assert cli.main(["run", "--profile", "西区", "--no-monitor"]) == 0
    assert "farm" not in seen


@pytest.mark.skipif(not has_display(), reason="no display")
def test_window_tabs_and_folders(appdata):
    from tidypptsdd.config import Config, Profile

    from tidyppt_station import gui, settings

    settings.use_own_folder()
    Config(profiles=[Profile(name="一场", url="http://192.168.1.10", username="a")], active_profile="一场",
           download_path=str(appdata / "data"), locations="101").save()
    out = {}

    def ready(app):
        tabs = [app.tabs.tab(t, "text").strip() for t in app.tabs.tabs()]
        out["tabs"] = tabs
        out["current"] = app.tabs.index("current")
        app.v["password"].set("pw")
        app.v["profile"].set("西区")
        app.v["url"].set("http://192.168.1.11")
        app.v["username"].set("b")
        app.farm.set("一场")
        out["saved"] = app.save_profile(quiet=True)
        app.v["locations"].set("101")
        job, _ = app.checked_job()
        out["path"] = job.download_path
        out["layout"] = app.layout_text.get()
        app.tabs.select(gui.MONITOR)
        app.on_tab()
        out["farms"] = app.farm_names()
        out["data"], out["out"] = app.monitor.v_data.get(), app.monitor.v_out.get()

    gui.run_gui(autoclose_ms=300, on_ready=ready)
    assert out["tabs"] == ["系统关注", "数据下载", "数据监控", "运行统计", "设置"]
    assert out["current"] == gui.ALERTS
    assert out["saved"]
    assert out["path"] == str(appdata / "data" / "一场" / "原始数据" / "西区")
    assert "原始数据" in out["layout"]
    assert out["farms"] == ["一场"]
    assert out["data"] == str(appdata / "data" / "一场" / "原始数据")
    assert out["out"] == str(appdata / "data" / "一场" / "监控结果")
    assert settings.load()["farms"] == {"西区": "一场"}


def test_farm_waits_for_all_its_tasks(appdata):
    import datetime as dt

    from tidyppt_station import settings

    settings.use_own_folder()
    s = {"farms": {"二区": "一场"}}
    sites = ["一场", "二区", "二场"]
    schedules = [{"name": "一区早", "profile": "一场"}, {"name": "一区晚", "profile": "一场"},
                 {"name": "二区", "profile": "二区"}, {"name": "二场", "profile": "二场"}]
    settings.mark_downloaded("一场", "一区早")
    assert settings.still_waiting("一场", sites, schedules, s, task="一区早") == ["定时任务“一区晚”", "定时任务“二区”"]
    settings.mark_downloaded("一场", "一区晚")
    settings.mark_downloaded("二区", "二区")
    assert settings.still_waiting("一场", sites, schedules, s, task="二区") == []
    # yesterday's downloads do not count
    tomorrow = dt.date.today() + dt.timedelta(days=1)
    assert settings.still_waiting("一场", sites, schedules, s, task="二区", day=tomorrow)
    # in the window: every site of the farm downloaded today
    assert settings.still_waiting("一场", sites, [], s) == []
    assert settings.still_waiting("二场", sites, [], s) == ["站点“二场”"]
    assert "还差 站点“二场”" in settings.waiting_text("二场", ["站点“二场”"])


def test_farm_does_not_wait_for_paused_tasks(appdata):
    from tidyppt_station import settings

    settings.use_own_folder()
    s = {"farms": {"二区": "一场", "三区": "一场"}}
    sites = ["一场", "二区", "三区"]
    schedules = [{"name": "一区", "profile": "一场"}, {"name": "二区", "profile": "二区", "paused": "2026-12-24"},
                 {"name": "两个区", "profile": "二区", "paused": "2026-12-24",
                  "sites": [{"profile": "二区", "locations": "1"}, {"profile": "三区", "locations": "2"}]}]
    assert settings.paused_sites(schedules) == {"二区", "三区"}
    settings.mark_downloaded("一场", "一区")
    assert settings.still_waiting("一场", sites, schedules, s, task="一区") == []
    assert settings.still_waiting("一场", sites, schedules, s) == []
    # one task of the site still runs: the site is waited for
    schedules.append({"name": "三区", "profile": "三区"})
    assert settings.still_waiting("一场", sites, schedules, s) == ["站点“三区”"]
    # everything paused, downloaded by hand: all of the farm, as without tasks
    schedules = [{"name": n, "profile": n, "paused": "2026-12-24"} for n in sites]
    assert settings.still_waiting("一场", sites, schedules, s) == ["站点“二区”", "站点“三区”"]


@pytest.mark.skipif(not has_display(), reason="no display")
def test_window_pause_farm_task(appdata, monkeypatch):
    from tidypptsdd import schedule
    from tidypptsdd.config import Config, Profile

    from tidyppt_station import farmtask, gui, settings

    settings.use_own_folder()
    calls, out = [], {}
    monkeypatch.setattr(schedule, "set_enabled", lambda name, enabled: calls.append((name, enabled)))
    monkeypatch.setattr(schedule, "schedule_daily", lambda name, *a, enabled: calls.append(("save", enabled)))
    monkeypatch.setattr(schedule, "task_status", lambda: {})
    monkeypatch.setattr(Profile, "remembers_password", property(lambda self: True))
    Config(profiles=[Profile(name="一场", url="http://a", username="a", password_blob="x")], active_profile="一场",
           download_path=str(appdata / "data"),
           schedules=[farmtask.make_entry("全场", "07:30", "一场", [{"profile": "一场", "locations": "101"}],
                                          "edge")]).save()

    def ready(app):
        d = app.manage_schedules()
        d.show()
        d.pause()
        d.show()
        out["shown"] = (d.tree.set("全场", "next"), d.pause_button.cget("text"), str(d.run_button.cget("state")))
        out["text"] = d.paused.get()
        app.monitor.show_farm("一场")
        out["sites"] = app.monitor.sites_text.get()
        d.save()
        out["saved"] = Config.load().schedule("全场")
        d.show()
        d.pause()

    gui.run_gui(autoclose_ms=300, on_ready=ready)
    assert out["shown"] == ("已暂停", "恢复", "disabled")
    assert "不等暂停的任务" in out["text"] and "定时已暂停" in out["sites"]
    assert out["saved"]["paused"] and farmtask.is_farm_task(out["saved"])
    assert calls == [("全场", False), ("save", False), ("全场", True)]
    assert "paused" not in Config.load().schedule("全场")


def test_scheduled_run_monitors_after_the_last_task_of_the_farm(appdata, monkeypatch):
    from tidypptsdd import cli as sdd_cli
    from tidypptsdd.config import Config, Profile

    from tidyppt_station import cli, settings

    settings.use_own_folder()
    Config(profiles=[Profile(name="一区"), Profile(name="二区")], download_path=str(appdata / "data"),
           schedules=[{"name": "一区", "profile": "一区", "time": "07:30"},
                      {"name": "二区", "profile": "二区", "time": "07:50"}]).save()
    settings.save({**settings.load(), "farms": {"一区": "一场", "二区": "一场"}})
    monitored = []
    monkeypatch.setattr(sdd_cli, "main", lambda argv: 0)
    monkeypatch.setattr(settings, "monitor_farm",
                        lambda root, farm, sites, s, log, config=None: monitored.append(farm) or {"report": "r"})
    assert cli.main(["run", "--profile", "一区", "--log", "一区"]) == 0
    assert monitored == []
    log = (appdata / "appdata" / "tidyppt-station" / "logs" / "一区.log").read_text(encoding="utf-8")
    assert "还差 定时任务“二区”" in log
    assert cli.main(["run", "--profile", "二区", "--log", "二区"]) == 0
    assert monitored == ["一场"]


def test_farm_task_downloads_each_site_then_monitors(appdata, monkeypatch):
    from tidypptsdd import downloader, schedule
    from tidypptsdd.config import Config, Profile

    from tidyppt_station import cli, farmtask, settings

    settings.use_own_folder()
    monkeypatch.setattr(Profile, "password", lambda self: "pw")
    sites = [{"profile": "西区", "locations": "301"}, {"profile": "一场", "locations": "101 102"}]
    entry = farmtask.make_entry("全场", "07:30", "一场", sites, "edge")
    assert entry["profile"] == "西区" and entry["locations"] == "西区：301　一场：101 102"
    config = Config(profiles=[Profile(name="一场", password_blob="x"), Profile(name="西区", password_blob="x"),
                              Profile(name="空", password_blob="")],
                    download_path=str(appdata / "data"), schedules=[entry])
    config.save()
    farmtask.check_entry(entry, config)
    bad = farmtask.make_entry("x", "07:30", "一场", [{"profile": "空", "locations": "1"}], "edge")
    with pytest.raises(ValueError, match="记住密码"):
        farmtask.check_entry(bad, config)
    registered = {}
    monkeypatch.setattr(schedule, "schedule_daily", lambda name, time, args, enabled: registered.update(name=name, args=args, enabled=enabled))
    farmtask.register(entry)
    assert registered == {"name": "全场", "args": ["--farm-task", "全场"], "enabled": True}
    farmtask.register({**entry, "paused": "2026-12-26"})
    assert registered["enabled"] is False

    settings.save({**settings.load(), "farms": {"西区": "一场"}})
    calls, monitored = [], []

    def fake_download(job, log, stop=None):
        calls.append((job.locations, job.download_path, job.date_start, job.catch_up, job.again))
        log("✓ 测定站 1：有数据")
        return 1, 0, ([] if len(calls) == 1 else ["✗ 测定站 102 失败"])

    monkeypatch.setattr(downloader, "run_download", fake_download)
    monkeypatch.setattr(settings, "monitor_farm",
                        lambda root, farm, sites, s, log, config=None: monitored.append(farm) or {"report": "r"})
    code = cli.main(["run", "--days-ago", "1", "--log", "全场", "--farm-task", "全场"])
    assert code == 1                                     # one file failed
    root = appdata / "data" / "一场" / "原始数据"
    assert [c[:2] for c in calls] == [("301", str(root / "西区")), ("101 102", str(root))]
    assert {c[3:] for c in calls} == {(30, False)}        # the days missed in the last month too
    assert monitored == ["一场"]
    log = (appdata / "appdata" / "tidyppt-station" / "logs" / "全场.log").read_text(encoding="utf-8")
    assert "站点 1/2：西区" in log and "完成。2/2 个站点，有数据 2 个，无数据 0 个，失败 1 个。" in log
    assert settings.downloaded_today("site", "西区") and settings.downloaded_today("task", "全场")
    assert Config.load().download_path == str(appdata / "data")   # the data folder is not changed


def test_farm_task_downloads_the_batches_of_a_site_together(appdata, monkeypatch):
    from tidypptsdd import downloader
    from tidypptsdd.config import Config, Profile

    from tidyppt_station import cli, farmtask, runlog, settings

    settings.use_own_folder()
    monkeypatch.setattr(Profile, "password", lambda self: "pw")
    rows = [("一场", "b1", "101-102"), ("西区", "b1", "301"), ("一场", "b2", "103"), ("一场", "b3", "没有的分组")]
    entry = farmtask.make_entry("全场", "07:30", "一场", [
        {"profile": p, "batch": b, "locations": where} for p, b, where in rows], "edge")
    Config(profiles=[Profile(name="一场", password_blob="x"), Profile(name="西区", password_blob="x")],
           download_path=str(appdata / "data"), schedules=[entry]).save()
    settings.save({**settings.load(), "farms": {"西区": "一场"}, "monitor_after_download": False})
    calls = []
    monkeypatch.setattr(downloader, "run_download",
                        lambda job, log, stop=None: calls.append(job.locations) or (1, 0, []))
    assert cli.main(["run", "--days-ago", "1", "--log", "全场", "--farm-task", "全场"]) == 1
    assert calls == ["101-102 103", "301"]               # one login per site; b3 does not stop the others
    log = (appdata / "appdata" / "tidyppt-station" / "logs" / "全场.log").read_text(encoding="utf-8")
    assert "站点 1/2：一场（b1（101-102）、b2（103）、b3（没有的分组）" in log and "✗ 批次“b3”没有下载" in log
    record = next(r for r in runlog.read() if r["kind"] == "download")
    assert record["sites"] == {"一场": ["101", "102", "103"], "西区": ["301"]}


@pytest.mark.skipif(not has_display(), reason="no display")
def test_window_adding_a_task_keeps_the_others(appdata, monkeypatch):
    """The window 添加定时 kept the name of the last task, and the new one replaced it."""
    from tkinter import messagebox

    from tidypptsdd import schedule
    from tidypptsdd.config import Config, Profile

    from tidyppt_station import gui, settings

    settings.use_own_folder()
    asked, warned, out, answer = [], [], {}, [False]
    monkeypatch.setattr(messagebox, "askyesno", lambda title, text, **k: asked.append(text) or answer[0])
    monkeypatch.setattr(messagebox, "showwarning", lambda title, text, **k: warned.append(text))
    monkeypatch.setattr(schedule, "schedule_daily", lambda *a, **k: [])
    monkeypatch.setattr(schedule, "task_status", lambda: {})
    monkeypatch.setattr(Profile, "remembers_password", property(lambda self: True))
    monkeypatch.setattr(Profile, "password", lambda self: "pw")
    Config(profiles=[Profile(name=n, url="http://a", username="a", password_blob="x") for n in ("一区", "二区")],
           active_profile="一区", download_path=str(appdata / "data"), groups={"一栋": "101", "二栋": "301"}).save()

    def ready(app):
        def choose(site, stations):
            app.v["profile"].set(site)
            app.load_profile(site)
            app.remember.set(True)
            app.v["locations"].set(stations)

        def tasks():
            return {t["name"]: (t["profile"], t["locations"]) for t in app.config.schedules}

        choose("一区", "一栋")
        app.add_schedule().add()
        choose("二区", "二栋")
        app.add_schedule().add()
        out["two"] = tasks()
        choose("二区", "一栋")                         # the same group name at another site
        dialog = app.add_schedule()
        out["free"] = app.v["schedule_name"].get()
        choose("二区", "二栋")                         # chosen while the window is open
        choose("二区", "一栋 302")
        out["follows"] = app.v["schedule_name"].get()
        app.v["schedule_name"].set("一栋")            # typed: the name of the task of the other site
        dialog.add()
        out["no"] = tasks(), bool(dialog.window.winfo_exists())
        answer[0] = True
        dialog.add()
        out["yes"] = tasks()
        d = app.manage_schedules()
        d.tree.selection_set("二栋")
        d.show()
        d.v["name"].set("一栋")
        d.save()
        out["renamed"] = tasks()

    gui.run_gui(autoclose_ms=300, on_ready=ready)
    assert out["two"] == {"一栋": ("一区", "一栋"), "二栋": ("二区", "二栋")}
    assert out["free"] == out["follows"] == "一栋-二区"
    assert out["no"] == (out["two"], True) and "站点“一区”" in asked[0]
    assert out["yes"] == {**out["two"], "一栋": ("二区", "一栋 302")} and len(asked) == 2
    assert out["renamed"] == out["yes"] and "已经有定时任务“一栋”" in warned[0]


@pytest.mark.skipif(not has_display(), reason="no display")
def test_window_batches_of_a_farm_task(appdata, monkeypatch):
    from tkinter import messagebox

    from tidypptsdd import schedule
    from tidypptsdd.config import Config, Profile

    from tidyppt_station import farmtask, gui, settings

    settings.use_own_folder()
    monkeypatch.setattr(schedule, "schedule_daily", lambda *a, **k: [])
    monkeypatch.setattr(schedule, "unschedule", lambda *a: True)
    monkeypatch.setattr(schedule, "task_status", lambda: {})
    monkeypatch.setattr(Profile, "remembers_password", property(lambda self: True))
    monkeypatch.setattr(messagebox, "showwarning", lambda *a, **k: pytest.fail(str(a)))
    old = [{"profile": "一场", "locations": "101"}, {"profile": "西区", "locations": "301"}]     # as 0.3.3 saved it
    Config(profiles=[Profile(name=n, url="http://a", username="a", password_blob="x") for n in ("一场", "西区")],
           active_profile="一场", download_path=str(appdata / "data"), groups={"二栋": "201-202"},
           schedules=[farmtask.make_entry("一场全场", "07:30", "一场", old, "edge")]).save()
    settings.save({**settings.load(), "farms": {"西区": "一场"}, "batch_starts": {"一场全场": "2026-12-01"}})
    out = {}

    def ready(app):
        app.schedule_scope.set("farm")
        dialog = app.make_schedule()
        rows = dialog.rows
        out["old"] = [(r["profile"], r["batch"]) for r in rows.get()]
        rows.add(rows.sites[0])
        rows.rows[1]["var"].set("二栋")
        out["auto"] = rows.rows[1]["batch"].get()
        rows.rows[1]["batch"].set("b2")
        rows.add(rows.sites[1])
        rows.remove(rows.sites[1], rows.rows[-1])
        dialog.add()
        out["entry"] = app.config.schedule("一场全场")["sites"]
        starts = app.monitor.edit_starts()
        out["batches"] = list(starts.vars)
        starts.vars["b2"].set("2026-12-20")
        starts.save()
        d = app.manage_schedules()
        d.tree.selection_set("一场全场")
        d.show()
        d.v["name"].set("新全场")
        d.site_rows.rows[1]["batch"].set("b3")
        d.save()
        out["saved"] = [r["batch"] for r in app.config.schedule("新全场")["sites"]]
        out["starts"] = settings.load()["batch_starts"]
        out["shown"] = app.monitor.starts_text.get()

    gui.run_gui(autoclose_ms=300, on_ready=ready)
    assert out["old"] == [("一场", "一场全场"), ("西区", "一场全场")] and out["auto"] == "二栋"
    assert out["entry"] == [{"profile": "一场", "batch": "一场全场", "locations": "101"},
                            {"profile": "一场", "batch": "b2", "locations": "二栋"},
                            {"profile": "西区", "batch": "一场全场", "locations": "301"}]
    assert out["batches"] == ["一场全场", "b2"]
    assert out["saved"] == ["新全场", "b3", "新全场"]
    assert out["starts"] == {"新全场": "2026-12-01", "新全场/b3": "2026-12-20"}
    assert out["shown"] == "新全场 2026-12-01 起　b3 2026-12-20 起"


@pytest.mark.skipif(not has_display(), reason="no display")
def test_window_farm_task(appdata, monkeypatch):
    from tidypptsdd import schedule
    from tidypptsdd.config import Config, Profile

    from tidyppt_station import farmtask, gui, settings

    settings.use_own_folder()
    monkeypatch.setattr(schedule, "schedule_daily", lambda *a, **k: [])
    monkeypatch.setattr(schedule, "task_status", lambda: {})
    monkeypatch.setattr(Profile, "remembers_password", property(lambda self: True))
    from tkinter import messagebox

    def no_box(*args, **kwargs):
        raise AssertionError(args)

    monkeypatch.setattr(messagebox, "showwarning", no_box)
    Config(profiles=[Profile(name="一场", url="http://a", username="a", password_blob="x"),
                     Profile(name="西区", url="http://b", username="b", password_blob="x")],
           active_profile="一场", download_path=str(appdata / "data"), locations="101",
           groups={"b2": "301-302"}).save()
    settings.save({**settings.load(), "farms": {"西区": "一场"}})
    out = {}

    def ready(app):
        out["farm_text"] = app.scope_farm.get()
        app.v["locations"].set("101")
        app.schedule_scope.set("farm")
        dialog = app.make_schedule()
        out["rows"] = dialog.rows.get()
        dialog.rows.rows[1]["var"].set("b2")
        dialog.rows.move(1, -1)
        dialog.add()
        out["entry"] = app.config.schedule("一场全场")
        d = app.manage_schedules()
        d.fill({})
        d.tree.selection_set("一场全场")
        d.show()
        out["column"] = d.tree.set("一场全场", "profile")
        out["shown"] = d.site_rows.get()

    gui.run_gui(autoclose_ms=300, on_ready=ready)
    assert "一场 → 西区" in out["farm_text"]
    assert out["rows"] == [{"profile": "一场", "batch": "101", "locations": "101"},
                           {"profile": "西区", "batch": "", "locations": ""}]
    assert out["entry"]["sites"] == [{"profile": "西区", "batch": "b2", "locations": "b2"},
                                     {"profile": "一场", "batch": "101", "locations": "101"}]
    assert out["column"] == "全场：一场"
    assert out["shown"] == out["entry"]["sites"]
    assert farmtask.is_farm_task(Config.load().schedule("一场全场"))


@pytest.mark.skipif(not has_display(), reason="no display")
def test_every_page_fits_the_smallest_window(appdata):
    """On a small screen the tables shrink; every button stays inside the window."""
    from tidyppt_station import gui

    outside = []

    def look(app):
        root = app.root
        width, height = root.minsize()
        root.geometry(f"{width}x{height}")
        for page in range(5):
            app.tabs.select(page)
            root.update()
            todo = [app.tabs.nametowidget(app.tabs.select())]
            while todo:
                widget = todo.pop()
                todo += widget.winfo_children()
                if widget.winfo_class() == "TButton" and widget.winfo_ismapped():
                    right = widget.winfo_rootx() - root.winfo_rootx() + widget.winfo_reqwidth()
                    bottom = widget.winfo_rooty() - root.winfo_rooty() + widget.winfo_reqheight()
                    if right > width or bottom > height or widget.winfo_height() < widget.winfo_reqheight():
                        outside.append((page, str(widget.cget("text")), right, bottom))

    gui.run_gui(autoclose_ms=200, on_ready=look)
    assert not outside


@pytest.mark.skipif(not has_display(), reason="no display")
def test_progress_table_follows_the_log(appdata, monkeypatch):
    from tidypptsdd import gui as sdd_gui
    from tidypptsdd.config import Config, Profile

    from tidyppt_station import gui, settings

    settings.use_own_folder()
    Config(profiles=[Profile(name="一场", url="http://a", username="a")], active_profile="一场",
           download_path=str(appdata / "data"), locations="101-104").save()
    out = {}

    def download(job, log, stop):
        log("本次下载 = 4 个文件。")
        log("登录成功。")
        log("✓ 测定站 101，2026-12-27：有数据 → a.csv")
        log("测定站 102，2026-12-27 没有下载成功：Timeout")
        log("○ 测定站 103，2026-12-27：无数据 → b.csv")
        out["log"] = True
        return 1, 1, ["x"]

    monkeypatch.setattr(sdd_gui, "run_download", download)
    from tkinter import messagebox

    for name in ("showinfo", "showwarning"):
        monkeypatch.setattr(messagebox, name, lambda *a, **k: None)

    def states(app):
        return [app.table.state[item] for item in app.table.tree.get_children()]

    def ready(app):
        app.auto_monitor.set(False)
        for name in ("date_start", "date_end"):
            app.v[name].set("2026-12-27")
        app.v["password"].set("pw")
        app.v["locations"].set("101-104")
        job, _ = app.checked_job()
        app.worker(job)
        while not app.messages.empty():
            kind, payload = app.messages.get_nowait()
            if kind == "plan":
                app.table.start(payload)
                out["planned"] = states(app)
            elif kind == "log":
                app.append(payload)
        out["running"], out["now"] = states(app), app.now_text.get()
        app.append("测定站 104，2026-12-27 没有下载成功：Timeout")
        out["again"] = states(app)
        app.table.finish()
        out["stopped"] = states(app)
        out["last"] = app.log_bar.last.cget("text")

    gui.run_gui(autoclose_ms=200, on_ready=ready)
    assert out["planned"] == ["wait"] * 4
    assert out["running"] == ["ok", "retry", "empty", "now"] and "正在下载 104" in out["now"]
    assert out["again"] == ["ok", "now", "empty", "retry"]
    assert out["stopped"] == ["ok", "none", "empty", "none"]
    assert "测定站 104" in out["last"]


@pytest.mark.skipif(not has_display(), reason="no display")
def test_sites_and_groups_in_the_window(appdata):
    from tidypptsdd.config import Config, Profile

    from tidyppt_station import gui, settings

    settings.use_own_folder()
    Config(profiles=[Profile(name="一场", url="http://a", username="a"), Profile(name="二场", url="http://b")],
           active_profile="一场", groups={"b1": "101"}, locations="205",
           alert_urls={"二场": "http://b/alarm"}).save()
    out = {}

    def ready(app):
        app.root.update()
        app.site_tree.selection_set("1")
        app.root.update()
        out["picked"] = (app.v["profile"].get(), app.farm.get(), app.alert_url.get())
        app.alert_url.set("http://b/other")
        app.v["profile"].set("二场东区")          # typing a name must not load another site
        app.root.update()
        out["typed"] = app.v["profile"].get()
        out["saved"] = app.save_profile()
        out["sites"] = [app.site_tree.set(i, "站点") for i in app.site_tree.get_children()]
        app.v["locations"].set("205")
        for step in ("on", "off"):
            app.toggle_group("b1")
            out[step] = app.v["locations"].get()

    gui.run_gui(autoclose_ms=200, on_ready=ready)
    assert out["picked"] == ("二场", "二场", "http://b/alarm")
    assert out["typed"] == "二场东区" and out["saved"]
    assert out["sites"] == ["一场", "二场", "二场东区"]
    assert (out["on"], out["off"]) == ("205 b1", "205")
    assert Config.load().alert_urls == {"二场": "http://b/alarm", "二场东区": "http://b/other"}


@pytest.mark.skipif(not has_display(), reason="no display")
def test_window_icon(appdata):
    from tidyppt_station import gui

    out = {}
    gui.run_gui(autoclose_ms=100, on_ready=lambda app: out.update(icon=gui.set_icon(app.root)))
    assert out["icon"]


def test_batch_start_dates():
    """The batches are the daily download tasks, by name."""
    from tidypptsdd.config import Config

    from tidyppt_station import batches, farmtask

    assert [batches.parse_day(t) for t in ("2026-12-01", " 2026/12/1 ", "20261201", "")] == ["2026-12-01"] * 3 + [""]
    for bad in ("12-01", "2026-13-01", "20260230"):
        with pytest.raises(ValueError):
            batches.parse_day(bad)
    sites = [{"profile": "一场", "locations": "一区二栋"}, {"profile": "西区", "locations": "301"}]
    config = Config(groups={"一区二栋": "201-202"}, schedules=[
        farmtask.make_entry("batch1", "08:37", "一场", sites, "edge"),
        {"name": "batch2", "profile": "一场", "locations": "202,203"},
        {"name": "batch3", "profile": "二场", "locations": "没有的分组"}])
    s = {"farms": {"西区": "一场"}}
    assert batches.tasks_of("一场", config.schedules, s) == {"batch1": ["一区二栋", "301"], "batch2": ["202,203"]}
    assert batches.station_dates("一场", config, s) == ({}, [])
    batches.set_dates("一场", {"batch1": "2026-12-01", "batch2": "2026-12-20"}, config.schedules, s)
    batches.set_dates("二场", {"batch3": "2026-11-01"}, config.schedules, s)
    first, second = "2026-12-01", "2026-12-20"
    assert batches.station_dates("一场", config, s) == (
        {"201": [(first, None)], "202": [(first, None), (second, None)], "301": [(first, None)], "203": [(second, None)]}, [])
    starts, problems = batches.station_dates("二场", config, s)
    assert starts == {} and "batch3" in problems[0]
    batches.set_dates("一场", {"batch1": "", "batch2": second}, config.schedules, s)
    one, two, three = (config.schedule(f"batch{n}") for n in (1, 2, 3))
    assert batches.follow(two, {**two, "name": "batch9"}, s, {"batch9": "batch2"})
    assert not batches.follow(one, {**one, "name": "batch8"}, s, {"batch8": "batch1"})
    assert s["batch_starts"] == {"batch3": "2026-11-01", "batch9": second}
    assert batches.follow(three, None, s) and s["batch_starts"] == {"batch9": second}


def test_batch_end_dates():
    """A batch that has ended, and one without dates that follows it in a station."""
    import datetime as dt

    from tidypptsdd.config import Config

    from tidyppt_station import batches, settings
    from tidyppt_station.export import farm_batches

    config = Config(schedules=[{"name": "b1", "profile": "一场", "locations": "101-102"},
                               {"name": "b2", "profile": "一场", "locations": "102-103"},
                               {"name": "b3", "profile": "一场", "locations": "104"}])
    s = {"batch_starts": {"b1": "2026-10-01"}, "batch_ends": {"b1": "2026-12-01"}}       # b2 and b3: no dates
    one = ("2026-10-01", "2026-12-01")
    assert batches.station_dates("一场", config, s) == ({"101": [one], "102": [one, (None, None)]}, [])
    assert batches.short_text("一场", config.schedules, s) == "b1 2026-10-01 至 2026-12-01"
    assert [(b.start, b.end) for b in farm_batches("一场", config, s)[0]] == [one, ("", ""), ("", "")]
    old = config.schedule("b1")
    assert batches.follow(old, {**old, "name": "b9"}, s, {"b9": "b1"})
    assert s == {"batch_starts": {"b9": one[0]}, "batch_ends": {"b9": one[1]}}
    assert batches.follow({**old, "name": "b9"}, None, s) and s == {"batch_starts": {}, "batch_ends": {}}
    today = dt.date.today()
    ago = lambda n: (today - dt.timedelta(days=n)).isoformat()
    hint = batches.BatchDates.hint
    assert hint(ago(9), ago(2)) == "已结测 2 天" and hint(ago(9), ago(0)) == hint(ago(9)) == "今天是第 10 天"
    assert hint("", ago(-5)) == "监控到结测日期" and "之前" in hint(ago(2), ago(9)) and hint("") == "全部监控"
    from types import SimpleNamespace

    import pandas as pd

    def over(day, *ends):
        s = {"end_date": pd.Timestamp(day), "end_dates": {str(i): pd.Timestamp(e) for i, e in enumerate(ends)}}
        return settings.all_over({"monitor": SimpleNamespace(settings=s)})

    assert over(ago(2), ago(2)) and not over(ago(1), ago(1)) and not over(ago(2), ago(-3)) and not over(ago(2))


def test_batches_of_one_farm_task():
    """A row per batch: two at one site, and one in two sites; the dates stay with them."""
    from tidypptsdd.config import Config

    from tidyppt_station import batches, farmtask, runlog

    def task(*rows, name="全场"):
        return farmtask.make_entry(name, "08:37", "一场", [
            {"profile": p, "batch": b, "locations": where} for p, b, where in rows], "edge")

    old = task(("一场", "b1", "101-102"), ("一场", "b2", "103"), ("西区", "b2", "301"))
    assert old["locations"] == "一场：b1（101-102）、b2（103）　西区：b2（301）"
    s = {"farms": {"西区": "一场"}}
    config = Config(schedules=[old, {"name": "b1", "profile": "二场", "locations": "501"}])   # b1 of another farm
    batches.set_dates("一场", {"b1": "2026-12-01", "b2": "2026-12-20"}, config.schedules, s)
    assert batches.of_farm("二场", config.schedules, s) == {}
    assert batches.station_dates("一场", config, s)[0] == {
        "101": [("2026-12-01", None)], "102": [("2026-12-01", None)], "103": [("2026-12-20", None)],
        "301": [("2026-12-20", None)]}
    plan = runlog.tasks_now(config, s)
    assert plan[0]["sites"] == {"一场": ["101", "102", "103"], "西区": ["301"]} and "batches" not in plan[1]
    assert [(t["name"], t["task"], t["sites"]) for t in runlog.by_batch(plan)] == [
        ("b1", "全场", {"一场": ["101", "102"]}), ("b2", "全场", {"一场": ["103"], "西区": ["301"]}),
        ("b1", "b1", {"二场": ["501"]})]
    # b2 is called b3 now, b1 is gone, and a new b2 starts without a date
    new = task(("一场", "b3", "103"), ("西区", "b3", "301"), ("一场", "b2", "105"), name="新全场")
    assert batches.follow(old, new, s, {"b3": "b2"})
    assert batches.of_farm("一场", [new], s) == {"b3": "2026-12-20"} and len(s["batch_starts"]) == 1


def test_farm_task_checks_its_batches():
    from types import SimpleNamespace

    from tidyppt_station import farmtask

    config = SimpleNamespace(profiles=[], groups={}, profile=lambda name: SimpleNamespace(remembers_password=True))
    rows = [{"profile": "一场", "batch": "b1", "locations": "101-103"}, {"profile": "西区", "batch": "b1", "locations": "101"}]
    farmtask.check_entry(farmtask.make_entry("全场", "07:30", "一场", rows, "edge"), config)   # two sites: two stations
    rows.append({"profile": "一场", "batch": "b2", "locations": "103"})
    with pytest.raises(ValueError, match="103 写了两次.*b1.*b2"):
        farmtask.check_entry(farmtask.make_entry("全场", "07:30", "一场", rows, "edge"), config)


def test_scheduled_monitor_uses_the_batch_start_dates(appdata):
    from tidypptsdd.config import Config, Profile
    from tidypptsdm.datasets import write_example

    from tidyppt_station import cli, settings

    settings.use_own_folder()
    write_example(appdata / "data" / "一场" / "原始数据" / "NonEmptyCSVs" / "1", "nedap")
    Config(profiles=[Profile(name="一场")], active_profile="一场", download_path=str(appdata / "data"),
           groups={"一区": "101"}, schedules=[{"name": "batch1", "profile": "一场", "locations": "一区"}]).save()
    settings.save({**settings.load(), "batch_starts": {"batch1": "2024-05-23"}})
    assert cli.main(["monitor", "--farm", "一场", "--log", "t"]) == 0
    log = (appdata / "appdata" / "tidyppt-station" / "logs" / "t.log").read_text(encoding="utf-8")
    assert "其中 1 台从始测日期算起" in log
    page = next((appdata / "data" / "一场" / "监控结果").glob("*/index.html")).read_text(encoding="utf-8")
    assert "2024-05-23 始测" in page
    settings.save({**settings.load(), "batch_ends": {"batch1": "2024-05-23"}})       # 102 is in no batch
    assert cli.main(["monitor", "--farm", "一场", "--log", "t"]) == 0
    log = (appdata / "appdata" / "tidyppt-station" / "logs" / "t.log").read_text(encoding="utf-8")
    assert "1 台测定站在 2024-05-24 之前已经结测，没有监控：101" in log


@pytest.mark.skipif(not has_display(), reason="no display")
def test_batch_start_dates_in_the_window(appdata, monkeypatch):
    from tkinter import messagebox

    from tidypptsdd import schedule
    from tidypptsdd.config import Config, Profile
    from tidypptsdm.datasets import write_example

    from tidyppt_station import farmtask, gui, settings

    settings.use_own_folder()
    write_example(appdata / "data" / "一场" / "原始数据" / "NonEmptyCSVs" / "101", "nedap")
    task = {"time": "08:37", "browser": "edge", "download_path": ""}
    Config(profiles=[Profile(name="一场", url="http://a", username="a")], active_profile="一场",
           download_path=str(appdata / "data"), groups={"一区": "101"}, schedules=[
               farmtask.make_entry("batch1", "08:37", "一场", [{"profile": "一场", "locations": "一区"}], "edge"),
               {**task, "name": "batch2", "profile": "一场", "locations": "102"},
               {**task, "name": "other", "profile": "二场", "locations": "501"}]).save()
    warned, out = [], {}
    monkeypatch.setattr(messagebox, "showwarning", lambda title, text, **k: warned.append(text))
    monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(Profile, "remembers_password", property(lambda self: True))
    for name in ("schedule_daily", "unschedule"):
        monkeypatch.setattr(schedule, name, lambda *a, **k: None)
    monkeypatch.setattr(schedule, "task_status", lambda: {})

    def starts():
        return settings.load()["batch_starts"]

    def ready(app):
        dialog = app.monitor.edit_starts()
        out["rows"] = list(dialog.vars)
        dialog.vars["batch1"].set("5月23日")
        dialog.save()
        dialog.vars["batch1"].set("2024/5/23")
        dialog.vars["batch2"].set("2024-05-20")
        dialog.ends["batch2"].set("2024-05-19")
        dialog.save()
        dialog.ends["batch2"].set("2024/6/30")
        dialog.save()
        out["ends"] = settings.load()["batch_ends"]
        out["closed"] = not dialog.win.winfo_exists()
        out["text"] = app.monitor.starts_text.get()
        tasks = app.manage_schedules()
        for old, new in (("batch1", "一批"), ("batch2", "二批")):   # a farm task and a task of one site
            tasks.tree.selection_set(old)
            tasks.show()
            tasks.v["name"].set(new)
            tasks.save()
        out["renamed"] = starts()
        tasks.tree.selection_set("二批")
        tasks.delete()
        out["deleted"] = starts()
        tasks.win.destroy()
        app.monitor._work(app.monitor._settings())   # run() does this in the background
        out["log"] = "\n".join(str(line) for line in app.monitor.q.queue)

    gui.run_gui(autoclose_ms=200, on_ready=ready)
    assert out["rows"] == ["batch1", "batch2"]
    assert len(warned) == 2 and "batch1" in warned[0] and "结测日期 2024-05-19 在始测日期 2024-05-20 之前" in warned[1]
    assert out["closed"] and out["text"] == "batch1 2024-05-23 起　batch2 2024-05-20 至 2024-06-30"
    assert out["ends"] == {"batch2": "2024-06-30"} and settings.load()["batch_ends"] == {}
    assert out["renamed"] == {"一批": "2024-05-23", "二批": "2024-05-20"}
    assert out["deleted"] == {"一批": "2024-05-23"}
    assert "其中 1 台从始测日期算起" in out["log"]


def test_task_folder_follows_the_settings():
    from tidyppt_station import settings

    s = {"farms": {"西区": "新场"}}
    now = str(settings.raw_folder("D:/新", "西区", s))
    for old in ("", "D:/旧/一场/原始数据/西区", "D:\\旧\\西区\\原始数据", "D:/旧/一场/原始数据/"):
        assert settings.task_folder(old, "D:/新", "西区", s) == now
    assert settings.task_folder("E:/另选", "D:/新", "西区", s) == "E:/另选"
    assert settings.task_folder("D:/旧/一场/原始数据", "", "西区", s) == "D:/旧/一场/原始数据"


def test_scheduled_run_downloads_to_the_folder_of_now(appdata, monkeypatch):
    from tidypptsdd import cli as sdd_cli
    from tidypptsdd.config import Config, Profile

    from tidyppt_station import cli, runlog, settings

    settings.use_own_folder()
    task = {"name": "w", "time": "07:30", "profile": "西区", "locations": "301", "browser": "edge",
            "download_path": str(appdata / "old" / "西区" / "原始数据")}
    Config(profiles=[Profile(name="西区")], active_profile="西区", download_path=str(appdata / "new"),
           schedules=[task]).save()
    settings.save({**settings.load(), "farms": {"西区": "一场"}, "monitor_after_download": False})
    seen = []
    monkeypatch.setattr(sdd_cli, "main", lambda argv: seen.append(sdd_cli._parser().parse_args(argv).out) or 0)
    argv = ["run", "--log", "w", "--profile", "西区", "--locations", "301"]
    for out in (task["download_path"], str(appdata / "chosen")):
        assert cli.run([*argv, "--out", out]) == 0
    assert seen == [str(appdata / "new" / "一场" / "原始数据" / "西区"), str(appdata / "chosen")]


def test_report_tells_a_missing_download_from_a_stopped_station(appdata):
    import pandas as pd
    from tidypptsdm.datasets import load_example

    from tidyppt_station import settings

    settings.use_own_folder()
    raw = appdata / "data" / "一场" / "原始数据"
    d = load_example("nedap").astype({"location": str})
    day = pd.to_datetime(d["visit_time"]).dt.strftime("%Y-%m-%d")
    for (station, date), g in d[(day >= "2024-05-18") & (day < "2024-05-25")].groupby(["location", day]):
        if (station, date) != ("101", "2024-05-24"):
            _csv(raw / "NonEmptyCSVs" / station / f"location{station}_{date}data_2024-05-25download.csv",
                 g.to_csv(index=False))

    def alert() -> tuple:
        result = settings.monitor_farm(appdata / "data", "一场", ["一场"], settings.load(), print)
        a = result["watch"].alerts
        return tuple(a.loc[a["location"] == "101", ["level", "type"]].iloc[0])

    assert alert() == ("warning", "station_not_downloaded")
    _csv(raw / "EmptyCSVs" / "101" / "location101_2024-05-24data_2024-05-25download.csv", "a,b\n")
    assert alert() == ("danger", "station_down")       # the site was asked and has nothing


@pytest.mark.skipif(not has_display(), reason="no display")
def test_the_folder_links_stay_in_a_narrow_window(appdata, monkeypatch):
    from tidypptsdd.config import Config, Profile
    from tidyppt_station import gui, settings

    names = [f"第{n}测定场东区" for n in "一二三四五"]
    Config(profiles=[Profile(name=n, url="http://a", username="a") for n in names], active_profile=names[0],
           download_path=str(appdata / "data")).save()
    settings.save({**settings.load(), "farms": dict.fromkeys(names, "总场")})
    opened, out = [], {}

    def ready(app):
        def go():
            try:
                app.root.geometry("960x640")
                app.tabs.select(gui.MONITOR)
                app.monitor.show_farm("总场")
                app.root.update()
                out["sites"] = app.monitor.sites_text.get()
                for name, link in app.monitor.folder_links.items():
                    out[name] = link.winfo_width() >= link.winfo_reqwidth() > 1
                    link.event_generate("<Button-1>")
            finally:
                app.root.destroy()
        app.root.after(100, go)

    monkeypatch.setattr(gui.MonitorPanel, "open_dir", staticmethod(lambda path: opened.append(Path(path).name)))
    gui.run_gui(on_ready=ready)
    assert out["原始数据"] and out["监控结果"], out
    assert out["sites"] == "5 个站点，5 个还没下载"
    assert opened == ["原始数据", "监控结果"]


def test_settings_survive_a_damaged_file(appdata):
    from tidyppt_station import settings

    settings.use_own_folder()
    settings.save({**settings.load(), "farms": {"二区": "一场"}, "batch_starts": {"b": "2026-12-01"}})
    file = settings.folder() / "station.json"
    for damaged in (file.read_text(encoding="utf-8")[:40], "", "\0" * 50, "[]"):
        file.write_text(damaged, encoding="utf-8")
        s = settings.load()
        assert s["farms"] == {"二区": "一场"} and s["batch_starts"] == {"b": "2026-12-01"}
    settings.save(s)
    assert settings._read(file)["farms"] == {"二区": "一场"} and not list(file.parent.glob("*.new"))
    file.unlink()           # on purpose: from the beginning
    assert settings.load()["farms"] == {}


def test_only_one_window(appdata, monkeypatch):
    import subprocess
    import sys
    import threading
    import time

    from tidyppt_station import settings, single

    settings.use_own_folder()
    code = "from tidyppt_station import settings, single; settings.use_own_folder(); print(single.first() or single.ask())"
    start = lambda: subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60).stdout.strip()  # noqa: E731
    try:
        assert start() == "True" and single.first() and not single.asked()      # the first one has ended
        shown = []

        def window():
            while not shown:
                if single.asked():
                    shown.append(1)
                time.sleep(0.05)

        thread = threading.Thread(target=window, daemon=True)
        thread.start()
        assert start() == "shown" and shown
        timer = threading.Timer(3, single.release)      # closed while the other one waits
        timer.start()
        assert start() in ("first", "True")
        timer.join()
    finally:
        single.release()


def test_farm_is_monitored_without_a_task_that_failed_all_day(appdata, monkeypatch):
    from tidypptsdd import cli as sdd_cli
    from tidypptsdd.config import Config, Profile

    from tidyppt_station import cli, farmtask, retry, settings

    settings.use_own_folder()
    tasks = [{"name": n, "time": "07:30", "profile": p, "locations": x, "browser": "edge", "download_path": ""}
             for n, p, x in (("早", "一场", "101"), ("晚", "二区", "201-203"))]
    config = Config(profiles=[Profile(name="一场"), Profile(name="二区")], active_profile="一场",
                    download_path=str(appdata / "data"), schedules=tasks)
    config.save()
    settings.save({**settings.load(), "farms": {"二区": "一场"}})
    codes, monitored, again = [], [], []
    monkeypatch.setattr(sdd_cli, "main", lambda argv: codes.pop(0))
    monkeypatch.setattr(retry, "plan", lambda *a: again.pop(0))
    monkeypatch.setattr(settings, "monitor_farm", lambda root, farm, *a, **k: monitored.append(farm))

    def run(name, site, code, more="", tried=0):
        codes.append(code)
        again.append(more)
        extra = ["--retry", str(tried)] if tried else []
        cli.run(["run", "--log", name, "--profile", site, "--locations", "1", *extra])
        again.clear()
        return sdd_cli.log_path(name).read_text(encoding="utf-8")

    run("早", "一场", 0)
    assert "定时任务“晚”" in run("早", "一场", 0) and not monitored
    run("晚", "二区", 2, "08:30")
    assert not monitored                                    # tried again later
    assert "“晚”今天重试后仍然没有下载到（测定站 201-203）" in run("晚", "二区", 2, tried=3)
    assert monitored == ["一场"]
    assert settings.still_waiting("一场", ["一场", "二区"], tasks, settings.load()) == []
    run("早", "一场", 0)                                     # nor does another task wait for it
    assert monitored == ["一场"] * 2
    # 按场定时: no site could be downloaded (no passwords)
    entry = farmtask.make_entry("全场", "07:30", "一场", [{"profile": "一场", "locations": "101"}], "edge")
    config.schedules = [entry]
    config.save()
    for more, count in (("08:30", 2), ("", 3)):
        again.append(more)
        assert cli.run(["run", "--log", "全场", farmtask.FARM_ARG, "全场"]) == 2 and len(monitored) == count


def test_nothing_of_yesterday_is_an_alert(appdata):
    import datetime as dt

    import pandas as pd
    from tidypptsdm.datasets import load_example

    from tidyppt_station import results, settings

    settings.use_own_folder()
    raw = appdata / "data" / "一场" / "原始数据"
    d = load_example("nedap").astype({"location": str})
    at = pd.to_datetime(d["visit_time"])
    at += pd.Timestamp(dt.date.today() - dt.timedelta(days=1)) - at.dt.normalize().max()       # the last day is yesterday
    day, yesterday = at.dt.strftime("%Y-%m-%d"), str(dt.date.today() - dt.timedelta(days=1))
    d["visit_time"] = at.dt.strftime("%Y-%m-%d %H:%M:%S")
    for (station, date), g in d[(day < yesterday) & (at > at.max() - pd.Timedelta(days=9))].groupby(["location", day]):
        _csv(raw / "NonEmptyCSVs" / station / f"location{station}_{date}data_{yesterday}download.csv", g.to_csv(index=False))

    def alert():
        result = settings.monitor_farm(appdata / "data", "一场", ["一场"], settings.load(), print)
        return [row for row in results.of_run(result)["rows"] if yesterday in row[-1]]

    (level, _, who, _, what, why), = alert()
    assert (level, who, what) == ("警告", "101 等 2 台", "数据没下载到") and "补下后重新监控" in why
    for station in ("101", "102"):      # the site was asked and has nothing of both
        _csv(raw / "EmptyCSVs" / station / f"location{station}_{yesterday}data_{dt.date.today()}download.csv", "a,b\n")
    (level, *_, what, _), = alert()
    assert (level, what) == ("严重", "全天没有访问")
