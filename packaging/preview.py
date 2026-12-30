"""The pictures of the window in docs/img, with sample data and a real monitor run
(Linux: for m in alerts clear download calendar monitor heads weights feed stats days settings schedule farm tasks groups starts export update; do xvfb-run -s "-screen 0 1200x900x24" python packaging/preview.py $m; done)."""
import datetime as dt, os, shutil, subprocess, sys, webbrowser
DARK = "dark" in sys.argv[2:]     # python packaging/preview.py stats dark -> stats-dark.png
from pathlib import Path
mode = sys.argv[1]
HOME = Path(f"preview-home/{mode}").resolve(); os.environ["APPDATA"] = str(HOME / "appdata"); os.environ["HOME"] = str(HOME)
shutil.rmtree(HOME, ignore_errors=True)
webbrowser.open = lambda *a, **k: True
from tidyppt_station import settings, gui, farmtask
settings.use_own_folder()
from tidypptsdd import alerts, schedule
from tidypptsdd.config import Config, Profile
Profile.remembers_password = property(lambda self: True)
Profile.password = lambda self: "password"
TODAY = dt.date.today()
DAY = (TODAY - dt.timedelta(days=1)).isoformat()
data = HOME / "测定站数据"
task = {"browser": "edge", "download_path": ""}
SCHEDULES = [farmtask.make_entry("一场全场", "07:30", "一场", [{"profile": "一场", "batch": "batch1", "locations": "一区一栋"}, {"profile": "一场", "batch": "batch2", "locations": "一区二栋"},
                                                         {"profile": "一场-西区", "batch": "batch2", "locations": "二区三栋"}], "edge"),
             {**task, "name": "二场", "time": "08:00", "profile": "二场", "locations": "501-520", "paused": (TODAY - dt.timedelta(days=2)).isoformat()}]
GROUPS = {"batch1": "101,102,103 205-207", "batch2": "301-306"}
if mode in ("farm", "tasks", "monitor", "starts", "stats", "days", "export"):     # the batches are not the groups
    GROUPS = {"一区一栋": "101-103", "一区二栋": "201-212", "二区三栋": "301-306"}
if mode == "days":     # the stations of run_history
    GROUPS["一区二栋"] = "205-207"
if mode in ("monitor", "stats", "days", "export"):     # a task for each batch
    SCHEDULES = [farmtask.make_entry("batch1", "07:30", "一场", [{"profile": "一场", "locations": "一区一栋 一区二栋"}], "edge"),
                 farmtask.make_entry("batch2", "07:40", "一场", [{"profile": "一场-西区", "locations": "二区三栋"}], "edge")]
Config(profiles=[Profile(name="一场", url="http://192.168.1.10", username="admin"),
                 Profile(name="一场-西区", url="http://192.168.1.11", username="admin"),
                 Profile(name="二场", url="http://192.168.2.20", username="test2")],
       active_profile="一场", groups=GROUPS,
       locations="batch1", download_path=str(data), headless=True, schedules=SCHEDULES if mode != "farm" else [],
       alert_schedules=[{"name": "系统关注-一场", "minutes": 10, "profile": "一场", "browser": "edge"}]).save()
ENDS = {}
STARTS = {"batch1": TODAY - dt.timedelta(days=36), "batch2": TODAY - dt.timedelta(days=11)}
if mode == "days":
    STARTS["batch1"] = TODAY - dt.timedelta(days=26)
if mode == "starts":
    STARTS = {f"一场全场/{batch}": day for batch, day in STARTS.items()}
    ENDS = {"一场全场/batch1": TODAY - dt.timedelta(days=2)}
if mode in ("monitor", "export"):     # the sample data are from 2024
    STARTS = {"batch1": dt.date(2024, 5, 21), "batch2": dt.date(2024, 5, 24)}
settings.save({**settings.load(), "look": "dark" if DARK else "light", "farms": {"一场-西区": "一场"},
               "batch_starts": {name: day.isoformat() for name, day in STARTS.items()},
               "batch_ends": {name: day.isoformat() for name, day in ENDS.items()}})
from tidypptsdm.datasets import write_example
write_example(data / "一场" / "原始数据" / "NonEmptyCSVs" / "101", "nedap")
if mode == "monitor":        # some trouble on the last day, so that there are alerts
    file = data / "一场" / "原始数据" / "NonEmptyCSVs" / "101" / "nedap_example.csv"
    lines = file.read_text(encoding="utf-8").splitlines()
    head, rows = lines[0], [line.split(",") for line in lines[1:]]
    last = sorted({r[4][:10] for r in rows})[-2]     # the last day of the example is not complete
    first, *_, other = sorted({r[3] for r in rows})
    today = [r for r in rows if r[4].startswith(last) and r[3] == first]
    absent, hungry = sorted({r[2] for r in today if r[2]})[:2]
    unread = today[3::9]
    for r in today:
        if r[2] == hungry:
            r[8] = str(int(r[8]) // 12)
        if r in unread:
            r[0] = r[2] = ""
    rows = [r for r in rows if not (r in today and r[2] == absent) and not (r[3] == other and f"{last} 09" < r[4] < f"{last} 24")]
    file.write_text("\n".join([head, *(",".join(r) for r in rows)]) + "\n", encoding="utf-8")
OUT = Path(os.environ.get("PREVIEW_OUT", "docs/img"))
NAMES = {"schedule": "schedule-add", "farm": "farm-task-add", "tasks": "farm-task-list", "starts": "batch-starts", "clear": "alerts-clear", "days": "stats-days", "heads": "monitor-heads", "weights": "monitor-weights", "feed": "monitor-feed"}


def shot(app, window):
    if mode in ("download", "settings", "calendar"):
        app.v["download_path"].set("D:/测定站数据")
    elif mode == "monitor":     # the folder of a user, not of this computer
        app.stats_text["数据监控"].set("近30天　成功 26 天 · 已补上 4 天 · 失败 0 天 · 没运行 0 天")
        log = app.monitor.log
        log.configure(state="normal")
        while at := log.search(str(HOME), "1.0"):
            log.delete(at, f"{at} + {len(str(HOME))}c"); log.insert(at, "D:")
        app.monitor.log_bar.newest()
    window.lift() if mode != "calendar" else None; app.root.update()
    x, y, w, h = window.winfo_rootx(), window.winfo_rooty(), window.winfo_width(), window.winfo_height()
    subprocess.run(["import", "-window", "root", "-crop", f"{w}x{h}+{x}+{y}", "+repage", str(OUT / f"{NAMES.get(mode, mode)}{'-dark' if DARK else ''}.png")], check=True)
    app.root.destroy()


def alert_history():
    """A few days of 系统关注, as the scheduled task writes them."""
    now = dt.datetime.now()
    kinds = ["天线无信号", "料槽重量异常", "通讯中断"]
    rows, runs = [], []
    for back in range(5):
        day = TODAY - dt.timedelta(days=back)
        n = 9 + 3 * back % 7
        for i in range(n):
            when = now - dt.timedelta(minutes=12 * i) if back == 0 and i < 4 else dt.datetime.combine(day, dt.time(0, 1)) + dt.timedelta(minutes=(31 * i) % 600)
            station = "205" if back == 0 and i < 4 else str(101 + (i * 7 + back) % 3)
            rows.append({"日期": f"{when:%Y-%m-%d %H:%M}", "VPU": "1", "名字": station, "系统提示": kinds[0 if station == "205" else (i + back) % 3], "已删除": "是", "站点": "一场", "类型": kinds[0 if station == "205" else (i + back) % 3]})
        for i in range(6):
            runs.append({"开始时间": f"{day} 0{i}:00:00", "方式": "定时", "站点": "一场", "有效": n // 6, "删除": n // 6, "未删除": 0, "结果": "完成", "用时(秒)": 12})
    alerts.read_history = lambda *a, **k: rows
    alerts.read_runs = lambda *a, **k: runs


def run_history():
    """30 days of 运行统计 as the runs leave them: records, and the files of the downloads."""
    import json
    from tidyppt_station import runlog
    data.mkdir(parents=True, exist_ok=True)
    batches = {"batch1": ("一场", ["101", "102", "103", "205", "206", "207"]), "batch2": ("一场-西区", ["301", "302", "303", "304", "305", "306"])}
    raw = {"一场": data / "一场" / "原始数据", "一场-西区": data / "一场" / "原始数据" / "一场-西区"}
    slow, login = "网站响应超时（Timeout 20000ms exceeded.）", "登录失败，请检查网址、用户名和密码。"
    day = lambda n: (TODAY - dt.timedelta(days=n)).isoformat()
    bad = {(0, "102"): slow, (13, "205"): slow, (14, "205"): slow, **{(8, s): login for s in batches["batch2"][1]}}
    off, missing, out = {1, 23}, {}, []
    add = lambda n, time, **r: out.append({"at": f"{day(n)}T{time}", **r})
    add(29, "06:00:00", kind="plan", monitor=True, tasks=[{"name": b, "time": "07:30", "farm": "一场", "sites": {site: st}} for b, (site, st) in batches.items()])
    for n in range(29, -1, -1):
        if n in off:
            for site, stations in batches.values():
                for s in stations: missing.setdefault((site, s), []).append(day(n + 1))
            continue
        for i, (b, (site, stations)) in enumerate(batches.items()):
            files = {}
            for s in stations:
                for d in [day(n + 1), *missing.pop((site, s), [])]:
                    if (n, s) in bad:
                        files[f"{site}|{s}|{d}"] = ["fail", bad[n, s]]; missing.setdefault((site, s), []).append(d)
                    else:
                        empty = n == 4 and s == "303"
                        f = raw[site] / ("EmptyCSVs" if empty else "NonEmptyCSVs") / s / f"location{s}_{d}data_{day(n)}download.csv"
                        f.parent.mkdir(parents=True, exist_ok=True); f.write_text("a,b\n" + "" if empty else "a,b\n1,2\n")
                        when = dt.datetime.fromisoformat(f"{day(n)}T07:35:00").timestamp(); os.utime(f, (when, when))
                        files[f"{site}|{s}|{d}"] = ["empty" if empty else "ok", ""]
            how, task = ("手动", "") if n in (7, 22) else ("定时", b)
            add(n, f"07:3{i}:00", kind="download", id=f"{n}{b}", how=how, task=task, farm="一场", days=[day(n + 1)], sites={site: stations})
            add(n, f"07:4{i}:00", kind="download-end", id=f"{n}{b}", files=files, stopped=False, retry="")
        if n not in (8, 11):
            add(n, "07:50:00", kind="monitor", how="自动", farm="一场", ok=True, reason="", alerts=n * 7 % 5, **{"from": day(n + 7), "to": day(n + 1)})
    add(11, "07:50:00", kind="monitor", how="自动", farm="一场", ok=False, reason="写出表格时：文件被占用或没有写入权限：monitor.xlsx", alerts=None, **{"from": "", "to": ""})
    runlog.path().write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in out), encoding="utf-8")


def daily_numbers():
    """采食头数 and 采食量汇总 of three houses, with invented numbers."""
    import json, random
    from tidyppt_station import results
    rnd, days = random.Random(4), [(TODAY - dt.timedelta(days=n + 1)).isoformat() for n in range(30)]
    houses, odd = [], {("104", 0): 11, ("104", 1): 11, ("104", 2): 12, ("209", 0): 16, ("209", 1): 16, ("212", 0): 0, ("212", 1): 6, ("305", 3): None}
    total = lambda cells: [len(cells) - sum(c[0] is None for c in cells), len(cells), sum(c[0] or 0 for c in cells), sum(c[1] or 0 for c in cells),
                           sum((c[0] or 0) * (c[2] or 0) for c in cells) / sum(c[0] or 0 for c in cells)]
    for h in "123":
        stations = []
        for i in range(1, 17):
            name, usual, cells = f"{h}{i:02d}", rnd.choice((13, 14, 14, 15, 15)), []
            for n in range(30):
                pigs, each = odd.get((name, n), usual - (rnd.random() < 0.1)), 2.3 - 0.02 * n + rnd.gauss(0, 0.08)
                cells.append([pigs, None if pigs is None else pigs * each * 1.02, each if pigs else None])
            start = {"1": 96, "2": 84, "3": 61}[h] + rnd.gauss(0, 3)
            stations.append({"name": name, "days": cells, "weights": [
                [round(start - 0.9 * n + rnd.gauss(0, 0.3), 2), c[0], c[0] * 11, 9, 0] if c[0] else None for n, c in enumerate(cells)]})
        houses.append({"name": h, "stations": stations, "days": [total([s["days"][n] for s in stations]) for n in range(30)]})
    farm = [total([s["days"][n] for h in houses for s in h["stations"]]) for n in range(30)]
    alerts = [["严重", "新", "212", "", "全天没有访问", ""], ["警告", "新", "104", "13918", "低采食", ""]]
    file = results.file("一场"); file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps({"at": f"{TODAY}T07:50:00", "day": days[0], "rows": alerts, "stations": 48, "pigs": farm[0][2], "feed": farm[0][4],
                                "report": "", "folder": "", "daily": {"days": days, "houses": houses, "farm": farm}}), encoding="utf-8")


def ready(app):
    r = app.root
    app.v["password"].set("password"); app.remember.set(True)
    app.v["locations"].set("batch1")
    if mode == "alerts":
        app.tabs.select(gui.ALERTS); app.alerts.refresh(wait=True)
        app.alerts.append("完成。系统关注 1 条，新记录 1 条，已删除 1 条，未删除 0 条。")
        r.after(800, shot, app, r)
    elif mode == "clear":
        app.tabs.select(gui.ALERTS); app.alerts.refresh(wait=True)
        r.after(900, shot, app, app.alerts.clear_records().win)
    elif mode == "settings":
        app.tabs.select(gui.SETTINGS); r.after(800, shot, app, r)
    elif mode == "stats":
        app.tabs.select(gui.STATS); r.after(1500, shot, app, r)
    elif mode == "days":
        app.tabs.select(gui.STATS); app.stats.set_mode("data"); r.after(2500, shot, app, r)
    elif mode in ("heads", "weights", "feed"):
        for site in ("一场", "一场-西区"):
            settings.mark_downloaded(site)
        app.monitor.v_days.set("30"); app.monitor.toggle_settings()
        app.tabs.select(gui.MONITOR); app.monitor.show_farm("一场"); r.update()
        days = app.monitor.results.days
        days.choose({"heads": "采食头数", "weights": "体重中位数", "feed": "采食量汇总"}[mode]); r.update()
        if mode != "feed":
            days.boards[days.page].chosen = ("104", days.found["days"][0]); days.draw(again=True); days.explain()
        r.after(900, shot, app, r)
    elif mode == "monitor":
        for site in ("一场", "一场-西区"):
            settings.mark_downloaded(site)
        app.tabs.select(gui.MONITOR); r.update(); app.monitor.run()

        def wait():
            if app.monitor.busy:
                r.after(300, wait)
                return
            tree = app.monitor.results.tree
            tree.selection_set(tree.get_children()[1]); r.update()
            shot(app, r)
        r.after(500, wait)
    elif mode == "calendar":
        app.tabs.select(gui.DOWNLOAD)

        def pick():
            app.date_fields["date_start"].button.invoke()
            r.after(500, shot, app, r)
        r.after(1500, pick)
    elif mode == "download":
        app.tabs.select(gui.DOWNLOAD)
        stations = ["101", "102", "103", "205", "206", "207"]
        app.table.start([(DAY, s) for s in stations])
        saved = f"data_{TODAY}download.csv"
        file = lambda s, kind="NonEmptyCSVs": f"{kind}\\{s}\\location{s}_{DAY}{saved}"
        for line in ("本次下载 = 6 个文件。", "正在用 Edge 登录 http://192.168.1.10/login/LoginPage.web ...", "登录成功。",
                     f"✓ 测定站 101，{DAY}：有数据 → {file(101)}", f"测定站 102，{DAY} 没有下载成功：Timeout 20000ms exceeded.",
                     f"○ 测定站 103，{DAY}：无数据 → {file(103, 'EmptyCSVs')}", f"✓ 测定站 205，{DAY}：有数据 → {file(205)}"):
            app.append(line)
        app.start_button.configure(state="disabled"); app.stop_button.configure(state="normal")
        r.after(800, shot, app, r)
    else:
        app.tabs.select(gui.DOWNLOAD)
        if mode == "schedule":
            dialog = app.add_schedule(); dialog.button.configure(state="normal"); window = dialog.window
        elif mode == "farm":
            app.schedule_scope.set("farm")
            dialog = app.make_schedule(); rows = dialog.rows; rows.add(rows.sites[0])
            for row, batch, group in zip(rows.rows, ("batch1", "batch2", "batch2"), GROUPS):
                row["var"].set(group); row["batch"].set(batch)
            window = dialog.win
        elif mode == "update":
            from tidyppt_station import __version__     # the next version, as if it were out
            nxt = ".".join(__version__.split(".")[:2] + [str(int(__version__.split(".")[2]) + 1)])
            gui.update.latest = lambda: gui.update.Release(nxt, "file:///x", 1_000_000)
            window = gui.UpdateDialog(app).window
        elif mode == "starts":
            app.tabs.select(gui.MONITOR)
            window = app.monitor.edit_starts().win
        elif mode == "export":
            app.tabs.select(gui.MONITOR)
            dialog = app.monitor.export_data(); dialog.folder.configure(text="D:/测定站数据/一场/监控结果/合并数据"); window = dialog.win
        elif mode == "groups":
            window = app.manage_groups().win
        else:
            yes = {"last": f"{TODAY} 07:30", "result_text": "成功"}
            status = {"一场全场": {**yes, "next": f"{TODAY + dt.timedelta(days=1)} 07:30"}, "二场": yes}
            schedule.task_status = lambda: status
            dialog = app.manage_schedules(); dialog.reload(status); dialog.tree.selection_set("一场全场"); dialog.show(); window = dialog.win
        r.after(900, shot, app, window)


if mode == "clear":
    gui.alertlog.count = lambda site, days=None: (0, 0) if days else (61, 30)
if mode in ("heads", "weights", "feed"):
    daily_numbers()
if mode in ("alerts", "clear"):
    alert_history()
if mode in ("stats", "days", "download", "calendar"):
    run_history()
gui.update.app_root = lambda: HOME     # 检查更新 is only in the exe
gui.run_gui(on_ready=ready)
