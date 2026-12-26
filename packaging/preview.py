"""Screenshots of the window with sample data and a real monitor run (Linux: xvfb-run python packaging/preview.py alerts|download|monitor)."""
import json, os, subprocess, sys, time, webbrowser
from pathlib import Path
HOME = Path("preview-home").resolve(); os.environ["APPDATA"] = str(HOME / "appdata"); os.environ["HOME"] = str(HOME)
import shutil; shutil.rmtree(HOME, ignore_errors=True)
webbrowser.open = lambda *a, **k: True
from tidyppt_station import settings, gui
settings.use_own_folder()
from tidypptsdd.config import Config, Profile
root_dir = HOME / "测定站数据"
Config(profiles=[Profile(name="一场", url="http://192.168.1.10", username="admin"),
                 Profile(name="一场-西区", url="http://192.168.1.11", username="admin"),
                 Profile(name="二场", url="http://192.168.2.20", username="test2")],
       active_profile="一场", groups={"batch1": "101,102,103 205-207", "batch2": "301-306"},
       locations="batch1", download_path=str(root_dir)).save()
settings.save({**settings.load(), "farms": {"一场-西区": "一场"}})
from tidypptsdm.datasets import write_example
write_example(root_dir / "一场" / "原始数据" / "NonEmptyCSVs" / "1", "nedap")
mode = sys.argv[1]
OUT = Path("docs/img"); OUT.mkdir(parents=True, exist_ok=True)
def shot(root, name):
    root.update()
    subprocess.run(["import", "-window", "root", "-crop", f"{root.winfo_width()}x{root.winfo_height()}+{root.winfo_rootx()}+{root.winfo_rooty()}", str(OUT / name)])
def ready(app):
    r = app.root
    app.v["password"].set("pw"); app.remember.set(True)
    app.v["date_start"].set("2024-05-25"); app.v["date_end"].set("2024-05-25")
    if mode == "alerts":
        r.after(1500, lambda: (shot(r, "alerts.png"), r.destroy()))
        return
    lines = [f"保存到 {app.site_folder('一场')}", "共 6 台测定站 × 1 天 = 6 个文件。", "正在用 Edge 登录 http://192.168.1.10/login/LoginPage.web ...", "登录成功。",
             "✓ 测定站 101，2024-05-25：有数据 → NonEmptyCSVs\\101\\location101_2024-05-25data_2024-05-26download.csv",
             "○ 测定站 103，2024-05-25：无数据 → EmptyCSVs\\103\\location103_2024-05-25data_2024-05-26download.csv",
             "完成。有数据 5 个，无数据 1 个，失败 0 个。"]
    app.tabs.select(gui.DOWNLOAD)
    app.total = 6; app.progress.configure(maximum=6)
    for l in lines: app.append(l)
    app.downloading_site = "一场"
    def done():
        shot(r, "download.png") if mode == "download" else None
        app.messages.put(("done", ("下载完成", "ok", True)))
    r.after(1200, done)
    def wait():
        if app.monitor.busy:
            r.after(500, wait); return
        shot(r, "monitor.png" if mode == "monitor" else "download-after.png")
        print("report:", app.monitor.last_report)
        r.destroy()
    r.after(3000, wait)
gui.run_gui(on_ready=ready)
