"""测定日期: the first (始测日期) and the last test day (结测日期) of each batch of a farm.

A daily task of one site is one batch, called as the task (its 名称, such as batch1). A 按场定时
task has a batch in each of its rows: several for one site, or one batch in several sites. Its
stations are those that the task downloads. station.json keeps the dates, by the name of the
task (unique, also between farms), and by task/batch for a batch with another name:

    "batch_starts": {"batch1": "2026-12-01", "一场全场/batch2": "2026-12-20"}
    "batch_ends": {"batch1": "2027-03-10"}

A batch with the same name in two tasks of a farm is one batch.

The monitor and 导出合并数据 leave out the data of a station before the first and after the last
day of its batch; a batch that has ended gives no alerts. When a station is in several tasks
(batches that followed each other), tidypptsdm takes the one of the day that is monitored.
"""

from __future__ import annotations

import datetime as dt
import re

from . import groups, settings
from .datepick import date_field
from .scale import px

KEY, ENDS = "batch_starts", "batch_ends"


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


def rows_of(task: dict) -> list[tuple[str, str, str]]:
    """(batch, site, stations or groups) of a daily task. Rows from before 0.3.4 have no batch
    of their own: theirs is the task."""
    return [(row.get("batch") or task.get("name", ""), row.get("profile", ""), row.get("locations", ""))
            for row in (task.get("sites") or [{**task, "batch": ""}])]


def key_of(task: str, batch: str) -> str:
    return task if batch == task else f"{task}/{batch}"


def _rows(farm: str, schedules: list[dict], s: dict):
    """(task, batch, site, stations or groups) of every row for a site of the farm."""
    for task in schedules:
        for batch, site, locations in rows_of(task):
            if task.get("name") and settings.farm_of(site, s) == farm:
                yield task, batch, site, locations


def tasks_of(farm: str, schedules: list[dict], s: dict) -> dict[str, list[str]]:
    """The batches of a farm: {batch: the stations or groups that are downloaded for it}."""
    out: dict[str, list[str]] = {}
    for _, batch, _, locations in _rows(farm, schedules, s):
        out.setdefault(batch, []).append(locations)
    return out


def running(farm: str, schedules: list[dict], s: dict) -> set[str]:
    """The batches with a task that is not paused."""
    return {batch for task, batch, *_ in _rows(farm, schedules, s) if not task.get("paused")}


def of_farm(farm: str, schedules: list[dict], s: dict, key: str = KEY) -> dict[str, str]:
    """The first (or with key=ENDS the last) days that are set, {batch: day}, in the order of the tasks."""
    dates, out = s.get(key) or {}, {}
    for task, batch, *_ in _rows(farm, schedules, s):
        if day := dates.get(key_of(task["name"], batch)):
            out.setdefault(batch, day)
    return out


def with_dates(farm: str, schedules: list[dict], s: dict) -> set[str]:
    """The batches with a first or a last day."""
    return {*of_farm(farm, schedules, s), *of_farm(farm, schedules, s, ENDS)}


def set_dates(farm: str, dates: dict[str, str], schedules: list[dict], s: dict, key: str = KEY) -> None:
    """{batch: day}; '' takes the date away; batches that are not named stay as they are."""
    new = dict(s.get(key) or {})
    for task, batch, *_ in _rows(farm, schedules, s):
        if batch in dates:
            new[key_of(task["name"], batch)] = dates[batch]
    s[key] = {name: day for name, day in new.items() if day}


def follow(old: dict, new: dict | None, s: dict, came_from: dict[str, str] | None = None) -> bool:
    """A task was changed, or deleted (new = None): the dates go with its batches.
    came_from: {batch now: its name before}. True when a date changed."""
    return any([_follow(old, new, s, came_from or {}, key) for key in (KEY, ENDS)])     # both, always


def _follow(old: dict, new: dict | None, s: dict, came_from: dict[str, str], key: str) -> bool:
    dates = dict(s.get(key) or {})
    before = {batch: dates.pop(key_of(old["name"], batch), "") for batch in {batch for batch, _, _ in rows_of(old)}}
    for batch, _, _ in rows_of(new) if new else ():
        origin = came_from.get(batch) or ("" if batch in came_from.values() else batch)
        if before.get(origin):
            dates[key_of(new["name"], batch)] = before[origin]
    changed = dates != (s.get(key) or {})
    s[key] = dates
    return changed


def stations_of(batch: str, farm: str, config, s: dict) -> list[str]:
    """The stations of a batch of the farm; a group is that of the row's site."""
    from tidypptsdd.downloader import parse_locations

    return list(dict.fromkeys(station for _, name, site, text in _rows(farm, config.schedules, s) if name == batch
                              for station in parse_locations(text, groups.for_site(site, config, s))))


def station_dates(farm: str, config, s: dict) -> tuple[dict[str, list[tuple]], list[str]]:
    """{station: [(first, last test day or None), ...]} for run_monitor(test_dates=), and what
    could not be used. All batches of a station count, also one without dates that follows
    another; a station without any date is left out."""
    out: dict[str, list[tuple]] = {}
    problems = []
    starts, ends = (of_farm(farm, config.schedules, s, key) for key in (KEY, ENDS))
    for name in tasks_of(farm, config.schedules, s):
        days = (starts.get(name) or None, ends.get(name) or None)
        try:
            for station in stations_of(name, farm, config, s):
                out.setdefault(station, []).append(days)
        except ValueError as error:
            if any(days):
                problems.append(f"⚠ 批次“{name}”的测定日期（{span_text(*days)}）没有用上：{error}")
    return {station: x for station, x in out.items() if any(map(any, x))}, problems


def span_text(start: str | None, end: str | None) -> str:
    return f"{start} 至 {end}" if start and end else f"{start} 起" if start else f"到 {end}" if end else ""


def short_text(farm: str, schedules: list[dict], s: dict) -> str:
    starts, ends = (of_farm(farm, schedules, s, key) for key in (KEY, ENDS))
    return "　".join(f"{b} {span_text(starts.get(b), ends.get(b))}" for b in tasks_of(farm, schedules, s)
                    if b in starts or b in ends) or "没有设置，所有批次都按监控天数"


class BatchDates:
    """批次 | 始测日期 | 结测日期 | 测定站, one row per batch of the daily download tasks of the farm."""

    SHOWN = 9    # rows; more of them scroll

    def __init__(self, app, farm: str, on_save):
        tk, ttk = app.tk, app.ttk
        self.app, self.farm, self.on_save = app, farm, on_save
        self.vars: dict[str, object] = {}     # 始测日期
        self.ends: dict[str, object] = {}
        self.win = win = tk.Toplevel(app.root)
        win.title(f"测定日期：{farm}")
        win.transient(app.root)
        win.minsize(620, 260)
        frame = ttk.Frame(win, padding=16)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="只监控和导出始测日期到结测日期（含这两天）的数据；留空 = 不限制。结测以后不再监控，也不报警。\n"
                              "一台测定站先后有几批时，各批的数据按日期分开。定时下载后的自动监控也按这里的日期。",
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
        active = running(self.farm, config.schedules, self.app.station)
        for name in tasks_of(self.farm, config.schedules, self.app.station):
            try:
                text = station_summary(stations_of(name, self.farm, config, self.app.station))
            except ValueError as error:
                text = f"⚠ {error}"
            rows.append((name, text + ("" if name in active else "（定时已暂停）")))
        return rows

    def draw(self):
        tk, ttk = self.app.tk, self.app.ttk
        for child in self.area.winfo_children():
            child.destroy()
        rows = self.batches()
        starts, ends = (of_farm(self.farm, self.app.config.schedules, self.app.station, key) for key in (KEY, ENDS))
        self.vars = {name: self.vars.get(name) or tk.StringVar(value=starts.get(name, "")) for name, _ in rows}
        self.ends = {name: self.ends.get(name) or tk.StringVar(value=ends.get(name, "")) for name, _ in rows}
        if not rows:
            ttk.Label(self.area, text="这个场还没有定时下载任务。请先在“数据下载”页签点“添加定时…”，每批建一个任务，或者在按场定时里每批写一行。").pack(anchor="w")
            return
        table = self.area
        if len(rows) > self.SHOWN:
            canvas = tk.Canvas(self.area, height=px(self.SHOWN * 34), highlightthickness=0,
                               background=ttk.Style().lookup("TFrame", "background"))
            bar = ttk.Scrollbar(self.area, command=canvas.yview)
            canvas.configure(yscrollcommand=bar.set)
            bar.pack(side="right", fill="y")
            canvas.pack(side="left", fill="both", expand=True)
            table = ttk.Frame(canvas)
            canvas.create_window(0, 0, window=table, anchor="nw")
            table.bind("<Configure>", lambda e: canvas.configure(scrollregion=(0, 0, e.width, e.height),
                                                                width=e.width))
        for column, text in enumerate(("批次", "始测日期", "结测日期", "", "测定站")):
            ttk.Label(table, text=text, style="Section.TLabel").grid(row=0, column=column, sticky="w", padx=(0, 16))
        for i, (name, text) in enumerate(rows, 1):
            var, end, hint = self.vars[name], self.ends[name], tk.StringVar()

            def update(*_, var=var, end=end, hint=hint):
                hint.set(self.hint(var.get(), end.get()))

            var.trace_add("write", update)
            end.trace_add("write", update)
            update()
            ttk.Label(table, text=name).grid(row=i, column=0, sticky="w", padx=(0, 16), pady=4)
            date_field(table, var, empty="不限制").grid(row=i, column=1, sticky="w", padx=(0, 16), pady=4)
            date_field(table, end, empty="还没结测").grid(row=i, column=2, sticky="w", pady=4)
            ttk.Label(table, textvariable=hint, style="Hint.TLabel", width=20).grid(row=i, column=3, sticky="w", padx=8)
            ttk.Label(table, text=text, style="Muted.TLabel").grid(row=i, column=4, sticky="w")

    @staticmethod
    def hint(text: str, last: str = "") -> str:
        try:
            day, end = parse_day(text), parse_day(last)
        except ValueError:
            return "⚠ 如 2026-12-20"
        if day and end and end < day:
            return "⚠ 结测在始测之前"
        if end and (over := (dt.date.today() - dt.date.fromisoformat(end)).days) > 0:
            return f"已结测 {over} 天"
        if not day:
            return "监控到结测日期" if end else "全部监控"
        n = (dt.date.today() - dt.date.fromisoformat(day)).days
        return f"今天是第 {n + 1} 天" if n >= 0 else f"{-n} 天后开始，先不监控"

    def manage_tasks(self):
        window = self.app.manage_schedules().win
        window.bind("<Destroy>", lambda e: self.win.winfo_exists() and self.draw() if e.widget is window else None)

    def save(self):
        from tkinter import messagebox

        starts, ends = {}, {}
        for name, var in self.vars.items():
            try:
                starts[name], ends[name] = parse_day(var.get()), parse_day(self.ends[name].get())
                if starts[name] and ends[name] and ends[name] < starts[name]:
                    raise ValueError(f"结测日期 {ends[name]} 在始测日期 {starts[name]} 之前。")
            except ValueError as error:
                messagebox.showwarning("没有保存", f"批次“{name}”：{error}", parent=self.win)
                return
        set_dates(self.farm, starts, self.app.config.schedules, self.app.station)
        set_dates(self.farm, ends, self.app.config.schedules, self.app.station, ENDS)
        settings.save(self.app.station)
        self.win.destroy()
        self.on_save()
