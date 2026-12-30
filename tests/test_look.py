"""Light and dark, 使用说明 and 清除记录…"""
import datetime as dt
import urllib.error

import pytest

from conftest import has_display

needs_window = pytest.mark.skipif(not has_display(), reason="no display")


@pytest.fixture(autouse=True)
def light_again():
    from tidyppt_station import theme

    yield
    theme.use("light")


def write_alerts(days_back):
    from tidypptsdd import alerts

    now = dt.datetime.now()
    for site in ("一场", "二场"):
        for back in days_back:
            when = now - dt.timedelta(days=back)
            alerts.record([alerts.Alert("1", f"{when:%Y-%m-%d %H:%M}", "101", "输出[1]: 低电流")], site, True)
            alerts.record_run(site, "定时", when, {"seen": 1, "new": 1, "deleted": 1})


def test_clear_only_this_site_and_only_old_records(appdata):
    from tidypptsdd import alerts

    from tidyppt_station import alertlog, settings

    settings.use_own_folder()
    assert alertlog.count("一场") == (0, 0) and alertlog.clear("一场") == (0, 0)     # no files yet
    write_alerts((0, 29, 31, 90))
    assert alertlog.count("一场") == (4, 4)
    assert alertlog.count("一场", 30) == (2, 2)
    assert alertlog.clear("一场", 30) == (2, 2)
    assert alertlog.count("一场") == (2, 2) and alertlog.count("二场") == (4, 4)
    assert alertlog.clear("一场") == (2, 2)
    assert {r["站点"] for r in alerts.read_history()} == {r["站点"] for r in alerts.read_runs()} == {"二场"}
    write_alerts((0,))      # the files are still good to add to
    assert alertlog.count("一场") == (1, 1)
    assert alerts.read_history()[-1]["类型"] == "低电流" or alerts.read_history()[-2]["类型"] == "低电流"


def test_a_file_that_cannot_be_replaced_stays_whole(appdata, monkeypatch):
    from tidypptsdd import alerts

    from tidyppt_station import alertlog, settings

    settings.use_own_folder()
    write_alerts((0, 1))
    before = alerts.history_path().read_bytes()

    def locked(*_):
        raise PermissionError("open in Excel")

    monkeypatch.setattr(alertlog.os, "replace", locked)
    with pytest.raises(OSError):
        alertlog.clear("一场")
    assert alerts.history_path().read_bytes() == before
    assert not list(alerts.history_path().parent.glob("*.new"))


@pytest.mark.parametrize("guide_ok, backup_ok, opened", [
    (True, True, "GUIDE"), (False, True, "BACKUP"), (False, False, "GUIDE")])
def test_guide_or_backup(monkeypatch, guide_ok, backup_ok, opened):
    from tidyppt_station import guide

    seen = []
    monkeypatch.setattr(guide, "answers", lambda url: guide_ok if url == guide.GUIDE else backup_ok)
    monkeypatch.setattr(guide.webbrowser, "open", seen.append)
    guide.open_guide().join(5)
    assert seen == [getattr(guide, opened)]


@pytest.mark.parametrize("error, there", [
    (urllib.error.HTTPError("u", 403, "", {}, None), True), (urllib.error.HTTPError("u", 404, "", {}, None), False),
    (urllib.error.HTTPError("u", 502, "", {}, None), False), (urllib.error.URLError("no network"), False),
    (TimeoutError(), False)])
def test_what_counts_as_an_answer(monkeypatch, error, there):
    from tidyppt_station import guide

    def fail(*_, **__):
        raise error

    monkeypatch.setattr(guide.urllib.request, "urlopen", fail)
    assert guide.answers("https://example.com") is there


def test_both_looks_have_the_same_colours():
    from tidyppt_station import theme

    assert theme.LIGHT.keys() == theme.DARK.keys()
    keys = {*theme.LOG_COLORS.values(), *(k for check in theme.CHECKS.values() for k in check[1:])}
    assert keys <= theme.LIGHT.keys()


def colours(widget, found):
    """Every colour that a tk widget or a tag has of its own."""
    kind = widget.winfo_class()
    if kind in ("Frame", "Canvas", "Text", "Listbox", "Toplevel", "Tk"):
        found.append((str(widget), str(widget.cget("background")).lower()))
    if kind == "Treeview":
        for tag in widget.tk.splitlist(widget.tk.call(widget, "tag", "names")):
            found.append((f"{widget} {tag}", str(widget.tag_configure(tag, "background")).lower()))
    for child in widget.children.values():
        colours(child, found)
    return found


@needs_window
def test_switch_while_open(appdata):
    from tidypptsdd.config import Config, Profile

    from tidyppt_station import gui, settings, theme

    settings.use_own_folder()
    Config(profiles=[Profile(name="一场", url="http://a", username="a")], active_profile="一场",
           groups={"g": "101"}, download_path=str(appdata / "data"), locations="101").save()
    settings.save({**settings.load(), "look": "light"})
    out = {}

    def ready(app):
        app.root.update()
        out["before"] = colours(app.root, [])
        app.toggle_look()
        dialogs = [app.manage_groups().win, app.manage_schedules().win, app.alerts.manage_tasks().win,
                   app.alerts.clear_records().win]
        app.root.update()
        out["dark"] = colours(app.root, [])
        out["saved"], out["link"] = settings.load()["look"], app.look_link.cget("text")
        for dialog in dialogs:
            dialog.destroy()
        app.toggle_look()
        app.root.update()
        out["after"] = colours(app.root, [])

    gui.run_gui(autoclose_ms=300, on_ready=ready)
    light = {c.lower() for c in theme.LIGHT.values()}
    dark = {c.lower() for c in theme.DARK.values()}
    assert out["saved"] == "dark" and out["link"] == "浅色模式"
    assert [c for c in out["dark"] if c[1] and c[1] not in dark] == []
    assert [c for c in out["before"] if c[1] and c[1] not in light] == []
    before, after = dict(out["before"]), dict(out["after"])
    same = before.keys() & after.keys()
    assert len(same) > 40 and {k: after[k] for k in same} == {k: before[k] for k in same}


@needs_window
def test_follows_windows(appdata, monkeypatch):
    from tidyppt_station import gui, theme

    look = ["dark"]
    monkeypatch.setattr(theme, "system_look", lambda: look[0])
    out = []

    def ready(app):
        out.append(theme.is_dark())
        look[0] = "light"
        app.follow_system()
        out.append(theme.is_dark())
        app.look.set("dark")
        app.set_look()
        app.follow_system()
        out.append(theme.is_dark())

    gui.run_gui(autoclose_ms=200, on_ready=ready)
    assert out == [True, False, True]


@needs_window
def test_clear_in_the_window(appdata):
    from tidypptsdd.config import Config, Profile

    from tidyppt_station import alertlog, gui, settings

    settings.use_own_folder()
    Config(profiles=[Profile(name="一场", url="http://a", username="a")], active_profile="一场",
           download_path=str(appdata / "data")).save()
    write_alerts((0, 40))
    out = {}

    def ready(app):
        app.root.update()
        app.alerts.refresh(wait=True)
        out["rows"] = len(app.alerts.day_tree.get_children())
        dialog = app.alerts.clear_records()
        dialog.which.set("old")
        dialog.clear()
        app.alerts.refresh(wait=True)
        out["left"] = len(app.alerts.day_tree.get_children())
        dialog = app.alerts.clear_records()
        dialog.which.set("old")
        dialog.chosen()
        out["nothing"] = str(dialog.button.cget("state"))
        dialog.win.destroy()
        app.alerts.busy = True
        import tkinter.messagebox as box
        shown = []
        old, box.showinfo = box.showinfo, lambda *a, **k: shown.append(a)
        out["busy"] = app.alerts.clear_records(), len(shown)
        box.showinfo = old
        app.alerts.busy = False

    gui.run_gui(autoclose_ms=300, on_ready=ready)
    assert out == {"rows": 2, "left": 1, "nothing": "disabled", "busy": (None, 1)}
    assert alertlog.count("一场") == (1, 1) and alertlog.count("二场") == (2, 2)


def test_rows_that_wait_for_excel_are_counted_and_cleared(appdata, monkeypatch):
    from tidypptsdd import alerts

    from tidyppt_station import alertlog, settings

    settings.use_own_folder()
    path, fields = alerts.history_path(), alerts.HISTORY_FIELDS
    row = ["一场" if name == "站点" else "2026-01-01" if name == "日期" else "x" for name in fields]
    alerts._write_rows(path, fields, [row])
    alerts._write_rows(alerts.waiting_path(path), fields, [row, row])
    write = alerts._write_rows

    def locked(file, *args):
        if file == path:
            raise PermissionError("open in Excel")
        write(file, *args)

    monkeypatch.setattr(alerts, "_write_rows", locked)
    assert alertlog.count("一场") == (3, 0)
    with pytest.raises(OSError):
        alertlog.clear("一场")
    assert alertlog.count("一场") == (3, 0)
    monkeypatch.setattr(alerts, "_write_rows", write)
    assert alertlog.clear("一场") == (3, 0) and alertlog.count("一场") == (0, 0)
    assert not alerts.waiting_path(path).exists()
