"""开始测定日期: the first test day of each batch of a farm.

A batch is a daily download task (its 名称, such as batch1); its stations are those that the
task downloads. The names of tasks are unique, also between farms. station.json keeps the dates:

    "batch_starts": {"batch1": "2026-12-01", "batch2": "2026-12-20"}

The monitor leaves out the data of a station before the date of its batch. When a station
is in several tasks (batches that followed each other), tidypptsdm takes the last date up
to the day that is monitored.
"""

from __future__ import annotations

import datetime as dt
import re

from . import settings

KEY = "batch_starts"


def parse_day(text: str) -> str:
    """'2026-12-20', '2026/12/20' or '20261220' -> '2026-12-20'; '' stays ''."""
    text = text.strip()
    if not text:
        return ""
    found = re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", text) or re.fullmatch(r"(\d{4})(\d\d)(\d\d)", text)
    try:
        return dt.date(*map(int, found.groups())).isoformat()
    except (AttributeError, ValueError):
        raise ValueError(f"日期“{text}”不对，请写成 2026-12-20 这样。") from None


def tasks_of(farm: str, schedules: list[dict], s: dict) -> dict[str, list[str]]:
    """The batches of a farm: {task: the stations or groups it downloads there}."""
    out: dict[str, list[str]] = {}
    for task in schedules:
        for site in task.get("sites") or [task]:
            if task.get("name") and settings.farm_of(site.get("profile", ""), s) == farm:
                out.setdefault(task["name"], []).append(site.get("locations", ""))
    return out


def of_farm(farm: str, schedules: list[dict], s: dict) -> dict[str, str]:
    """The dates that are set, {task: day}, in the order of the tasks."""
    dates = s.get(KEY) or {}
    return {name: dates[name] for name in tasks_of(farm, schedules, s) if dates.get(name)}


def set_dates(dates: dict[str, str], s: dict) -> None:
    """'' takes the date of a batch away; batches that are not named stay as they are."""
    s[KEY] = {name: day for name, day in {**(s.get(KEY) or {}), **dates}.items() if day}


def rename(old: str, new: str | None, s: dict) -> bool:
    """A task got another name, or was deleted (new = None). True when a date changed."""
    dates = s.get(KEY) or {}
    if old not in dates:
        return False
    set_dates({old: "", **({new: dates[old]} if new else {})}, s)
    return True


def stations_of(locations: list[str], groups: dict[str, str]) -> list[str]:
    from tidypptsdd.downloader import parse_locations

    return list(dict.fromkeys(station for text in locations for station in parse_locations(text, groups)))


def station_starts(farm: str, config, s: dict) -> tuple[dict[str, list[str]], list[str]]:
    """The dates of each station, for run_monitor(start_dates=), and what could not be used."""
    out: dict[str, list[str]] = {}
    problems = []
    tasks = tasks_of(farm, config.schedules, s)
    for name, day in of_farm(farm, config.schedules, s).items():
        try:
            for station in stations_of(tasks[name], config.groups):
                out.setdefault(station, []).append(day)
        except ValueError as error:
            problems.append(f"⚠ 批次“{name}”的开始测定日期 {day} 没有用上：{error}")
    return out, problems


def short_text(farm: str, schedules: list[dict], s: dict) -> str:
    starts = of_farm(farm, schedules, s)
    return "　".join(f"{g} {d}" for g, d in starts.items()) if starts else "没有设置，所有批次都按监控天数"


class BatchDates:
    """批次 | 开始测定日期 | 测定站, one row per daily download task of the farm."""

    SHOWN = 9    # rows; more of them scroll

    def __init__(self, app, farm: str, on_save):
        tk, ttk = app.tk, app.ttk
        self.app, self.farm, self.on_save = app, farm, on_save
        self.vars: dict[str, object] = {}
        self.win = win = tk.Toplevel(app.root)
        win.title(f"开始测定日期：{farm}")
        win.transient(app.root)
        win.minsize(620, 260)
        frame = ttk.Frame(win, padding=16)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="开始测定日期之前的数据不监控；留空 = 按监控天数全部监控。批次就是定时下载任务的名称。\n"
                              "一台测定站在几个批次里时，用最近开始的一个。定时下载后的自动监控也按这里的日期。",
                  style="Muted.TLabel", justify="left").pack(anchor="w", pady=(0, 10))
        buttons = ttk.Frame(frame)
        buttons.pack(side="bottom", fill="x", pady=(14, 0))
        ttk.Button(buttons, text="所有定时任务…", command=self.manage_tasks).pack(side="left")
        ttk.Button(buttons, text="取消", command=win.destroy).pack(side="right")
        ttk.Button(buttons, text="保存", style="Accent.TButton", command=self.save).pack(side="right", padx=8)
        self.area = ttk.Frame(frame)
        self.area.pack(fill="both", expand=True)
        self.draw()

    def batches(self) -> list[tuple[str, str]]:
        """Each batch and what it says about its stations."""
        from tidypptsdd.gui import station_summary

        config, rows = self.app.config, []
        for name, locations in tasks_of(self.farm, config.schedules, self.app.station).items():
            try:
                text = station_summary(stations_of(locations, config.groups))
            except ValueError as error:
                text = f"⚠ {error}"
            rows.append((name, text + ("（定时已暂停）" if config.schedule(name).get("paused") else "")))
        return rows

    def draw(self):
        tk, ttk = self.app.tk, self.app.ttk
        for child in self.area.winfo_children():
            child.destroy()
        rows = self.batches()
        saved = of_farm(self.farm, self.app.config.schedules, self.app.station)
        self.vars = {name: self.vars.get(name) or tk.StringVar(value=saved.get(name, "")) for name, _ in rows}
        if not rows:
            ttk.Label(self.area, text="这个场还没有定时下载任务。请先在“数据下载”页签点“添加定时…”，每批建一个任务，名称写批次。").pack(anchor="w")
            return
        table = self.area
        if len(rows) > self.SHOWN:
            canvas = tk.Canvas(self.area, height=self.SHOWN * 34, highlightthickness=0,
                               background=ttk.Style().lookup("TFrame", "background"))
            bar = ttk.Scrollbar(self.area, command=canvas.yview)
            canvas.configure(yscrollcommand=bar.set)
            bar.pack(side="right", fill="y")
            canvas.pack(side="left", fill="both", expand=True)
            table = ttk.Frame(canvas)
            canvas.create_window(0, 0, window=table, anchor="nw")
            table.bind("<Configure>", lambda e: canvas.configure(scrollregion=(0, 0, e.width, e.height),
                                                                width=e.width))
        for column, text in enumerate(("批次", "开始测定日期", "", "测定站")):
            ttk.Label(table, text=text, style="Section.TLabel").grid(row=0, column=column, sticky="w", padx=(0, 16))
        for i, (name, text) in enumerate(rows, 1):
            var, hint = self.vars[name], tk.StringVar()

            def update(*_, var=var, hint=hint):
                hint.set(self.hint(var.get()))

            var.trace_add("write", update)
            update()
            ttk.Label(table, text=name).grid(row=i, column=0, sticky="w", padx=(0, 16), pady=4)
            ttk.Entry(table, textvariable=var, width=12).grid(row=i, column=1, sticky="w", pady=4)
            ttk.Label(table, textvariable=hint, style="Hint.TLabel", width=18).grid(row=i, column=2, sticky="w", padx=8)
            ttk.Label(table, text=text, style="Muted.TLabel").grid(row=i, column=3, sticky="w")

    @staticmethod
    def hint(text: str) -> str:
        try:
            day = parse_day(text)
        except ValueError:
            return "⚠ 如 2026-12-20"
        if not day:
            return "全部监控"
        n = (dt.date.today() - dt.date.fromisoformat(day)).days
        return f"今天是第 {n + 1} 天" if n >= 0 else f"{-n} 天后开始，先不监控"

    def manage_tasks(self):
        window = self.app.manage_schedules().win
        window.bind("<Destroy>", lambda e: self.win.winfo_exists() and self.draw() if e.widget is window else None)

    def save(self):
        from tkinter import messagebox

        starts = {}
        for name, var in self.vars.items():
            try:
                starts[name] = parse_day(var.get())
            except ValueError as error:
                messagebox.showwarning("没有保存", f"批次“{name}”：{error}", parent=self.win)
                return
        set_dates(starts, self.app.station)
        settings.save(self.app.station)
        self.win.destroy()
        self.on_save()
