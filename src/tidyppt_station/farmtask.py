"""按场定时: one daily task that downloads every site of a farm in turn, then monitors it.

The task is kept with the other daily tasks in config.json (tidypptsdd's list), with
two more keys:

    {"name": "一场全场", "time": "07:30", "browser": "edge", "farm": "一场",
     "sites": [{"profile": "一场", "batch": "batch1", "locations": "一区一栋"},
               {"profile": "一场", "batch": "batch2", "locations": "一区二栋"},
               {"profile": "一场-西区", "batch": "batch2", "locations": "二区三栋"}],
     "profile": "一场", "locations": "一场：batch1（一区一栋）、batch2（一区二栋）　一场-西区：batch2（二区三栋）",
     "download_path": ""}

Each row is a batch at a site; the rows of one site are downloaded together, with one login.
("profile" and "locations" only fill the columns of 所有定时任务.) Windows runs
`tidyppt-station.exe run --days-ago 1 --log <name> --farm-task <name>`.
"""

from __future__ import annotations

import datetime as dt
import re
import sys
from contextlib import nullcontext
from pathlib import Path

from . import fill, groups, runlog, settings
from .scale import px

FARM_ARG = "--farm-task"


def is_farm_task(entry: dict | None) -> bool:
    return bool(entry and entry.get("sites"))


def by_site(rows: list[dict]) -> dict[str, list[dict]]:
    """The rows of each site, in the order of the download."""
    out: dict[str, list[dict]] = {}
    for row in rows:
        out.setdefault(row["profile"], []).append(row)
    return out


def rows_text(rows: list[dict]) -> str:
    """batch1（一区一栋）、一区二栋"""
    return "、".join(row["locations"] if row.get("batch") in (None, "", row["locations"])
                    else f"{row['batch']}（{row['locations']}）" for row in rows)


def summary(sites: list[dict]) -> str:
    return "　".join(f"{site}：{rows_text(rows)}" for site, rows in by_site(sites).items())


def make_entry(name: str, time: str, farm: str, sites: list[dict], browser: str) -> dict:
    sites = [{"profile": s["profile"], **({"batch": s["batch"]} if s.get("batch") else {}),
              "locations": s["locations"].strip()} for s in sites]
    return {"name": name, "time": time, "farm": farm, "sites": sites, "profile": sites[0]["profile"],
            "locations": summary(sites), "download_path": "", "browser": browser}


def check_entry(entry: dict, config) -> None:
    """ValueError with the reason when the task could not run."""
    from tidypptsdd.downloader import parse_locations

    if not entry["sites"]:
        raise ValueError("这个场还没有站点。")
    seen: dict[tuple[str, str], str] = {}        # (site, station) -> batch
    for site in entry["sites"]:
        profile, batch = config.profile(site["profile"]), site.get("batch") or entry["name"]
        if profile is None:
            raise ValueError(f"没有站点“{site['profile']}”。")
        if not site["locations"]:
            raise ValueError(f"请填写站点“{site['profile']}”的测定站或分组。")
        try:
            stations = parse_locations(site["locations"], groups.for_site(site["profile"], config))
        except ValueError as error:
            raise ValueError(f"站点“{site['profile']}”：{error}") from error
        for station in stations:
            if (site["profile"], station) in seen:
                raise ValueError(f"站点“{site['profile']}”的测定站 {station} 写了两次"
                                 f"（批次“{seen[site['profile'], station]}”和“{batch}”），请只留一处。")
            seen[site["profile"], station] = batch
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
    fills: list[tuple] = []             # (Fill, job): the older files, after the monitor
    with handle:
        if not is_farm_task(entry):
            log(f"错误：没有名为 {args.task} 的按场定时任务。")
            return 2
        root = config.download_path
        farm = entry.get("farm") or settings.farm_of(entry["sites"][0]["profile"], s)
        record = _record(entry, farm, config, s, root, start, end, tried)
        sites = by_site(entry["sites"])
        names = "、".join(sites)
        log(f"按场定时：场“{farm}”，依次下载 {names}（{start}{'' if end == start else ' 至 ' + end}）。")
        for i, (name, rows) in enumerate(sites.items(), 1):
            log(f"—— 站点 {i}/{len(sites)}：{name}（{rows_text(rows)}）——")
            if config.profile(name) is None:
                log(f"✗ 站点“{name}”不存在，跳过。")
                totals["fail"] += 1
                continue
            if not root:
                log("错误：还没有设置数据文件夹。")
                return 2
            config.active_profile = name
            config.locations = _usable(rows, groups.for_site(name, config, s), log, totals)
            if not config.locations:
                continue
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
                more = fill.make(name, config, s, start) if args.catch_up is None and not args.start else None
                with more.first() if more else nullcontext():
                    ok, empty, failures = run_download(job, log)
                if more:
                    fills.append((more, job))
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
            if settings.covers_yesterday(end):
                settings.mark_downloaded(name)
        if done_sites and settings.covers_yesterday(end):
            settings.mark_downloaded(done_sites[0], args.task)
        # follow_task in the window ends at the line that starts with 完成。
        log(f"完成。{len(done_sites)}/{len(sites)} 个站点，有数据 {totals['ok']} 个，"
            f"无数据 {totals['empty']} 个，失败 {totals['fail']} 个。")
    from .cli import _monitor, _retry, needs_monitor, notify_failure

    code = 2 if not done_sites else 1 if totals["fail"] else 0
    again = _retry(log_name, argv, tried) if code and log_name == args.task else ""
    ended = (record.end(lines, retry=again) if record else None) or {}
    if code and log_name == args.task and not again:
        notify_failure(args.task, ended, tried)
    result = 0
    gave_up = code == 2 and log_name == args.task and not again     # the last try: the farm is monitored without it
    if gave_up:
        settings.mark_gave_up(args.task, list(sites))
    if (not args.no_monitor and s["monitor_after_download"]
            and (gave_up or done_sites and not (tried and not needs_monitor(farm, ended)))):
        result = _monitor(farm, (done_sites or list(sites))[0], args.config, log_name, append=True, after_download=True, how="自动",
                          got=done_sites)
    if any(more.later for more, _ in fills):
        handle, log = sdd_cli._open_log(log_name, append=True)
        with handle:
            for more, job in fills:
                if not more.rest(job, log, fill.record("重试" if tried else "定时", args.task, farm, more.site, job, again),
                                 fill.until(again)):
                    break
    return code or result


def _usable(rows: list[dict], known: dict, log, totals: dict) -> str:
    """The stations of all batches of a site; one that cannot be read does not stop the others."""
    from tidypptsdd.downloader import parse_locations

    good = []
    for row in rows:
        try:
            parse_locations(row["locations"], known)
            good.append(row["locations"])
        except ValueError as error:
            log(f"✗ 站点“{row['profile']}”没有下载：{error}" if len(rows) == 1 else
                f"✗ 批次“{row.get('batch') or row['locations']}”没有下载：{error}")
            totals["fail"] += 1
    return " ".join(good)


@runlog.quiet
def _record(entry: dict, farm: str, config, s: dict, root, start: str, end: str, tried: int):
    from tidypptsdd.downloader import date_range

    sites = {site: (settings.raw_folder(root or "", site, s),
                    list(dict.fromkeys(st for row in rows for st in runlog.expand(row["locations"], groups.for_site(site, config, s)))))
             for site, rows in by_site(entry["sites"]).items()}
    return runlog.Download("重试" if tried else "定时", entry["name"], farm, sites, date_range(start, end))


# ---------------------------------------------------------------------- window

class SiteRows:
    """站点 | 批次 | 测定站或分组 | 顺序: the sites of a farm in the order of the download, each
    with a row for every batch."""

    def __init__(self, app, parent, height: int = 340):
        """height: of the rows; more of them scroll."""
        self.app, self.height = app, px(height)
        self.sites: list[dict] = []          # {"profile", "rows": [{"batch", "var", "was", "auto"}]}
        tk, ttk = app.tk, app.ttk
        self.frame = ttk.Frame(parent)
        self.canvas = tk.Canvas(self.frame, highlightthickness=0, height=10,
                                background=ttk.Style().lookup("TFrame", "background"))
        self.bar = ttk.Scrollbar(self.frame, command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.bar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.table = ttk.Frame(self.canvas)
        self.table.columnconfigure(2, weight=1)
        self.inside = self.canvas.create_window(0, 0, window=self.table, anchor="nw")
        self.table.bind("<Configure>", lambda e: self.fit())
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self.inside, width=e.width))

    @property
    def rows(self) -> list[dict]:
        return [row for site in self.sites for row in site["rows"]]

    def set(self, rows: list[dict]):
        self.sites = []
        for given in rows:
            site = next((s for s in self.sites if s["profile"] == given["profile"]), None)
            if site is None:
                site = {"profile": given["profile"], "rows": []}
                self.sites.append(site)
            site["rows"].append(self.new_row(site, given.get("batch", ""), given.get("locations", "")))
        self.draw()

    def new_row(self, site: dict, batch: str = "", locations: str = "") -> dict:
        """The batch is called as its first station or group until it is given another name. 2栋 of
        a second site is 二区2栋: batches of the same name are one batch."""
        tk = self.app.tk
        row = {"batch": tk.StringVar(value=batch), "var": tk.StringVar(value=locations), "was": batch, "auto": ""}

        def name(*_):
            if row["batch"].get().strip() in ("", row["auto"]):
                name = first_of(row["var"].get())
                taken = {other["batch"].get().strip() for s in self.sites if s is not site for other in s["rows"]}
                row["auto"] = site["profile"] + name if name and name in taken else name
                row["batch"].set(row["auto"])

        row["var"].trace_add("write", name)
        name()
        return row

    def get(self) -> list[dict]:
        return [{"profile": site["profile"], "batch": row["batch"].get().strip() or first_of(row["var"].get()),
                 "locations": row["var"].get().strip()} for site in self.sites for row in site["rows"]]

    def came_from(self) -> dict[str, str]:
        """{batch: its name when the window opened}, for the dates that go with it."""
        return {now["batch"]: row["was"] for now, row in zip(self.get(), self.rows) if row["was"]}

    def move(self, i: int, step: int):
        j = i + step
        if 0 <= j < len(self.sites):
            self.sites[i], self.sites[j] = self.sites[j], self.sites[i]
            self.draw()

    def add(self, site: dict):
        site["rows"].append(self.new_row(site))
        self.draw()

    def remove(self, site: dict, row: dict):
        site["rows"].remove(row)
        self.draw()

    def fit(self):
        needed = self.table.winfo_reqheight()
        self.canvas.configure(height=min(needed, self.height), width=self.table.winfo_reqwidth(),
                              scrollregion=(0, 0, 1, needed))
        if needed > self.height:
            self.bar.pack(side="right", fill="y", before=self.canvas)
        else:
            self.bar.pack_forget()
            self.canvas.yview_moveto(0)

    def scroll(self, event):
        if self.bar.winfo_ismapped():
            self.canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")
        return "break"                       # and a list keeps its choice

    def draw(self):
        ttk, f = self.app.ttk, self.table
        for child in f.winfo_children():
            child.destroy()
        for column, text in ((0, "站点"), (1, "批次"), (2, "测定站或分组"), (4, "顺序")):
            ttk.Label(f, text=text, style="Section.TLabel").grid(row=0, column=column, sticky="w",
                                                                 padx=(8 if column else 0, 0))
        r = 1
        for i, site in enumerate(self.sites):
            ttk.Label(f, text=site["profile"]).grid(row=r, column=0, sticky="w", pady=(6, 0))
            buttons = ttk.Frame(f)
            buttons.grid(row=r, column=4, sticky="w", padx=(8, 0), pady=(6, 0))
            ttk.Button(buttons, text="↑", width=3, style="Small.TButton",
                       command=lambda i=i: self.move(i, -1)).pack(side="left")
            ttk.Button(buttons, text="↓", width=3, style="Small.TButton",
                       command=lambda i=i: self.move(i, 1)).pack(side="left", padx=(4, 0))
            for row in site["rows"]:
                self.draw_row(r, site, row)
                r += 2
            ttk.Button(f, text="＋ 加一批", style="Small.TButton", command=lambda s=site: self.add(s)).grid(
                row=r, column=1, sticky="w", padx=(8, 0), pady=(4, 6))
            r += 1
        for widget in (self.canvas, f, *f.winfo_children()):
            widget.bind("<MouseWheel>", self.scroll)

    def draw_row(self, r: int, site: dict, row: dict):
        from tidypptsdd.downloader import parse_locations
        from tidypptsdd.gui import station_summary

        ttk, f = self.app.ttk, self.table
        ttk.Entry(f, textvariable=row["batch"], width=14).grid(row=r, column=1, sticky="w", padx=(8, 0), pady=(6, 0))
        ttk.Combobox(f, textvariable=row["var"], values=self.app.groups_of(site["profile"])).grid(
            row=r, column=2, sticky="ew", padx=(8, 0), pady=(6, 0))
        if len(site["rows"]) > 1:
            ttk.Button(f, text="去掉", style="Small.TButton", command=lambda: self.remove(site, row)).grid(
                row=r, column=3, sticky="w", padx=(8, 0), pady=(6, 0))
        if "hint" not in row:
            row["hint"] = hint = self.app.tk.StringVar()

            def update(*_):
                text = row["var"].get().strip()
                try:
                    hint.set(station_summary(parse_locations(
                        text, groups.for_site(site["profile"], self.app.config, self.app.station))) if text else "请填写测定站编号或分组")
                except ValueError as error:
                    hint.set(f"⚠ {error}")

            row["var"].trace_add("write", update)
            update()
        ttk.Label(f, textvariable=row["hint"], style="Hint.TLabel").grid(row=r + 1, column=2, columnspan=3, sticky="w",
                                                                        padx=(8, 0))


def first_of(locations: str) -> str:
    """The first station or group of what is typed: the name of a new task or batch."""
    return next(iter(re.split(r"[\s,，;；、]+", locations.strip())), "")


def farm_sites(app, farm: str, entry: dict | None = None) -> list[dict]:
    """The rows of a farm task: its saved ones first (in order), then the farm's other
    sites; the site on 数据下载 gets the 测定站 typed there."""
    from . import batches

    current, typed = app.v["profile"].get().strip(), app.v["locations"].get().strip()
    rows = [{"profile": site, "batch": batch, "locations": locations}
            for batch, site, locations in (batches.rows_of(entry) if is_farm_task(entry) else [])]
    known = {row["profile"] for row in rows}
    return rows + [{"profile": n, "batch": "", "locations": typed if n == current else ""}
                   for n in settings.sites_of(farm, app.profile_names(), app.station) if n not in known]


# ------------------------------------------------------------------ names of tasks

def free_name(config, name: str, site: str) -> str:
    """`name`, or a name like it that no task has yet."""
    taken = {t.get("name", "").casefold() for t in [*config.schedules, *config.alert_schedules]}
    tries = [name, f"{name}-{site}", *(f"{name}-{site}-{n}" for n in range(2, 100))]
    return next((t for t in tries if t.casefold() not in taken), name)


def may_use(config, name: str, parent) -> bool:
    """Whether a new task may have this name. Windows keeps one task per name, so another
    task of that name would be lost: that needs a yes."""
    from tkinter import messagebox

    task = config.schedule(name)
    if task:
        site = f"整个场“{task.get('farm', '')}”" if is_farm_task(task) else f"站点“{task.get('profile', '')}”"
        return messagebox.askyesno(
            "已经有这个名称", f"已经有定时任务“{name}”：每天 {task.get('time', '')}，{site}，{task.get('locations', '')}。\n\n"
            "要用新的设置替换它吗？\n两个任务都要的话，请点“否”，再改一个名称。",
            parent=parent, icon="warning", default="no")
    return not_taken(config, name, "", parent)


def not_taken(config, name: str, old: str, parent) -> bool:
    """Whether the task `old` ("": a new one) can be called `name`; Windows takes A and a for the same."""
    from tkinter import messagebox

    other = next((t["name"] for t in [*config.schedules, *config.alert_schedules]
                  if t.get("name", "").casefold() == name.casefold() and t.get("name") != old), None)
    if other:
        messagebox.showwarning("名称已经用了", f"已经有定时任务“{other}”，请换一个名称。", parent=parent)
    return other is None


class AddFarmTask:
    """添加按场定时: name, time and the batches of each site of the farm, with their 测定站.
    When the farm has a task of this name, the window shows it, to be changed."""

    def __init__(self, app, farm: str, name: str, time: str):
        tk, ttk = app.tk, app.ttk
        self.app, self.farm = app, farm
        self.win = win = tk.Toplevel(app.root)
        win.title(f"按场定时：{farm}")
        win.transient(app.root)
        win.minsize(820, 380)
        known = app.config.schedule(name)
        known = known if is_farm_task(known) and known.get("farm") == farm else None
        self.shown = known["name"] if known else ""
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
        if known:
            ttk.Label(frame, text=f"已经有定时任务“{name}”，下面是它现在的设置，可以直接修改；要另外建一个，请改名称。",
                      style="Hint.TLabel").pack(anchor="w", pady=(8, 0))
        box = ttk.LabelFrame(frame, text=f"场“{farm}”的站点（按顺序下载）", padding=8)
        box.pack(fill="x", pady=(10, 0))
        self.rows = SiteRows(app, box)
        self.rows.set(farm_sites(app, farm, known))
        self.rows.frame.pack(fill="x")
        ttk.Label(frame, text="一个站点有几个批次时，点“加一批”，每批写自己的测定站；几个站点写同一个批次名，就算同一批。\n"
                              "全部站点下完后监控一次；某个站点失败不影响后面的站点，失败的站点写在日志里。\n"
                              "每个站点都要勾选“记住密码”。数据存到各站点自己的原始数据文件夹。",
                  style="Muted.TLabel", justify="left").pack(anchor="w", pady=(10, 0))
        buttons = ttk.Frame(frame)
        buttons.pack(fill="x", side="bottom", pady=(12, 0))
        ttk.Button(buttons, text="取消", command=win.destroy).pack(side="right")
        ttk.Button(buttons, text="保存修改" if known else "添加定时", style="Accent.TButton", command=self.add).pack(side="right", padx=8)

    def add(self):
        from tkinter import messagebox

        from tidypptsdd import schedule

        from . import batches

        app = self.app
        try:
            name = schedule.check_schedule_name(self.name.get())
            time = self.time.get().strip()
            entry = make_entry(name, time, self.farm, self.rows.get(), app.v["browser"].get())
            check_entry(entry, app.config)
            if name != self.shown and not may_use(app.config, name, self.win):
                return
            register(entry)
            replaced = app.config.schedule(name)
            app.config.set_schedule(entry)
            app.config.save()
            if replaced and batches.follow(replaced, entry, app.station,
                                           self.rows.came_from() if name == self.shown else None):
                settings.save(app.station)
        except (ValueError, RuntimeError, OSError) as error:
            messagebox.showwarning("没有设置定时", str(error), parent=self.win)
            return
        self.win.destroy()
        app.refresh_schedule_count()
        order = "，".join(f"{site}：{rows_text(rows)}" for site, rows in by_site(entry["sites"]).items())
        app.append(f"已{'更新' if replaced else '添加'}定时任务“{name}”：每天 {time} 依次下载 {order}，"
                   f"全部下完后监控场“{self.farm}”。")


def schedule_dialog_class():
    """所有定时任务 of tidypptsdd, which also shows and edits 按场定时 tasks."""
    from tidypptsdd import gui as sdd_gui

    from . import batches, theme

    class ScheduleDialog(sdd_gui.ScheduleDialog):
        def __init__(self, app):
            super().__init__(app)
            self.win.geometry("960x640")
            theme.align_headings(self.tree)
            self.tree.column("profile", width=110)
            self.edit = next(w for w in self.tree.master.winfo_children()
                             if w.winfo_class() == "TLabelframe")
            self.site_rows = SiteRows(app, self.edit, height=262)
            self.hidden: list = []
            self.v["profile"].trace_add("write", lambda *_: self.offer_groups())

        @property
        def config(self):
            """tidypptsdd's window reads config.groups: here those of the task's site."""
            return self.site_config

        @config.setter
        def config(self, config):
            self.site_config = groups.SiteConfig(config, lambda: self.v["profile"].get().strip())

        def offer_groups(self):
            self.locations_box.configure(values=self.app.groups_of(self.v["profile"].get().strip()))
            self.preview()

        def fill(self, status):
            super().fill(status)
            self.offer_groups()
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
                if entry:       # where it downloads to now (see cli._run_site)
                    self.v["download_path"].set(settings.task_folder(
                        self.v["download_path"].get(), self.app.data_root(), entry.get("profile", ""), self.app.station))
                self.site_rows.frame.grid_remove()

        def paused_text(self, entry):
            return super().paused_text(entry) + "填了始测日期的批次从始测日期补起。“全场下载完自动监控”不等暂停的任务。"

        def save(self):
            old, name = self.config.schedule(self.selected() or ""), self.v["name"].get().strip()
            before = self.config.schedules
            if not old or not not_taken(self.config, name, old["name"], self.win):
                return
            came_from = {name: old["name"]}
            if is_farm_task(old):
                came_from = {(name if batch == old["name"] else batch): was
                             for batch, was in self.site_rows.came_from().items()}
            self.save_task()
            if self.config.schedules is not before:       # a new list: it was saved
                self.moved(old, self.config.schedule(name), came_from)

        def delete(self):
            old = self.config.schedule(self.selected() or "")
            super().delete()
            if old and self.config.schedule(old["name"]) is None:
                self.moved(old, None)

        def moved(self, old: dict, new: dict | None, came_from: dict | None = None):
            """The 测定日期 follow the batches of a task."""
            if batches.follow(old, new, self.app.station, came_from):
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
                rows = [{**row, "batch": name if row["batch"] == old else row["batch"]}   # called as the task
                        for row in self.site_rows.get()]
                new = make_entry(name, self.v["time"].get().strip(), entry.get("farm", ""), rows,
                                 entry.get("browser", "edge"))
                if entry.get("paused"):  # stays paused
                    new["paused"] = entry["paused"]
                check_entry(new, self.app.config)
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
