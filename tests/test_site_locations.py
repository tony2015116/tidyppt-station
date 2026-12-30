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


@needs_window
def test_groups_of_a_site(appdata, monkeypatch):
    from tkinter import messagebox

    from tidypptsdd.config import Config

    from tidyppt_station import settings

    task = {"name": "早", "time": "07:30", "profile": "蝙蝠山场", "locations": "一区", "browser": "edge", "download_path": ""}
    config(appdata, groups={"一区": "101-103", "二区": "213-224"}, schedules=[task])
    monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(messagebox, "showwarning", lambda *a, **k: None)

    def work(app):
        shown = lambda: list(app.group_buttons)     # noqa: E731
        assert shown() == ["一区", "二区"]           # those of before: everywhere
        dialog = app.manage_groups()
        dialog.select("二区")
        assert dialog.owner.get() == "所有站点"
        dialog.owner.set("隆鑫场")
        dialog.save()
        assert dialog.owner.get() == "隆鑫场" and shown() == ["一区", "二区"]
        app.load_profile("蝙蝠山场")
        assert shown() == ["一区"]
        dialog.new()
        assert dialog.owner.get() == "蝙蝠山场"
        dialog.name.set("三区")
        dialog.spec.insert("1.0", "没有的")          # refused: nothing is kept
        dialog.save()
        assert app.station["group_sites"] == {"二区": "隆鑫场"} and shown() == ["一区"]
        dialog.spec.delete("1.0", "end")
        dialog.spec.insert("1.0", "301")
        dialog.save()
        assert shown() == ["一区", "三区"]
        dialog.name.set("四区")                      # another name
        dialog.save()
        assert app.station["group_sites"] == {"二区": "隆鑫场", "四区": "蝙蝠山场"}
        app.load_profile("隆鑫场")
        assert shown() == ["一区", "二区"]
        # 所有定时任务 offers those of the task's site; a group of another site still works in a task
        tasks = app.manage_schedules()
        tasks.tree.selection_set("早")
        app.root.update()
        assert list(tasks.locations_box.cget("values")) == ["一区", "四区"]
        tasks.v["locations"].set("二区")
        assert "12 台" in tasks.stations.get()
        dialog.select("四区")
        dialog.delete()
        assert app.station["group_sites"] == {"二区": "隆鑫场"}
        app.delete_profile()                        # its groups are offered everywhere again
        assert app.v["profile"].get() == "蝙蝠山场" and shown() == ["一区", "二区"]

    in_window(work)
    assert settings.load()["group_sites"] == {"二区": "隆鑫场"}
    assert Config.load().schedules == [task]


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
