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
    assert "栋号 102 在 一场、西区" in settings.clash_text(clashes)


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
                        lambda root, farm, sites, s, log: seen.update(farm=farm, root=root) or {"report": "r"})
    assert cli.main(["run", "--profile", "西区", "--log", "t"]) == 0
    assert seen["argv"] == ["run", "--profile", "西区", "--log", "t"]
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
        job, _ = app.checked_job()
        out["path"] = job.download_path
        out["layout"] = app.layout_text.get()
        app.tabs.select(gui.MONITOR)
        app.on_tab()
        out["farms"] = app.farm_names()
        out["data"], out["out"] = app.monitor.v_data.get(), app.monitor.v_out.get()

    gui.run_gui(autoclose_ms=300, on_ready=ready)
    assert out["tabs"] == ["系统关注", "数据下载", "数据监控"]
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
                        lambda root, farm, sites, s, log: monitored.append(farm) or {"report": "r"})
    assert cli.main(["run", "--profile", "一区", "--log", "一区"]) == 0
    assert monitored == []
    log = (appdata / "appdata" / "tidyppt-station" / "logs" / "一区.log").read_text(encoding="utf-8")
    assert "还差 定时任务“二区”" in log
    assert cli.main(["run", "--profile", "二区", "--log", "二区"]) == 0
    assert monitored == ["一场"]
