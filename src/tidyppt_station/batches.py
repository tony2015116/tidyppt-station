"""开始测定日期: the first test day of each batch (a group of stations) of a farm.

The groups of tidypptsdd are the batches. station.json keeps the dates per farm, because
two farms may use the same group:

    "batch_starts": {"一场": {"batch1": "2026-12-01", "batch2": "2026-12-20"}}

The monitor leaves out the data of a station before the date of its batch. When a station
is in several groups (batches that followed each other), tidypptsdm takes the last date up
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


def of_farm(farm: str, s: dict) -> dict[str, str]:
    return (s.get(KEY) or {}).get(farm) or {}


def set_farm(farm: str, starts: dict[str, str], s: dict) -> None:
    dates = s.setdefault(KEY, {})
    dates[farm] = {group: day for group, day in starts.items() if day}
    if not dates[farm]:
        dates.pop(farm)


def rename_group(old: str, new: str | None, s: dict) -> bool:
    """A group got another name, or was deleted (new = None). True when a date changed."""
    changed = False
    for farm in list(s.get(KEY) or {}):
        starts = of_farm(farm, s)
        if old in starts:
            set_farm(farm, {new if g == old else g: d for g, d in starts.items() if g != old or new}, s)
            changed = True
    return changed


def station_starts(farm: str, groups: dict[str, str], s: dict) -> tuple[dict[str, list[str]], list[str]]:
    """The dates of each station, for run_monitor(start_dates=), and what could not be used."""
    from tidypptsdd.downloader import parse_locations

    out: dict[str, list[str]] = {}
    problems = []
    for group, day in of_farm(farm, s).items():
        try:
            if group not in groups:
                raise ValueError("没有这个分组")
            for station in parse_locations(groups[group], groups):
                out.setdefault(station, []).append(day)
        except ValueError as error:
            problems.append(f"⚠ 分组“{group}”的开始测定日期 {day} 没有用上：{error}")
    return out, problems


def short_text(farm: str, s: dict) -> str:
    starts = of_farm(farm, s)
    return "　".join(f"{g} {d}" for g, d in starts.items()) if starts else "没有设置，所有批次都按监控天数"


class BatchDates:
    """批次 | 开始测定日期 | 测定站, one row per group; those with data in the farm come first."""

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
        ttk.Label(frame, text="开始测定日期之前的数据不监控；留空 = 按监控天数全部监控。批次就是“数据下载”里的测定站分组。\n"
                              "一台测定站在几个批次里时，用最近开始的一个。定时下载后的自动监控也按这里的日期。",
                  style="Muted.TLabel", justify="left").pack(anchor="w", pady=(0, 10))
        buttons = ttk.Frame(frame)
        buttons.pack(side="bottom", fill="x", pady=(14, 0))
        ttk.Button(buttons, text="管理分组…", command=self.manage_groups).pack(side="left")
        ttk.Button(buttons, text="取消", command=win.destroy).pack(side="right")
        ttk.Button(buttons, text="保存", style="Accent.TButton", command=self.save).pack(side="right", padx=8)
        self.area = ttk.Frame(frame)
        self.area.pack(fill="both", expand=True)
        self.draw()

    def groups(self) -> list[tuple[str, str]]:
        """Each group and what it says about its stations."""
        from tidypptsdd.downloader import parse_locations
        from tidypptsdd.gui import station_summary

        app, first, others = self.app, [], []
        groups = app.config.groups
        there = settings.farm_stations(app.data_root(), self.farm, app.profile_names(), app.station)
        for name, spec in groups.items():
            try:
                stations = parse_locations(spec, groups)
            except ValueError as error:
                others.append((name, f"⚠ {error}"))
                continue
            here = there.intersection(stations)
            text = station_summary(stations) + ("" if here else "（这个场还没有它们的数据）")
            (first if here else others).append((name, text))
        return first + others

    def draw(self):
        tk, ttk = self.app.tk, self.app.ttk
        for child in self.area.winfo_children():
            child.destroy()
        rows = self.groups()
        saved = of_farm(self.farm, self.app.station)
        self.vars = {name: self.vars.get(name) or tk.StringVar(value=saved.get(name, "")) for name, _ in rows}
        if not rows:
            ttk.Label(self.area, text="还没有分组。点“管理分组…”，把同一批的测定站编成一组。").pack(anchor="w")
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

    def manage_groups(self):
        window = self.app.manage_groups().win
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
        set_farm(self.farm, starts, self.app.station)
        settings.save(self.app.station)
        self.win.destroy()
        self.on_save()
