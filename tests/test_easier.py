"""Results on the 数据监控 tab, the calendar, badges, messages of Windows, large screens and small comforts."""
import datetime as dt
import os
import subprocess
import sys
import warnings
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from conftest import has_display

needs_window = pytest.mark.skipif(not has_display(), reason="no display")
TODAY = dt.date.today()


def day(back: int) -> str:
    return (TODAY - dt.timedelta(days=back)).isoformat()


def one_farm(appdata, **config):
    from tidypptsdd.config import Config, Profile

    from tidyppt_station import settings

    settings.use_own_folder()
    Config(profiles=[Profile(name="一场", url="http://a", username="a")], active_profile="一场",
           download_path=str(appdata / "data"), **config).save()


def example(appdata, trouble: bool = True):
    """The example of tidypptsdm; with trouble one pig does not come on the last complete day."""
    from tidypptsdm.datasets import write_example

    from tidyppt_station import settings

    folder = appdata / "data" / "一场" / settings.RAW / "NonEmptyCSVs" / "101"
    write_example(folder, "nedap")
    if trouble:
        file = next(folder.iterdir())
        head, *rows = file.read_text(encoding="utf-8").splitlines()
        last = sorted({row.split(",")[4][:10] for row in rows})[-2]
        pig = next(row.split(",")[2] for row in rows if last in row and row.split(",")[2])
        keep = [row for row in rows if not (row.split(",")[2] == pig and row.split(",")[4] >= last)]
        file.write_text("\n".join([head, *keep]) + "\n", encoding="utf-8")


def pages(app):
    """Let the window do what waits, also what a thread answers."""
    import time

    for _ in range(20):
        app.root.update()
        time.sleep(0.02)


# ---------------------------------------------------------------- the results of a monitor

def test_a_monitor_leaves_its_results_and_a_task_tells_of_severe_ones(appdata, monkeypatch):
    from tidyppt_station import cli, notify, results

    one_farm(appdata)
    example(appdata)
    told = []
    monkeypatch.setattr(notify, "show", lambda title, lines, link="": told.append((title, lines, link)) or "")
    assert cli.main(["monitor", "--farm", "一场", "--log", "t"]) == 0
    found = results.load("一场")
    assert found["rows"][0][0] == "严重" and found["rows"][0][4] == "没有访问"
    assert found["stations"] == 2 and found["pigs"] > 10 and 1 < found["feed"] < 6 and Path(found["report"]).exists()
    assert not told                     # by hand: whoever typed it reads the lines
    assert cli._monitor("一场", None, None, "t", append=True, how="自动") == 0
    (title, lines, link), = told
    assert "一场" in title and "严重" in title and "没有访问" in lines[0] and link.startswith("file:")


def test_no_message_without_severe_alerts_or_when_it_is_off(appdata, monkeypatch):
    from tidyppt_station import cli, notify, settings

    one_farm(appdata)
    example(appdata, trouble=False)
    monkeypatch.setattr(notify, "show", lambda *a, **k: pytest.fail("told"))
    assert notify.monitor_alerts("一场", {"rows": [["警告", "新", "1", "", "x", "y"]]}) is None
    assert cli._monitor("一场", None, None, "t", append=True, how="自动") == 0
    settings.save({**settings.load(), "notify": False})
    example(appdata)
    assert cli._monitor("一场", None, None, "t", append=True, how="自动") == 0


@needs_window
def test_the_results_are_shown_also_those_of_a_task(appdata):
    from tidyppt_station import cli, gui

    one_farm(appdata)
    example(appdata)
    out = {}

    def before(app):
        view = app.monitor.results
        app.tabs.select(gui.MONITOR)
        out["empty"] = view.numbers["bad"][0].get(), str(app.monitor.b_report.cget("state"))

    def after(app):
        app.tabs.select(gui.MONITOR)
        view = app.monitor.results
        out["first"] = view.tree.set(view.tree.get_children()[0], "级别")
        out["bad"] = view.numbers["bad"][0].get()
        out["button"], out["when"] = str(app.monitor.b_report.cget("state")), app.monitor.when.get()

    gui.run_gui(autoclose_ms=100, on_ready=before)
    assert cli.main(["monitor", "--farm", "一场", "--log", "t"]) == 0
    gui.run_gui(autoclose_ms=100, on_ready=after)
    assert out["empty"] == ("–", "disabled")
    assert out["first"] == "严重" and int(out["bad"]) >= 1 and out["button"] == "normal" and "的数据" in out["when"]


# ---------------------------------------------------------------- messages of Windows

def test_the_text_of_a_message_is_never_read_as_xml():
    from tidyppt_station import notify

    xml = ET.fromstring(notify.toast_xml('一场 <&"', ["a'b", "c", "too much"], 'file:///D:/a"b.html'))
    assert [t.text for t in xml.iter("text")] == ['一场 <&"', "a'b", "c"]
    assert xml.get("launch") == 'file:///D:/a"b.html' and xml.get("activationType") == "protocol"


def test_what_a_failed_download_says():
    from tidyppt_station import notify

    files = {f"一场|{s}|2026-12-29": ["fail", "网站响应超时"] for s in range(101, 108)}
    title, (first, second) = notify.download_failed("一场早", {"files": {**files, "一场|99|2026-12-29": ["ok", ""]}}, 3)
    assert title.endswith("一场早") and "重试 3 次后" in first and "等 7 台" in first and "99" not in first
    assert "网站响应超时" in first and "补下" in second


@pytest.mark.parametrize("again, told", [("08:31", 0), ("", 1)])
def test_a_message_only_when_there_is_no_other_try(appdata, monkeypatch, again, told):
    from tidypptsdd import cli as sdd_cli

    from tidyppt_station import cli, notify

    one_farm(appdata, schedules=[{"name": "早", "time": "07:30", "profile": "一场", "locations": "101"}])
    seen = []
    monkeypatch.setattr(notify, "show", lambda *a, **k: seen.append(a) or "")
    monkeypatch.setattr(sdd_cli, "main", lambda argv: 1)
    monkeypatch.setattr(cli, "_retry", lambda *a: again)
    assert cli.run(["run", "--profile", "一场", "--locations", "101", "--log", "早", "--no-monitor"]) == 1
    assert len(seen) == told


@pytest.mark.skipif(os.name != "nt", reason="Windows only")
def test_windows_takes_the_message(appdata):
    from tidyppt_station import notify

    problem = notify.show("tidyppt-station 测试", ["第一行 <&>", "第二行"])
    warnings.warn(f"notification: {problem or 'taken'}", stacklevel=1)      # to be read in the log
    assert "LoadXml" not in problem and "ParserError" not in problem and "Cannot find type" not in problem


# ---------------------------------------------------------------- what is true of today

def test_old_days_are_not_the_download_of_today(appdata):
    from tidyppt_station import settings

    assert settings.covers_yesterday(day(1)) and settings.covers_yesterday(day(0))
    assert not settings.covers_yesterday(day(2)) and not settings.covers_yesterday("")


def test_old_days_are_monitored_too_but_not_shown_as_today(appdata, monkeypatch):
    from tidypptsdd import cli as sdd_cli

    from tidyppt_station import cli, settings

    one_farm(appdata)
    ran = []
    monkeypatch.setattr(sdd_cli, "main", lambda argv: 0)
    monkeypatch.setattr(settings, "monitor_farm", lambda root, farm, *a, **k: ran.append(farm))
    cli.run(["run", "--profile", "一场", "--locations", "101", "--start", "2024-02-18", "--log", "x"])
    assert ran == ["一场"] and not settings.downloaded_today("site", "一场")
    assert settings.still_waiting("一场", ["一场", "西区"], [], {"farms": {"西区": "一场"}}, got=["一场"]) == ["站点“西区”"]


@needs_window
def test_the_window_stays_open_over_midnight(appdata, monkeypatch):
    from tidyppt_station import gui, settings

    one_farm(appdata)
    out = {}

    def ready(app):
        dates = lambda: (app.v["date_start"].get(), app.v["date_end"].get())  # noqa: E731
        old = TODAY - dt.timedelta(days=1)
        for name, (back, span) in {"yesterday": (1, 1), "week": (1, 7)}.items():
            for var, value in zip(("date_start", "date_end"), app.quick_range(back, span, old)):
                app.v[var].set(value)
            app.today = old
            app.start_button.configure(state="disabled")
            app.new_day()
            out[name, "busy"] = dates()
            app.start_button.configure(state="normal")
            app.new_day()
            out[name] = dates()
        app.v["date_start"].set("2026-01-05")
        app.today = old
        app.new_day()
        out["typed"] = dates()[0]
        app.auto_monitor.set(False)
        app.downloading_last = day(5)
        app.after_download("一场")
        out["old days"] = settings.downloaded_today("site", "一场")
        app.downloading_last = day(1)
        app.after_download("一场")
        out["new"] = settings.downloaded_today("site", "一场")

    gui.run_gui(autoclose_ms=100, on_ready=ready)
    assert out["yesterday", "busy"] == (day(2), day(2)) and out["yesterday"] == (day(1), day(1))
    assert out["week"] == (day(7), day(1)) and out["typed"] == "2026-01-05"
    assert out["old days"] is False and out["new"] is True


def test_a_paused_task_says_30_days(appdata):
    from tidypptsdd import gui as sdd_gui

    from tidyppt_station import settings

    settings.use_own_folder()
    text = sdd_gui.ScheduleDialog.paused_text(None, {"paused": day(2)})
    assert "30 天" in text and " 7 天" not in text


# ---------------------------------------------------------------- badges, calendar, tables

@needs_window
def test_badges_and_a_long_history(appdata, monkeypatch):
    from tidypptsdd import alerts

    from tidyppt_station import alertlog, gui

    one_farm(appdata)
    now = dt.datetime.now()
    alerts.record([alerts.Alert("1", f"{now - dt.timedelta(minutes=5 * i):%Y-%m-%d %H:%M}", "205", "输出[1]: 低电流")
                   for i in range(4)], "一场", True)
    monkeypatch.setattr(alertlog, "SHOWN", 3)
    out = {}

    def ready(app):
        pages(app)
        out["badge"] = app.nav.badges[gui.ALERTS][0]
        out["rows"], out["title"] = len(app.alerts.recent_tree.get_children()), app.alerts.tabs.tab(3, "text")
        out["warning"] = app.alerts.warning.get()
        app.nav.badge(gui.ALERTS)
        out["gone"] = gui.ALERTS in app.nav.badges

    gui.run_gui(autoclose_ms=100, on_ready=ready)
    assert out["badge"] == "!" and out["rows"] == 3 and out["title"] == "最近 3 条" and "205 4 次" in out["warning"]
    assert out["gone"] is False


@needs_window
def test_calendar(appdata):
    from tidyppt_station import datepick, gui

    one_farm(appdata)
    out = {}

    def ready(app):
        app.tabs.select(gui.DOWNLOAD)
        app.root.update()
        app.stats.missing_days = {"一场": {"2026-12-08"}}
        app.v["date_start"].set("2026-12-10")
        app.v["date_end"].set("2026-12-10")
        field = app.date_fields["date_start"]
        shown = datepick.Calendar(field.entry, app.v["date_start"], app.missing_days, None, "",
                                  lambda: app.keep_order("date_start"))
        out["title"] = shown.title.cget("text")
        out["red"] = {d.day for d, label in shown.days.items() if str(label.cget("fg")) == gui.theme.C["bad"]}
        shown.turn(1)
        out["next"] = shown.title.cget("text")
        shown.pick("2027-01-04")
        out["picked"] = app.v["date_start"].get(), app.v["date_end"].get(), bool(shown.win.winfo_exists())

    gui.run_gui(autoclose_ms=100, on_ready=ready)
    assert out == {"title": "2026 年 12 月", "red": {8}, "next": "2027 年 1 月",
                   "picked": ("2027-01-04", "2027-01-04", False)}


@needs_window
def test_sort_by_a_heading():
    import tkinter as tk
    from tkinter import ttk

    from tidyppt_station import theme

    root = tk.Tk()
    tree = ttk.Treeview(root, columns=("级别", "天", "站"), show="headings")
    for name in tree["columns"]:
        tree.heading(name, text=name)
    for row in (("警告", "持续 10 天", "9"), ("严重", "新", "101"), ("待确认", "", "21"), ("警告", "持续 2 天", "102")):
        tree.insert("", "end", values=row)
    sorter = theme.Sorter(tree, {"级别": ["严重", "警告", "待确认"]})
    column = lambda name: [str(tree.set(i, name)) for i in tree.get_children()]  # noqa: E731
    sorter.click("级别")
    assert column("级别") == ["严重", "警告", "警告", "待确认"] and tree.heading("级别", "text") == "级别 ▲"
    sorter.click("天")
    assert column("天") == ["新", "持续 2 天", "持续 10 天", ""]
    sorter.click("天")
    assert column("天") == ["持续 10 天", "持续 2 天", "新", ""] and tree.heading("级别", "text") == "级别"
    sorter.click("站")
    assert column("站") == ["9", "21", "101", "102"]
    root.destroy()


# ---------------------------------------------------------------- small comforts

@needs_window
def test_no_box_after_a_good_download_and_a_row_opens_its_file(appdata, monkeypatch):
    from tkinter import messagebox

    from tidypptsdd import gui as sdd_gui

    from tidyppt_station import gui

    one_farm(appdata)
    boxes, opened, out = [], [], {}
    for name in ("showinfo", "showwarning"):
        monkeypatch.setattr(messagebox, name, lambda *a, _n=name, **k: boxes.append((_n, a[0])))
    monkeypatch.setattr(sdd_gui, "open_path", opened.append)
    file = appdata / "data" / "一场" / "原始数据" / "NonEmptyCSVs" / "101" / "a.csv"
    file.parent.mkdir(parents=True)
    file.write_text("a", encoding="utf-8")

    def ready(app):
        app.auto_monitor.set(False)
        app.tabs.select(gui.DOWNLOAD)
        app.downloading_site, app.downloading_last = "一场", day(1)
        app.messages.put(("plan", [(day(1), "101"), (day(1), "102")]))
        app.messages.put(("log", f"✓ 测定站 101，{day(1)}：有数据 → {Path('NonEmptyCSVs') / '101' / 'a.csv'}"))
        app.messages.put(("done", ("下载完成", "有数据 1 个，无数据 0 个，失败 0 个。", True)))
        app.pump()
        out["status"] = app.v["status"].get()
        app.root.update()
        for item in app.table.tree.get_children():
            _, y, _, height = app.table.tree.bbox(item)
            app.table.open_row(type("E", (), {"y": y + height // 2}))
        app.messages.put(("done", ("部分下载失败", "失败 1 个。", False)))
        app.pump()

    gui.run_gui(autoclose_ms=100, on_ready=ready)
    assert out["status"].startswith("✓ 下载完成") and opened == [file]
    assert boxes == [("showwarning", "部分下载失败")]


@needs_window
def test_the_window_opens_as_it_was_closed(appdata):
    from tidyppt_station import gui, settings

    one_farm(appdata)
    out = []

    def closing(app):
        app.root.geometry("1000x660+30+40")
        app.root.update()
        app.root.after(50, lambda: gui.close_window(app.root, app.station))

    def look(app):
        app.root.update()
        out.append((app.root.winfo_width(), app.root.winfo_height()))

    gui.run_gui(on_ready=closing)
    assert settings.load()["window"]["size"] == [1000, 660]
    gui.run_gui(autoclose_ms=50, on_ready=look)
    s = settings.load()
    settings.save({**s, "window": {"size": [1000, 660], "at": [90000, 90000]}})     # that screen is gone
    gui.run_gui(autoclose_ms=50, on_ready=look)
    settings.save({**s, "window": {"size": "x"}})
    gui.run_gui(autoclose_ms=50, on_ready=look)
    assert out[:2] == [(1000, 660)] * 2 and out[2][0] >= 960


# ---------------------------------------------------------------- large screens

def test_distances_on_a_large_screen(monkeypatch):
    from tidyppt_station import scale

    options = {"padx": (8, 0), "width": 12, "wraplength": "300", "text": "a"}
    assert scale._fix(options) is options       # nothing changes at 100 %
    monkeypatch.setattr(scale, "S", 1.75)
    assert scale._fix(options) == {"padx": (14, 0), "width": 12, "wraplength": "300", "text": "a"}
    assert scale._fix({"height": 2, "width": 4}, box=True) == {"height": 4, "width": 7}
    assert scale.px(1) == 1 and scale.px(26) == 46


@pytest.mark.skipif(not sys.platform.startswith("linux") or not has_display(), reason="needs a window larger than the screen")
@pytest.mark.parametrize("size", [1.25, 1.75])
def test_every_page_fits_on_a_large_screen(appdata, size):
    """In a process of its own, because scale.install() stays."""
    one_farm(appdata)
    code = f"""
import tkinter as tk
make = tk.Tk.__init__
def init(self, *a, **k):
    make(self, *a, **k)
    self.tk.call("tk", "scaling", {size} * 96 / 72)
tk.Tk.__init__ = init
from tidyppt_station import gui, scale
def look(app):
    root = app.root
    assert scale.S == {size}
    width, height = round(960 * scale.S), round(640 * scale.S)
    root.tk.call("wm", "geometry", ".", f"{{width}}x{{height}}")
    for page in range(5):
        app.tabs.select(page)
        root.update()
        todo = [app.tabs.nametowidget(app.tabs.select())]
        while todo:
            w = todo.pop()
            todo += w.winfo_children()
            if w.winfo_class() == "TButton" and w.winfo_ismapped():
                right = w.winfo_rootx() - root.winfo_rootx() + w.winfo_reqwidth()
                bottom = w.winfo_rooty() - root.winfo_rooty() + w.winfo_reqheight()
                if right > width or bottom > height:
                    print("OUTSIDE", page, w.cget("text"), right, bottom)
    print("LOOKED")
gui.run_gui(autoclose_ms=100, on_ready=look)
"""
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert "LOOKED" in done.stdout and "OUTSIDE" not in done.stdout, done.stdout + done.stderr[-2000:]
