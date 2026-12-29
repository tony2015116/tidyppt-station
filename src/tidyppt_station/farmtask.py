"""按场定时: one daily task that downloads every site of a farm in turn, then monitors it.

The task is kept with the other daily tasks in config.json (tidypptsdd's list), with
two more keys:

    {"name": "一场全场", "time": "07:30", "browser": "edge", "farm": "一场",
     "sites": [{"profile": "一场", "locations": "batch1"},
               {"profile": "一场-西区", "locations": "batch2"}],
     "profile": "一场", "locations": "一场：batch1　一场-西区：batch2", "download_path": ""}

("profile" and "locations" only fill the columns of 所有定时任务.) Windows runs
`tidyppt-station.exe run --days-ago 1 --log <name> --farm-task <name>`.
"""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

from . import runlog, settings

FARM_ARG = "--farm-task"


def is_farm_task(entry: dict | None) -> bool:
    return bool(entry and entry.get("sites"))


def summary(sites: list[dict]) -> str:
    return "　".join(f"{s['profile']}：{s['locations']}" for s in sites)


def make_entry(name: str, time: str, farm: str, sites: list[dict], browser: str) -> dict:
    sites = [{"profile": s["profile"], "locations": s["locations"].strip()} for s in sites]
    return {"name": name, "time": time, "farm": farm, "sites": sites, "profile": sites[0]["profile"],
            "locations": summary(sites), "download_path": "", "browser": browser}


def check_entry(entry: dict, config) -> None:
    """ValueError with the reason when the task could not run."""
    from tidypptsdd.downloader import parse_locations

    if not entry["sites"]:
        raise ValueError("这个场还没有站点。")
    for site in entry["sites"]:
        profile = config.profile(site["profile"])
        if profile is None:
            raise ValueError(f"没有站点“{site['profile']}”。")
        if not site["locations"]:
            raise ValueError(f"请填写站点“{site['profile']}”的测定站或分组。")
        try:
            parse_locations(site["locations"], config.groups)
        except ValueError as error:
            raise ValueError(f"站点“{site['profile']}”：{error}") from error
        if not profile.remembers_password:
            raise ValueError(f"站点“{site['profile']}”没有保存密码，定时任务无法登录。"
                             "请先在“设置”页签为它勾选“记住密码”并保存站点。")


def register(entry: dict) -> None:
    from tidypptsdd import schedule

    schedule.schedule_daily(entry["name"], entry["time"], [FARM_ARG, entry["name"]], enabled=not entry.get("paused"))


# ---------------------------------------------------------------------- the run

def run(argv: list[str], tried: int = 0) -> int:
    """`run ... --farm-task NAME`: download each site of the task in turn into its own
    raw folder, in one log; then monitor the farm (once all of it is downloaded today).
    Exit code: 0 all fine, 1 some files or sites failed, 2 nothing could be downloaded."""
    import argparse

    from tidypptsdd import cli as sdd_cli
    from tidypptsdd.config import Config
    from tidypptsdd.downloader import DownloadError, run_download

    parser = argparse.ArgumentParser(prog="tidyppt-station run --farm-task")
    parser.add_argument("command")
    parser.add_argument(FARM_ARG, dest="task", required=True)
    parser.add_argument("--days-ago", type=int, default=1)
    parser.add_argument("--start")
    parser.add_argument("--end")
    parser.add_argument("--catch-up", type=int)
    parser.add_argument("--again", action="store_true")
    parser.add_argument("--log")
    parser.add_argument("--config")
    parser.add_argument("--show-browser", action="store_true")
    parser.add_argument("--no-monitor", action="store_true")
    args = parser.parse_args(argv)

    config = Config.load(Path(args.config) if args.config else None)
    s = settings.load()
    entry = config.schedule(args.task)
    log_name = args.log or args.task
    day = (dt.date.today() - dt.timedelta(days=args.days_ago)).isoformat()
    start, end = args.start or day, args.end or args.start or day
    handle, write = sdd_cli._open_log(log_name)
    lines: list[str] = []
    log = runlog.tee(write, lines)
    record = None
    totals = {"ok": 0, "empty": 0, "fail": 0}
    done_sites: list[str] = []
    with handle:
        if not is_farm_task(entry):
            log(f"错误：没有名为 {args.task} 的按场定时任务。")
            return 2
        root = config.download_path
        farm = entry.get("farm") or settings.farm_of(entry["sites"][0]["profile"], s)
        record = _record(entry, farm, config, s, root, start, end, tried)
        names = "、".join(site["profile"] for site in entry["sites"])
        log(f"按场定时：场“{farm}”，依次下载 {names}（{start}{'' if end == start else ' 至 ' + end}）。")
        for i, site in enumerate(entry["sites"], 1):
            name = site["profile"]
            log(f"—— 站点 {i}/{len(entry['sites'])}：{name}（{site['locations']}）——")
            if config.profile(name) is None:
                log(f"✗ 站点“{name}”不存在，跳过。")
                totals["fail"] += 1
                continue
            if not root:
                log("错误：还没有设置数据文件夹。")
                return 2
            config.active_profile = name
            config.locations = site["locations"]
            config.download_path = str(settings.raw_folder(root, name, s))
            config.browser = entry.get("browser", "edge")
            config.headless = not args.show_browser
            job = config.job(start, end)
            job.again = args.again
            job.catch_up = (max(0, args.catch_up) if args.catch_up is not None
                            else 0 if args.start else settings.CATCH_UP_DAYS)
            config.download_path = root
            if not job.password:
                log(f"✗ 站点“{name}”没有保存密码，跳过。")
                totals["fail"] += 1
                continue
            try:
                ok, empty, failures = run_download(job, log)
            except (ValueError, DownloadError) as error:
                log(f"✗ 站点“{name}”没有下载：{error}")
                totals["fail"] += 1
                continue
            except Exception as error:  # noqa: BLE001 - the log is all a scheduled run leaves
                log(f"✗ 站点“{name}”出错：{type(error).__name__}: {error}")
                totals["fail"] += 1
                continue
            totals["ok"] += ok
            totals["empty"] += empty
            totals["fail"] += len(failures)
            for failure in failures:
                log(failure)
            log(f"站点“{name}”下载完：有数据 {ok} 个，无数据 {empty} 个，失败 {len(failures)} 个。")
            done_sites.append(name)
            settings.mark_downloaded(name)
        if done_sites:
            settings.mark_downloaded(done_sites[0], args.task)
        # follow_task in the window ends at the line that starts with 完成。
        log(f"完成。{len(done_sites)}/{len(entry['sites'])} 个站点，有数据 {totals['ok']} 个，"
            f"无数据 {totals['empty']} 个，失败 {totals['fail']} 个。")
    from .cli import _monitor, _retry, needs_monitor

    code = 2 if not done_sites else 1 if totals["fail"] else 0
    again = _retry(log_name, argv, tried) if code and log_name == args.task else ""
    ended = (record.end(lines, retry=again) if record else None) or {}
    if (not done_sites or args.no_monitor or not s["monitor_after_download"]
            or (tried and not needs_monitor(farm, ended))):
        return code
    result = _monitor(farm, done_sites[0], args.config, log_name, append=True, after_download=True, how="自动")
    return code or result


@runlog.quiet
def _record(entry: dict, farm: str, config, s: dict, root, start: str, end: str, tried: int):
    from tidypptsdd.downloader import date_range

    sites = {site["profile"]: (settings.raw_folder(root or "", site["profile"], s),
                               runlog.expand(site["locations"], config.groups)) for site in entry["sites"]}
    return runlog.Download("重试" if tried else "定时", entry["name"], farm, sites, date_range(start, end))


# ---------------------------------------------------------------------- window

class SiteRows:
    """站点 | 测定站或分组 | ↑ ↓, one row per site of the farm (the order of the download)."""

    def __init__(self, app, parent):
        self.app, self.parent = app, parent
        self.rows: list[dict] = []
        self.frame = app.ttk.Frame(parent)
        self.frame.columnconfigure(1, weight=1)

    def set(self, sites: list[dict]):
        tk = self.app.tk
        self.rows = [{"profile": s["profile"], "var": tk.StringVar(value=s.get("locations", ""))} for s in sites]
        self.draw()

    def get(self) -> list[dict]:
        return [{"profile": r["profile"], "locations": r["var"].get().strip()} for r in self.rows]

    def move(self, i: int, step: int):
        j = i + step
        if 0 <= j < len(self.rows):
            self.rows[i], self.rows[j] = self.rows[j], self.rows[i]
            self.draw()

    def draw(self):
        from tidypptsdd.downloader import parse_locations
        from tidypptsdd.gui import station_summary

        ttk, f = self.app.ttk, self.frame
        for child in f.winfo_children():
            child.destroy()
        ttk.Label(f, text="站点", style="Section.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(f, text="测定站或分组", style="Section.TLabel").grid(row=0, column=1, sticky="w", padx=(8, 0))
        ttk.Label(f, text="顺序", style="Section.TLabel").grid(row=0, column=2, sticky="w", padx=(8, 0))
        groups = self.app.config.groups
        for i, row in enumerate(self.rows):
            r = 1 + 2 * i
            ttk.Label(f, text=row["profile"]).grid(row=r, column=0, sticky="w", pady=(6, 0))
            ttk.Combobox(f, textvariable=row["var"], values=list(groups)).grid(
                row=r, column=1, sticky="ew", padx=(8, 0), pady=(6, 0))
            hint = self.app.tk.StringVar()

            def update(*_, var=row["var"], hint=hint):
                text = var.get().strip()
                try:
                    hint.set(station_summary(parse_locations(text, groups)) if text else "请填写测定站编号或分组")
                except ValueError as error:
                    hint.set(f"⚠ {error}")

            row["var"].trace_add("write", update)
            update()
            ttk.Label(f, textvariable=hint, style="Hint.TLabel").grid(row=r + 1, column=1, sticky="w", padx=(8, 0))
            buttons = ttk.Frame(f)
            buttons.grid(row=r, column=2, sticky="w", padx=(8, 0), pady=(6, 0))
            ttk.Button(buttons, text="↑", width=3, style="Small.TButton",
                       command=lambda i=i: self.move(i, -1)).pack(side="left")
            ttk.Button(buttons, text="↓", width=3, style="Small.TButton",
                       command=lambda i=i: self.move(i, 1)).pack(side="left", padx=(4, 0))


def farm_sites(app, farm: str, entry: dict | None = None) -> list[dict]:
    """The rows of a farm task: its saved sites first (in order), then the farm's other
    sites; the site on 数据下载 gets the 测定站 typed there."""
    current, typed = app.v["profile"].get().strip(), app.v["locations"].get().strip()
    known = {s["profile"]: s["locations"] for s in (entry or {}).get("sites", [])}
    names = [s["profile"] for s in (entry or {}).get("sites", [])]
    names += [n for n in settings.sites_of(farm, app.profile_names(), app.station) if n not in names]
    return [{"profile": n, "locations": known.get(n) or (typed if n == current else "")} for n in names]


class AddFarmTask:
    """添加按场定时: name, time and the 测定站 of each site of the farm."""

    def __init__(self, app, farm: str, name: str, time: str):
        tk, ttk = app.tk, app.ttk
        self.app, self.farm = app, farm
        self.win = win = tk.Toplevel(app.root)
        win.title(f"按场定时：{farm}")
        win.transient(app.root)
        win.minsize(700, 380)
        frame = ttk.Frame(win, padding=12)
        frame.pack(fill="both", expand=True)
        top = ttk.Frame(frame)
        top.pack(fill="x")
        self.name, self.time = tk.StringVar(value=name), tk.StringVar(value=time)
        ttk.Label(top, text="名称").pack(side="left")
        ttk.Entry(top, textvariable=self.name, width=12).pack(side="left", padx=(6, 14))
        ttk.Label(top, text="时间").pack(side="left")
        ttk.Entry(top, textvariable=self.time, width=7).pack(side="left", padx=(6, 14))
        ttk.Label(top, text="每天依次下载昨天的数据", style="Muted.TLabel").pack(side="left")
        box = ttk.LabelFrame(frame, text=f"场“{farm}”的站点（按顺序下载）", padding=8)
        box.pack(fill="x", pady=(10, 0))
        self.rows = SiteRows(app, box)
        self.rows.set(farm_sites(app, farm, app.config.schedule(name)))
        self.rows.frame.pack(fill="x")
        ttk.Label(frame, text="全部站点下完后监控一次；某个站点失败不影响后面的站点，失败的站点写在日志里。\n"
                              "每个站点都要勾选“记住密码”。数据存到各站点自己的原始数据文件夹。",
                  style="Muted.TLabel", justify="left").pack(anchor="w", pady=(10, 0))
        buttons = ttk.Frame(frame)
        buttons.pack(fill="x", side="bottom")
        ttk.Button(buttons, text="取消", command=win.destroy).pack(side="right")
        ttk.Button(buttons, text="添加定时", style="Accent.TButton", command=self.add).pack(side="right", padx=8)

    def add(self):
        from tkinter import messagebox

        from tidypptsdd import schedule

        app = self.app
        try:
            name = schedule.check_schedule_name(self.name.get())
            time = self.time.get().strip()
            entry = make_entry(name, time, self.farm, self.rows.get(), app.v["browser"].get())
            check_entry(entry, app.config)
            register(entry)
            replaced = app.config.schedule(name) is not None
            app.config.set_schedule(entry)
            app.config.save()
        except (ValueError, RuntimeError, OSError) as error:
            messagebox.showwarning("没有设置定时", str(error), parent=self.win)
            return
        self.win.destroy()
        app.refresh_schedule_count()
        order = "、".join(f"{s['profile']}（{s['locations']}）" for s in entry["sites"])
        app.append(f"已{'更新' if replaced else '添加'}定时任务“{name}”：每天 {time} 依次下载 {order}，"
                   f"全部下完后监控场“{self.farm}”。")


def schedule_dialog_class():
    """所有定时任务 of tidypptsdd, which also shows and edits 按场定时 tasks."""
    from tidypptsdd import gui as sdd_gui

    from . import batches, theme

    class ScheduleDialog(sdd_gui.ScheduleDialog):
        def __init__(self, app):
            super().__init__(app)
            self.win.geometry("960x600")
            theme.align_headings(self.tree)
            self.tree.column("profile", width=110)
            self.edit = next(w for w in self.tree.master.winfo_children()
                             if w.winfo_class() == "TLabelframe")
            self.site_rows = SiteRows(app, self.edit)
            self.hidden: list = []

        def fill(self, status):
            super().fill(status)
            for entry in self.config.schedules:
                if is_farm_task(entry) and self.tree.exists(entry["name"]):
                    self.tree.set(entry["name"], "profile", f"全场：{entry.get('farm', '')}")

        def show(self):
            super().show()
            entry = self.config.schedule(self.selected() or "")
            farm = is_farm_task(entry)
            if not hasattr(self, "site_rows"):
                return
            if farm and not self.hidden:
                self.hidden = [w for w in self.edit.grid_slaves()
                               if int(w.grid_info()["row"]) >= 2 or int(w.grid_info()["column"]) >= 2]
                for w in self.hidden:
                    w.grid_remove()
            elif not farm and self.hidden:
                for w in self.hidden:
                    w.grid()
                self.hidden = []
            if farm:
                self.edit.configure(text=f"选中的定时任务（整个场“{entry.get('farm', '')}”，依次下载）")
                self.site_rows.set(farm_sites(self.app, entry.get("farm", ""), entry))
                self.site_rows.frame.grid(row=4, column=0, columnspan=4, sticky="ew", pady=(8, 0))
            else:
                self.edit.configure(text="选中的定时任务")
                self.site_rows.frame.grid_remove()

        def paused_text(self, entry):
            return super().paused_text(entry) + "“全场下载完自动监控”不等暂停的任务。"

        def save(self):
            old, before = self.selected(), {t["name"] for t in self.config.schedules}
            self.save_task()
            if old in before and self.config.schedule(old) is None:   # it has another name now
                self.moved(old, next(t["name"] for t in self.config.schedules if t["name"] not in before))

        def delete(self):
            old = self.selected()
            super().delete()
            if old and self.config.schedule(old) is None:
                self.moved(old, None)

        def moved(self, old: str, new: str | None):
            """The 开始测定日期 of a batch follows the name of its task."""
            if batches.rename(old, new, self.app.station):
                settings.save(self.app.station)
            self.app.monitor.show_farm()

        def save_task(self):
            from tkinter import messagebox

            from tidypptsdd import schedule

            old = self.selected()
            entry = self.config.schedule(old or "")
            if not is_farm_task(entry):
                return super().save()
            try:
                name = schedule.check_schedule_name(self.v["name"].get())
                new = make_entry(name, self.v["time"].get().strip(), entry.get("farm", ""),
                                 self.site_rows.get(), entry.get("browser", "edge"))
                if entry.get("paused"):  # stays paused
                    new["paused"] = entry["paused"]
                check_entry(new, self.config)
                register(new)
                if name != old:
                    schedule.unschedule(old)
                self.config.set_schedule(new, old_name=old)
                self.config.save()
            except (ValueError, RuntimeError, OSError) as error:
                messagebox.showwarning("没有保存", str(error), parent=self.win)
                return
            self.reload()
            self.tree.selection_set(name)

    return ScheduleDialog


if __name__ == "__main__":  # pragma: no cover
    sys.exit(run(sys.argv[1:]))
