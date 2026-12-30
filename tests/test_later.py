"""The window opens without pandas; what needs it finds it."""

import os
import subprocess
import sys

import pytest

HEAVY = "[n for n in ('numpy', 'pandas', 'openpyxl') if n in sys.modules]"


def python(code: str, tmp_path) -> str:
    """In a new Python: here everything is loaded already."""
    done = subprocess.run([sys.executable, "-c", "import sys\n" + code], capture_output=True, text=True, timeout=120,
                          encoding="utf-8", env={**os.environ, "APPDATA": str(tmp_path), "PYTHONIOENCODING": "utf-8"})
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def test_the_window_needs_no_pandas(tmp_path):
    pytest.importorskip("tkinter")
    assert python(f"from tidyppt_station import gui, cli\nprint({HEAVY})", tmp_path) == "[]"


@pytest.mark.parametrize("code", [
    "import tidypptsdm\nassert callable(tidypptsdm.run_monitor)",
    "from tidypptsdm import run_monitor, Abort, __version__\nassert callable(run_monitor)",
    "import tidypptsdm\nassert tidypptsdm.__version__",
    "from tidypptsdm.datasets import load_example\nassert len(load_example())",
    "import tidypptsdm\nassert not hasattr(tidypptsdm, 'no_such_name')",
    "from tidypptsdm import _export, gui\nassert _export.export_zh and gui.App",
])
def test_the_package_is_whole(code, tmp_path):
    python("import tidyppt_station\n" + code, tmp_path)


def test_many_ask_at_the_same_time(tmp_path):
    assert python("""
import threading
from tidyppt_station import later
from tidypptsdm import gui
found = []
def ask(name):
    import tidypptsdm
    found.append(callable(getattr(tidypptsdm, name)))
def zh():
    from tidypptsdm._monitor import run_monitor
    from tidypptsdm._tables import write_monitor_tables
    found.append(callable(run_monitor) and callable(write_monitor_tables))
threads = [threading.Thread(target=ask, args=(n,)) for n in ("run_monitor", "write_example", "prep_visits") * 3]
threads += [threading.Thread(target=zh) for _ in range(4)]
background = later.load_quietly()
for t in threads: t.start()
for t in [*threads, background]: t.join(60)
print(len(found), all(found), later._state)
""", tmp_path) == "13 True done"


def test_monitor_at_once_after_the_window_opens(tmp_path):
    """运行监控 is clicked before the libraries are there."""
    tk = pytest.importorskip("tkinter")
    try:
        tk.Tk().destroy()
    except tk.TclError:
        pytest.skip("no display")
    out = python(f"""
import webbrowser
from pathlib import Path
webbrowser.open = lambda *a, **k: True
from tidyppt_station import gui, settings
settings.use_own_folder()
from tidypptsdd.config import Config, Profile
root = Path({str(tmp_path)!r}) / "data"
Config(profiles=[Profile(name="一场", url="http://a", username="a")], active_profile="一场",
       download_path=str(root), locations="101").save()
# the example without tidypptsdm.datasets, which would load pandas
import importlib.util
package = Path(importlib.util.find_spec("tidypptsdm.gui").origin).parent
example = next(p for p in package.rglob("*nedap*") if p.is_file())
folder = root / "一场" / settings.RAW / "NonEmptyCSVs" / "101"
folder.mkdir(parents=True)
import gzip
raw = example.read_bytes()
(folder / "a.csv").write_bytes(gzip.decompress(raw) if example.suffix == ".gz" else raw)
def ready(app):
    print({HEAVY})
    app.monitor.run()
    def wait():
        if app.monitor.busy:
            app.root.after(50, wait)
            return
        print(app.monitor.results.summary is not None, {HEAVY})
        app.root.destroy()
    wait()
gui.run_gui(on_ready=ready)
""", tmp_path)
    assert out.splitlines() == ["[]", "True ['numpy', 'pandas', 'openpyxl']"]
