"""导出合并数据… on the page 数据监控."""

import pandas as pd
import pytest

from conftest import has_display


@pytest.fixture
def farm(appdata, monkeypatch):
    """一场 with 101 in batch1, 102 in batch2 and a station in no batch, as the downloads leave them."""
    from tidypptsdd import schedule
    from tidypptsdd.config import Config, Profile
    from tidypptsdm.datasets import load_example

    from tidyppt_station import farmtask, settings

    settings.use_own_folder()
    monkeypatch.setattr(schedule, "task_status", lambda: {})
    raw = load_example("nedap").astype({"location": str})
    raw = pd.concat([raw, raw[raw["location"] == "102"].assign(location="201", responder="77")])
    for station, g in raw.groupby("location"):
        folder = appdata / "data" / "一场" / "原始数据" / "NonEmptyCSVs" / station
        folder.mkdir(parents=True)
        g.to_csv(folder / f"location{station}_a.csv", index=False)
    Config(profiles=[Profile(name="一场", url="http://a", username="a")], active_profile="一场",
           download_path=str(appdata / "data"), groups={"一区": "101"}, schedules=[
               farmtask.make_entry("batch1", "08:37", "一场", [{"profile": "一场", "locations": "一区"}], "edge"),
               farmtask.make_entry("batch2", "08:47", "一场", [{"profile": "一场", "locations": "102"}], "edge")]).save()
    settings.save({**settings.load(), "batch_starts": {"batch1": "2024-03-01"}})
    return appdata / "data" / "一场" / "监控结果" / "合并数据"


@pytest.mark.skipif(not has_display(), reason="no display")
def test_export_in_the_window(farm, monkeypatch):
    from tkinter import messagebox

    from tidyppt_station import gui

    warned, out, monitored = [], {}, []
    monkeypatch.setattr(messagebox, "showwarning", lambda title, text, **k: warned.append(text))

    def ready(app):
        m = app.monitor
        monkeypatch.setattr(app, "start_monitor", monitored.append)
        dialog = m.export_data()
        out["batches"] = list(dialog.chosen)
        dialog.end.set("5月1日")
        dialog.export()
        dialog.start.set("2024-05-02")
        dialog.end.set("2024/5/1")
        dialog.export()
        dialog.start.set("")
        dialog.end.set("")
        for var in (dialog.visits, dialog.days):
            var.set(False)
        dialog.export()
        dialog.visits.set(True)
        dialog.days.set(True)
        for var in dialog.chosen.values():
            var.set(False)
        dialog.export()
        out["open"] = dialog.win.winfo_exists()
        dialog.chosen["batch1"].set(True)
        dialog.export()
        out["running"] = (m.busy, str(m.b_run.cget("state")), str(m.b_export.cget("state")), dialog.win.winfo_exists())
        app.auto_monitor.set(True)      # a download is done during the export
        monkeypatch.setattr(gui.settings, "still_waiting", lambda *a, **k: [])
        out["after"] = app.after_download("一场")

        def wait():
            if m.busy:
                app.root.after(50, wait)
                return
            out["log"] = m.log.get("1.0", "end")
            out["done"] = (m.status.get(), str(m.b_run.cget("state")), m.last_folder)
            app.root.destroy()

        wait()

    gui.run_gui(on_ready=ready)
    assert out["batches"] == ["batch1", "batch2", ""]
    assert len(warned) == 4 and out["open"]
    assert "5月1日" in warned[0] and "之后" in warned[1] and "导出内容" in warned[2] and "批次" in warned[3]
    assert out["running"] == (True, "disabled", "disabled", 0)
    assert out["after"] is None and monitored == ["一场"]      # not lost: it ran after the export
    folder = farm / "一场_batch1_2024-03-01至2024-05-24"
    assert out["done"] == ("导出完成，点“打开结果文件夹”查看。", "normal", folder)
    assert "read_station(" in out["log"]
    visits = pd.read_csv(folder / "访问明细" / "访问明细.csv")
    assert set(visits["location"]) == {101} and set(visits["batch"]) == {"batch1"}
    assert set(pd.read_csv(folder / "每头猪每天.csv")["测定站"]) == {101}


@pytest.mark.skipif(not has_display(), reason="no display")
def test_every_station_when_nothing_is_changed(farm):
    from tidyppt_station import gui

    out = {}

    def ready(app):
        dialog = app.monitor.export_data()
        out["all"] = dialog.options()
        dialog.stations.set("一区 201")
        dialog.chosen["batch2"].set(False)
        dialog.split.set(True)
        dialog.tags.set("now")
        out["some"] = dialog.options()

    gui.run_gui(autoclose_ms=100, on_ready=ready)
    assert out["all"]["only"] is None and out["all"]["stations"] is None and not out["all"]["split"]
    assert (out["all"]["tags"], out["some"]["tags"]) == ("first", "now")
    assert [(b.name, b.stations, b.start) for b in out["all"]["batches"]] == [
        ("batch1", ["101"], "2024-03-01"), ("batch2", ["102"], "")]
    assert out["some"]["only"] == ["batch1", ""] and out["some"]["stations"] == ["101", "201"] and out["some"]["split"]
