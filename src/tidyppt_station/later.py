"""The window opens without the libraries of the monitor (pandas, numpy, openpyxl).

They take about half a second on Windows, and only 数据监控 and 导出 need them. But Python runs
tidypptsdm/__init__.py, which imports them all, before it gives anything of that package, also
its gui.py, which needs none of them. So install() puts the package there without running its
__init__.py; load() runs it: in the background when the window is on the screen, or earlier,
as soon as somebody asks for a name that it defines."""

from __future__ import annotations

import importlib.util
import sys
import threading
from pathlib import Path

NAME = "tidypptsdm"
_lock = threading.RLock()
_state = "never"        # -> "waiting" -> "running" -> "done"


def install() -> None:
    """Before the first import of tidypptsdm. Nothing happens when it is there already."""
    global _state
    if NAME in sys.modules:
        return
    spec = importlib.util.find_spec(NAME)
    if spec is None:
        return
    module = importlib.util.module_from_spec(spec)
    folders = [Path(folder) for folder in spec.submodule_search_locations]

    def wanted(name: str):
        """A name that the package does not have (yet)."""
        # `from tidypptsdm import gui` asks for gui here first, and imports it when there is none
        ours = not name.startswith("__") or name in ("__all__", "__version__")
        if ours and not any((folder / f"{name}.py").exists() for folder in folders):
            load()
            if name in vars(module):
                return vars(module)[name]
            own = vars(module).get("__getattr__")       # the one of tidypptsdm/__init__.py
            if own not in (None, wanted):
                return own(name)
        raise AttributeError(f"module {NAME!r} has no attribute {name!r}")

    module.__getattr__ = wanted
    sys.modules[NAME] = module
    _state = "waiting"


def load() -> None:
    """Run tidypptsdm/__init__.py, once. Another thread that asks meanwhile waits for it."""
    global _state
    with _lock:
        if _state != "waiting":
            return
        _state = "running"
        module = sys.modules[NAME]
        try:
            module.__spec__.loader.exec_module(module)
            _state = "done"
        except BaseException:
            _state = "waiting"
            raise


def load_quietly() -> threading.Thread:
    """In the background. A problem shows when the monitor is run, which says what it is."""
    def run():
        try:
            load()
        except Exception:  # noqa: BLE001
            pass

    thread = threading.Thread(target=run, name="libraries of the monitor")
    thread.start()
    return thread
