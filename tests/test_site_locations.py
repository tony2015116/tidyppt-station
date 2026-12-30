"""测定站 starts empty for each site, a group is offered for its site, and a chosen site is not grey."""

import pytest
from conftest import has_display

needs_window = pytest.mark.skipif(not has_display(), reason="no display")


def config(appdata, sites=("隆鑫场", "蝙蝠山场"), **more):
    from tidypptsdd.config import Config, Profile

    from tidyppt_station import settings

    settings.use_own_folder()
    Config(**{"profiles": [Profile(name=n, url=f"http://192.168.1.{i}", username="a") for i, n in enumerate(sites, 1)],
              "active_profile": sites[0] if sites else "", "download_path": str(appdata / "data"), **more}).save()


def in_window(work):
    """work(app) with the window open; an error in it fails the test."""
    from tidyppt_station import gui

    failed = []

    def ready(app):
        def go():
            try:
                app.root.update()
                work(app)
            except BaseException as error:  # noqa: BLE001
                failed.append(error)
            finally:
                gui.close_window(app.root, app.station)
        app.root.after(50, go)

    gui.run_gui(on_ready=ready)
    if failed:
        raise failed[0]


@needs_window
def test_empty_for_each_site(appdata):
    from tidypptsdd.config import Config

    config(appdata, locations="213-224")

    def work(app):
        typed = app.v["locations"]
        assert typed.get() == ""                # not what was used last
        with pytest.raises(ValueError, match="先选测定站"):
            app.checked_job()
        app.save_choices()
        assert Config.load().locations == "213-224"     # `run` without --locations goes on
        assert str(app.clear_button.cget("state")) == "disabled"
        typed.set("214")
        app.clear_button.invoke()
        assert typed.get() == ""
        typed.set("213")
        app.load_profile("隆鑫场")               # the same site again
        assert app.save_profile(quiet=True) and typed.get() == "213"
        app.load_profile("蝙蝠山场")
        assert typed.get() == ""
        typed.set("101")
        app.load_profile("隆鑫场")
        assert typed.get() == ""
        typed.set("213")
        app.v["profile"].set("新场")             # another name over this one's makes a new site
        assert app.save_profile(quiet=True) and typed.get() == ""
        app.new_profile()
        app.v["profile"].set("东场")
        typed.set("9")                          # typed before the site is saved: it is for that one
        assert app.save_profile(quiet=True) and typed.get() == "9"

    in_window(work)


TASK = {"time": "07:30", "browser": "edge", "download_path": ""}


@needs_window
def test_groups_of_a_site(appdata, monkeypatch):
    from tkinter import messagebox

    from tidypptsdd.config import Config

    from tidyppt_station import settings

    tasks = [{**TASK, "name": "早", "profile": "蝙蝠山场", "locations": "一区"},
             {**TASK, "name": "晚", "profile": "蝙蝠山场", "locations": "2栋"}]
    config(appdata, groups={"一区": "101-103", "2栋": "213-224"}, schedules=tasks)
    settings.save({**settings.load(), "group_sites": {"2栋": "隆鑫场"}})       # as 0.3.19 wrote it
    asked, warned, answer = [], [], [True]
    monkeypatch.setattr(messagebox, "askyesno", lambda title, text, **k: asked.append(text) or answer[0])
    monkeypatch.setattr(messagebox, "showwarning", lambda title, text, **k: warned.append(text))

    def work(app):
        def fill_in(name, site, spec):
            dialog.name.set(name)
            dialog.owner.set(site)
            dialog.spec.delete("1.0", "end")
            dialog.spec.insert("1.0", spec)
            dialog.save()

        def listed():
            return list(dialog.listbox.get(0, "end"))

        shown = lambda: list(app.group_buttons)     # noqa: E731
        assert shown() == ["2栋", "一区"]
        dialog = app.manage_groups()
        assert listed() == ["隆鑫场 · 2栋", "所有站点 · 一区"]
        assert (dialog.name.get(), dialog.owner.get()) == ("2栋", "隆鑫场") and "12 台" in dialog.summary.get()
        app.load_profile("蝙蝠山场")
        assert shown() == ["一区"]
        dialog.new()
        assert dialog.owner.get() == "蝙蝠山场"
        fill_in("2栋", "蝙蝠山场", "没有的")          # refused: nothing is changed
        assert "不认识" in warned.pop() and len(listed()) == 2
        fill_in("2栋", "蝙蝠山场", "201 202")         # the same name at the other site
        assert listed() == ["隆鑫场 · 2栋", "蝙蝠山场 · 2栋", "所有站点 · 一区"] and shown() == ["2栋", "一区"]
        app.toggle_group("2栋")
        assert "2 台" in app.v["stations"].get()
        app.v["username"].set("a")
        app.v["password"].set("pw")
        assert app.checked_job()[1] == 2
        app.load_profile("隆鑫场")
        app.toggle_group("2栋")
        app.v["password"].set("pw")
        assert "12 台" in app.v["stations"].get() and app.checked_job()[1] == 12
        dialog.new()
        fill_in("2栋", "蝙蝠山场", "999")             # it has one already
        assert "已经有分组" in warned.pop()
        assert app.station["site_groups"] == {"隆鑫场": {"2栋": "213-224"}, "蝙蝠山场": {"2栋": "201 202"}}
        # 所有定时任务: the group of the site that is chosen there
        d = app.manage_schedules()
        d.tree.selection_set("晚")
        app.root.update()
        assert list(d.locations_box.cget("values")) == ["2栋", "一区"] and "2 台" in d.stations.get()
        d.v["profile"].set("隆鑫场")
        assert "12 台" in d.stations.get()
        # a task that could not run any more: asked first
        dialog.select(("", "一区"))
        asked.clear()
        answer[0] = False
        dialog.delete()
        assert len(asked) == 1 and len(listed()) == 3
        monkeypatch.setattr(messagebox, "askyesno", lambda title, text, **k: asked.append(text) or title == "删除分组")
        dialog.delete()
        assert "“早”" in asked[-1] and len(listed()) == 3
        monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: True)
        dialog.select(("蝙蝠山场", "2栋"))
        fill_in("3栋", "所有站点", "301")             # another name and for all sites
        assert listed() == ["隆鑫场 · 2栋", "所有站点 · 3栋", "所有站点 · 一区"]
        app.delete_profile()                        # 隆鑫场: its groups are offered everywhere
        assert app.v["profile"].get() == "蝙蝠山场" and shown() == ["2栋", "3栋", "一区"]

    in_window(work)
    assert Config.load().schedules == tasks
    assert Config.load().groups == {"3栋": "301", "一区": "101-103"}


def test_a_group_means_that_of_the_site(appdata, monkeypatch):
    """Everywhere where a daily task's groups become stations."""
    from tidypptsdd.config import Config, Profile

    from tidyppt_station import batches, datadays, export, farmtask, fill, groups, runlog, runstats, settings

    rows = [{"profile": "一区", "batch": "2栋", "locations": "2栋"}, {"profile": "二区", "batch": "二区2栋", "locations": "全部"}]
    config(appdata, sites=("一区", "二区", "三区"), groups={"2栋": "201-203", "全部": "2栋 9"},
           schedules=[farmtask.make_entry("全场", "07:30", "场", rows, "edge"),
                      {**TASK, "name": "三", "profile": "三区", "locations": "2栋"}])
    s = {**settings.load(), "farms": {"一区": "场", "二区": "场"}, "group_sites": {"2栋": "一区"},
         "batch_starts": {"全场/2栋": "2026-01-01", "全场/二区2栋": "2026-01-05"}}
    settings.save(s)
    c = Config.load()
    one, all_of_one = ["201", "202", "203"], ["201", "202", "203", "9"]
    assert groups.for_site("三区", c, s)["2栋"] == "201 202 203"            # the only one there is
    assert groups.offered("三区", c, s) == ["全部"]
    s["site_groups"] = {"二区": {"2栋": "213 214"}}
    settings.save(s)
    two = ["213", "214", "9"]
    assert "2栋" not in groups.for_site("三区", c, s) and groups.unreadable(c, s) == {"三"}     # which one?
    assert batches.stations_of("2栋", "场", c, s) == one and batches.stations_of("二区2栋", "场", c, s) == two
    dates, problems = batches.station_dates("场", c, s)
    assert not problems and dates["201"] == [("2026-01-01", None)] and dates["213"] == [("2026-01-05", None)]
    assert [b.stations for b in export.farm_batches("场", c, s)[0]] == [one, two]
    assert runlog.tasks_now(c, s)[0]["sites"] == {"一区": one, "二区": two}
    assert set(fill.Rule("一区", c, s).periods) == set(one) and set(fill.Rule("二区", c, s).periods) == set(two)
    assert set(datadays._expected("场", c, s, runstats._Files("", s))) == {
        *(("一区", x) for x in one), *(("二区", x) for x in two)}
    monkeypatch.setattr(Profile, "remembers_password", property(lambda self: True))
    farmtask.check_entry(c.schedule("全场"), c)
    assert groups.stations("2栋", ["一区", "二区"], c, s) == one + two[:2]
    assert groups.stations("全部", ["一区"], c, s) == all_of_one
    for site, stations in (("一区", one), ("二区", two[:2])):               # what is downloaded
        c.active_profile, c.locations = site, "2栋"
        job = c.job("2026-01-01", "2026-01-01")
        assert runlog.expand(job.locations, job.groups) == stations


def test_the_command_line_and_a_farm_task(appdata, monkeypatch):
    """What tidypptsdd downloads, started as Windows starts the daily tasks."""
    from tidypptsdd import cli as sdd_cli
    from tidypptsdd.config import Profile
    from tidypptsdd.downloader import parse_locations

    from tidyppt_station import cli, farmtask, settings

    config(appdata, sites=("一区", "二区"), schedules=[farmtask.make_entry("全场", "07:30", "一区", [
        {"profile": "一区", "batch": "a", "locations": "2栋"}, {"profile": "二区", "batch": "b", "locations": "2栋"}], "edge")])
    settings.save({**settings.load(), "farms": {"二区": "一区"}, "monitor_after_download": False,
                   "site_groups": {"一区": {"2栋": "201"}, "二区": {"2栋": "213"}}})
    monkeypatch.setattr(Profile, "password", lambda self: "pw")
    got = []
    run = lambda job, log, stop=None: got.append((job.url, parse_locations(job.locations, job.groups))) or (1, 0, [])  # noqa: E731
    monkeypatch.setattr(sdd_cli, "run_download", run)
    monkeypatch.setattr("tidypptsdd.downloader.run_download", run)
    monkeypatch.setattr(settings, "_done", False)       # a new process
    assert cli.main(["run", "--profile", "二区", "--locations", "2栋", "--start", "2026-01-01"]) == 0
    assert got == [("http://192.168.1.2", ["213"])]
    got.clear()
    assert cli.main(["run", "--farm-task", "全场", "--start", "2026-01-01"]) == 0
    assert got == [("http://192.168.1.1", ["201"]), ("http://192.168.1.2", ["213"])]


@needs_window
def test_batches_of_the_same_group_name(appdata):
    """按场定时: 2栋 of both sites are two batches, unless they are given the same name."""
    from tidyppt_station import farmtask

    config(appdata)

    def work(app):
        rows = farmtask.SiteRows(app, app.root)
        rows.set([{"profile": "隆鑫场"}, {"profile": "蝙蝠山场"}])
        for row in rows.rows:
            row["var"].set("2栋")
        assert [r["batch"] for r in rows.get()] == ["2栋", "蝙蝠山场2栋"]
        saved = [{"profile": site, "batch": "2栋", "locations": "2栋"} for site in ("隆鑫场", "蝙蝠山场")]
        rows.set(saved)
        assert rows.get() == saved

    in_window(work)


@needs_window
def test_fill_puts_back_what_was_typed(appdata, monkeypatch):
    from tidypptsdd import gui as sdd_gui
    from tidypptsdd.config import Config

    config(appdata, active_profile="蝙蝠山场", locations="101")
    monkeypatch.setattr(sdd_gui, "run_download", lambda job, log, stop=None: (1, 0, []))

    def fill(app, typed):
        ran, start = [], sdd_gui.App.start
        app.v["locations"].set(typed)
        app.auto_monitor.set(False)

        def seen(self):
            self.v["password"].set("pw")
            ran.append((self.v["profile"].get(), self.v["locations"].get()))
            start(self)
        monkeypatch.setattr(sdd_gui.App, "start", seen)
        app.fill([("隆鑫场", "213", "2024-02-01"), ("蝙蝠山场", "102", "2024-02-02")])
        waited = app.tk.BooleanVar(app.root)
        for _ in range(100):
            app.root.after(50, lambda: waited.set(True))
            app.root.wait_variable(waited)
            if app.before_fill is None:
                break
        monkeypatch.setattr(sdd_gui.App, "start", start)
        assert ran == [("隆鑫场", "213"), ("蝙蝠山场", "102")]
        assert (app.v["profile"].get(), app.v["locations"].get()) == ("蝙蝠山场", typed)
        saved = Config.load()
        assert (saved.active_profile, saved.locations) == ("蝙蝠山场", typed or "101")

    def work(app):
        fill(app, "")
        fill(app, "101 102")

    in_window(work)


@needs_window
def test_a_chosen_site_is_not_grey(appdata):
    """Tk selects the text of a list after a choice; it must look like the page, light and dark."""
    from tidyppt_station import theme

    config(appdata)

    def work(app):
        style = app.ttk.Style(app.root)
        for _ in range(2):
            for state in (["readonly"], ["readonly", "focus"]):
                assert style.lookup("TCombobox", "selectbackground", state) == theme.C["page"]
                assert style.lookup("TCombobox", "selectforeground", state) == theme.C["text"]
            assert style.lookup("TCombobox", "selectbackground", ["focus"]) == theme.C["select"]     # to type in
            app.toggle_look()

    in_window(work)
