import json
import os

import pytest


@pytest.fixture
def appdata(tmp_path, monkeypatch):
    """A fresh %APPDATA% and the settings of tidypptsdd / tidypptsdm as they were."""
    from tidypptsdd import downloader, schedule
    from tidypptsdd.config import Config
    from tidypptsdm import gui as sdm_gui

    from tidyppt_station import settings

    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setattr(downloader, "APP_NAME", "tidypptsdd")
    monkeypatch.setattr(schedule, "TASK_FOLDER", "tidypptsdd")
    monkeypatch.setattr(schedule, "exe_command", schedule.exe_command)
    monkeypatch.setattr(sdm_gui, "SETTINGS_FILE", tmp_path / "home" / ".tidypptsdm.json")
    monkeypatch.setattr(settings, "_done", False)
    monkeypatch.setattr(Config, "job", Config.job)
    return tmp_path


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def has_display() -> bool:
    if os.name == "nt":
        return True
    try:
        import tkinter as tk

        tk.Tk().destroy()
        return True
    except Exception:  # noqa: BLE001
        return False
