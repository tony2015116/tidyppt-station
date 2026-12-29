"""定时删除系统关注: every task can be closed, also one that is only in Windows."""
import json
import os
import subprocess

import pytest
from conftest import has_display

needs_window = pytest.mark.skipif(not has_display(), reason="no display")


class Windows:
    """The Task Scheduler: the tasks it has, and those it refuses to delete."""

    def __init__(self, monkeypatch, *tasks, locked=()):
        from tidyppt_station import alerttasks

        self.tasks, self.locked = list(tasks), set(locked)
        monkeypatch.setattr(alerttasks, "in_windows", lambda: [
            {"name": n, "folder": f, "profile": n[len(alerttasks.PREFIX):], "minutes": "3", "browser": "edge",
             "paused": False, "next": "2026-12-29 08:00", "last": ""} for f, n in self.tasks])
        monkeypatch.setattr(alerttasks, "remove", self.remove)

    def remove(self, name, folder=None):
        task = (folder or "tidyppt-station", name)
        if task in self.locked:
            raise RuntimeError(f"“{name}”没有关掉")
        if task not in self.tasks:
            return False
        self.tasks.remove(task)
        return True


def start(sites, tasks):
    from tidypptsdd.config import Config, Profile

    from tidyppt_station import settings

    settings.use_own_folder()
    Config(profiles=[Profile(name=s, url="http://a", username="a") for s in sites], active_profile=sites[0],
           alert_schedules=[{"name": f"系统关注-{s}", "minutes": 3, "profile": s, "browser": "edge"} for s in tasks]).save()


def boxes(monkeypatch):
    import tkinter.messagebox as box

    shown = []
    monkeypatch.setattr(box, "askyesno", lambda title, text, **k: shown.append(text) or True)
    monkeypatch.setattr(box, "showwarning", lambda title, text, **k: shown.append(text))
    return shown


def settle(app, dialog, rows):
    """Wait until the answer of Windows is in the list."""
    import time

    end = time.time() + 5
    while len(dialog.tree.get_children()) != rows and time.time() < end:
        app.root.update()
        time.sleep(0.02)
    app.root.update()
    return [dialog.tree.set(r, "站点") for r in dialog.tree.get_children()]


def saved():
    from tidypptsdd.config import Config

    return [s["profile"] for s in Config.load().alert_schedules]


def run(ready):
    """Run the window; what fails in `ready` fails the test."""
    from tidyppt_station import gui

    errors = []

    def safe(app):
        try:
            ready(app)
        except BaseException as error:  # noqa: BLE001
            errors.append(error)

    gui.run_gui(autoclose_ms=200, on_ready=safe)
    if errors:
        raise errors[0]


OWN = "tidyppt-station"


@needs_window
def test_close_each_site_and_several_at_once(appdata, monkeypatch):
    start(["一场", "二场", "三场", "四场"], ["一场", "二场", "三场"])
    windows = Windows(monkeypatch, *[(OWN, f"系统关注-{s}") for s in ("一场", "二场", "三场")])
    boxes(monkeypatch)

    def ready(app):
        panel = app.alerts
        panel.show_site("一场")
        assert "另有 2 个站点开着" in panel.state_label.cget("text")
        assert panel.schedule_off() is None
        assert saved() == ["二场", "三场"] and len(windows.tasks) == 2
        assert "二场、三场" in panel.log_box.get("1.0", "end")
        panel.show_site("四场")                      # no task of its own: the window with all of them opens
        dialog = panel.schedule_off()
        assert sorted(settle(app, dialog, 2)) == ["三场", "二场"]
        dialog.tree.selection_set(dialog.tree.get_children())
        dialog.show()
        assert str(dialog.buttons["保存修改"].cget("state")) == str(dialog.pause_button.cget("state")) == "disabled"
        dialog.delete()
        assert saved() == [] and windows.tasks == []
        assert panel.state_label.cget("text") == "定时删除未开启"
        dialog.win.destroy()

    run(ready)


@needs_window
def test_tasks_only_in_windows_are_listed_and_deleted(appdata, monkeypatch):
    start(["一场"], ["一场"])
    windows = Windows(monkeypatch, (OWN, "系统关注-一场"), (OWN, "系统关注-旧场"), ("tidypptsdd", "系统关注-一场"))
    shown = boxes(monkeypatch)

    def ready(app):
        dialog = app.alerts.manage_tasks()
        assert settle(app, dialog, 3) == ["一场", "旧场", "一场"]
        stray = dialog.tree.get_children()[2]
        assert "旧程序" in dialog.tree.set(stray, "上次结果")
        dialog.tree.selection_set(stray)
        app.root.update()
        assert str(dialog.run_button.cget("state")) == "disabled"
        dialog.delete()
        assert windows.tasks == [(OWN, "系统关注-一场"), (OWN, "系统关注-旧场")] and saved() == ["一场"]
        settle(app, dialog, 2)
        dialog.delete_all()
        assert windows.tasks == [] and saved() == []
        assert "一场、旧场" in shown[-1]
        dialog.win.destroy()

    run(ready)


@needs_window
def test_a_task_that_stays_is_not_forgotten(appdata, monkeypatch):
    start(["一场", "二场"], ["一场", "二场"])
    windows = Windows(monkeypatch, (OWN, "系统关注-一场"), (OWN, "系统关注-二场"), locked=[(OWN, "系统关注-一场")])
    shown = boxes(monkeypatch)

    def ready(app):
        app.alerts.show_site("一场")
        app.alerts.schedule_off()
        assert "没有关掉" in shown[-1] and saved() == ["一场", "二场"]
        dialog = app.alerts.manage_tasks()
        settle(app, dialog, 2)
        dialog.delete_all()
        assert saved() == ["一场"] and windows.tasks == [(OWN, "系统关注-一场")] and "没有关掉" in shown[-1]
        dialog.win.destroy()

    run(ready)


@needs_window
def test_deleting_a_site_closes_its_task(appdata, monkeypatch):
    start(["一场", "二场"], ["一场", "二场"])
    windows = Windows(monkeypatch, (OWN, "系统关注-一场"), (OWN, "系统关注-二场"))
    boxes(monkeypatch)

    def ready(app):
        app.delete_profile()
        assert saved() == ["二场"] and windows.tasks == [(OWN, "系统关注-二场")]

    run(ready)


def test_parse():
    from tidyppt_station import alerttasks

    row = {"name": "系统关注-一场", "folder": "\\tidypptsdd\\", "state": "Disabled", "interval": "PT1H30M",
           "arguments": "alerts --log 系统关注-一场 --profile 一场 --browser chrome", "next": "", "last": None}
    [task] = alerttasks.parse(json.dumps([row, {**row, "name": "每日下载"}]))
    assert (task["folder"], task["profile"], task["minutes"], task["browser"], task["paused"], task["last"]) == \
        ("tidypptsdd", "一场", "90", "chrome", True, "")
    assert alerttasks.parse("") == alerttasks.parse("[]") == []


def test_a_refused_delete_is_an_error(monkeypatch):
    from tidypptsdd import schedule

    from tidyppt_station import alerttasks

    answers = {}
    monkeypatch.setattr(alerttasks.os, "name", "nt")
    monkeypatch.setattr(schedule, "_schtasks", lambda args: subprocess.CompletedProcess(args, *answers[args[0]]))
    answers.update({"/Delete": (1, "", "错误: 拒绝访问。"), "/Query": (1, "", "")})
    with pytest.raises(RuntimeError, match="管理员"):
        alerttasks.remove("系统关注-一场")
    answers["/Delete"] = 1, "", "错误: 系统找不到指定的文件。"
    assert alerttasks.remove("系统关注-一场") is False
    answers["/Query"] = 0, "", ""
    with pytest.raises(RuntimeError, match="没有关掉"):
        alerttasks.remove("系统关注-一场")


@pytest.mark.skipif(os.name != "nt", reason="Windows Task Scheduler")
def test_real_tasks_are_found_and_removed(appdata, monkeypatch):
    from tidypptsdd import schedule

    from tidyppt_station import alerttasks, settings

    settings.use_own_folder()
    monkeypatch.setattr(schedule, "TASK_FOLDER", "tidyppt-station-test")
    monkeypatch.setattr(alerttasks, "OLD_FOLDER", "tidypptsdd-test")
    names = ["系统关注-一场", "系统关注-二 场"]
    try:
        for name in names:
            schedule.schedule_every(name, 90, ["--profile", "x", "--browser", "chrome"], enabled=name != names[0])
        with monkeypatch.context() as m:
            m.setattr(schedule, "TASK_FOLDER", "tidypptsdd-test")
            schedule.schedule_every(names[0], 3, ["--profile", "x", "--browser", "edge"])
        found = {(t["folder"], t["name"]): (t["minutes"], t["browser"], t["paused"]) for t in alerttasks.in_windows()}
        assert found == {("tidyppt-station-test", names[0]): ("90", "chrome", True),
                         ("tidyppt-station-test", names[1]): ("90", "chrome", False),
                         ("tidypptsdd-test", names[0]): ("3", "edge", False)}
        assert alerttasks.remove(names[0], "tidypptsdd-test") and alerttasks.remove(names[0])
        assert alerttasks.remove(names[0]) is False
        assert [t["name"] for t in alerttasks.in_windows()] == [names[1]]
        assert alerttasks.remove(names[1]) and alerttasks.in_windows() == []
    finally:
        for folder in ("tidyppt-station-test", "tidypptsdd-test"):
            for name in names:
                subprocess.run(["schtasks", "/Delete", "/F", "/TN", f"\\{folder}\\{name}"], capture_output=True)
