"""停机报警 and 体重秤报警: from the 监控设置 to the table of the alerts."""

import pandas as pd
import pytest

from conftest import has_display

needs_window = pytest.mark.skipif(not has_display(), reason="no display")
LAST = "2024-05-24"


def farm(appdata, hours=("09", "15")):
    """Station 101 of the example has no record from 9 to 15 on the last day, and its scale is 8 % low."""
    from tidypptsdm.datasets import load_example

    from tidyppt_station import settings

    settings.use_own_folder()
    raw = load_example("nedap")
    raw = raw[raw["visit_time"] < f"{LAST} 24"]
    here = (raw["location"] == "101") & raw["visit_time"].str.startswith(LAST)
    raw.loc[here, "weight"] = (pd.to_numeric(raw.loc[here, "weight"]) * 0.92).astype(int).astype(str)
    raw = raw[~(here & raw["visit_time"].between(f"{LAST} {hours[0]}", f"{LAST} {hours[1]}"))]
    folder = appdata / "data" / "一场" / "原始数据" / "NonEmptyCSVs" / "101"
    folder.mkdir(parents=True)
    raw.to_csv(folder / "x.csv", index=False)
    return lambda: settings.monitor_farm(appdata / "data", "一场", ["一场"], settings.load(), lambda line: None)


def test_the_alerts_are_in_the_table_and_the_settings_of_the_window_count(appdata):
    from tidypptsdm import gui as sdm_gui

    from tidyppt_station import results, settings

    run = farm(appdata)
    what = lambda: {row[4]: row for row in results.of_run(run())["rows"] if row[2] == "101" and not row[3]}  # noqa: E731
    found = what()
    assert "平时这段时间约有" in found["长时间没有记录"][5] and "体重整体偏低约" in found["体重秤异常"][5]
    sdm_gui.SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    sdm_gui.save_settings({**sdm_gui.load_settings(), "stop_hours": 0.0, "scale_pct": 0.0})
    assert not {"长时间没有记录", "体重秤异常"} & set(what())
    assert settings.monitored_days(run())[1] == LAST


@needs_window
def test_the_fields_are_kept_and_checked(appdata):
    from tidypptsdm import gui as sdm_gui
    from tidypptsdm._messages import Abort

    from tidyppt_station import gui, settings

    out = {}

    def ready(app):
        m = app.monitor
        out["at first"] = m.v_stop.get(), m.v_scale.get()
        m.v_stop.set("5")
        m.v_scale.set("0")
        s = sdm_gui.App._settings
        m.v_data.set(str(appdata))
        m.v_out.set(str(appdata))
        found = s(m)
        out["args"] = {k: m._monitor_args(found)[k] for k in ("stop_hours", "scale_pct")}
        m.toggle_settings() if m.settings_open else None
        out["fold"] = m.fold_text.cget("text")
        m.v_stop.set("30")
        try:
            s(m)
        except Abort as error:
            out["wrong"] = str(error)

    settings.use_own_folder()
    gui.run_gui(autoclose_ms=100, on_ready=ready)
    assert out["at first"] == ("3.0", "4.0") and out["args"] == {"stop_hours": 5.0, "scale_pct": 0.0}
    assert "停机 5 小时 · 体重秤 0%" in out["fold"] and "停机报警" in out["wrong"]
