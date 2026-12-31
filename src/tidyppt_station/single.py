"""One window at a time: two of them would write over each other's settings.

The window holds a lock (it belongs to an open file, so the system frees it when the program
ends in any way). A second start asks the first one to come to the front, and ends."""

from __future__ import annotations

import os
import time

from . import settings

ANSWER = 10         # seconds to wait for the first window, which may just be opening or closing
_held = None        # the open file


def _file(name: str):
    return settings.folder() / "locks" / name


def _request():
    return _file("window.show")


def first() -> bool:
    """Whether this program may open the window; it keeps that right until it ends."""
    global _held
    from tidypptsdd.downloader import _try_lock

    if _held:
        return True
    try:
        _file("").mkdir(parents=True, exist_ok=True)
        handle = open(_file("window.lock"), "ab")
    except OSError:         # better two windows than none
        return True
    if not _try_lock(handle):
        handle.close()
        return False
    _held = handle
    _request().unlink(missing_ok=True)
    return True


def release() -> None:
    global _held
    if _held:
        _held.close()
        _held = None


def ask() -> str:
    """A window is open: "shown" when it came to the front, "first" when it was just closed and
    this program may open its own, "" when it does not answer."""
    if os.name == "nt":         # Windows lets a program come forward only when the one in front agrees
        import ctypes

        ctypes.windll.user32.AllowSetForegroundWindow(-1)
    try:
        _request().touch()
    except OSError:
        return ""
    end = time.monotonic() + ANSWER
    while time.monotonic() < end:
        time.sleep(0.1)
        if first():             # before the request: first() takes it away
            return "first"
        if not _request().exists():
            return "shown"
    _request().unlink(missing_ok=True)
    return ""


def asked() -> bool:
    """For the window: whether another start wants to see it."""
    if not _held or not _request().exists():
        return False
    try:
        _request().unlink(missing_ok=True)
    except OSError:
        return False
    return True


def may_open() -> bool:
    """For the start of the program."""
    if first():
        return True
    answer = ask()
    if not answer:
        import tkinter as tk
        from tkinter import messagebox

        root = tk.Tk()
        root.withdraw()
        messagebox.showinfo("程序已经打开", "tidyppt-station 已经打开了一个窗口，但它现在没有回应。\n"
                                       "请在任务栏里找到它；如果它一直不动，关掉它后再打开。", parent=root)
        root.destroy()
    return answer == "first"
