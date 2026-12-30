"""导出合并数据…: which days, batches and stations of a farm go into the two CSV files.

The files are written by tidypptsdm (_export.py); this is the window that asks. 访问明细 is for
the R package tidypptsda, 每头猪每天 for Excel.
"""

from __future__ import annotations

from pathlib import Path

from . import batches, groups, settings
from .datepick import date_field
from .scale import px

OTHER = "不在批次里的测定站"


def station_of(file: Path) -> str:
    """…/NonEmptyCSVs/101/location101_….csv -> 101"""
    parts = file.parts
    return parts[len(parts) - parts[::-1].index("NonEmptyCSVs")]


def farm_batches(farm: str, config, s: dict) -> tuple[list, list[str]]:
    """The batches of the farm for tidypptsdm, and what could not be used."""
    from tidypptsdm._export import Batch

    starts, ends = (batches.of_farm(farm, config.schedules, s, key) for key in (batches.KEY, batches.ENDS))
    out, problems = [], []
    for name in batches.tasks_of(farm, config.schedules, s):
        try:
            out.append(Batch(name, batches.stations_of(name, farm, config, s), starts.get(name, ""),
                             ends.get(name, "")))
        except ValueError as error:
            problems.append(f"⚠ 批次“{name}”的测定站没有用上：{error}")
    return out, problems


class ExportDialog:
    """日期, 批次, 测定站 and what to write; on_export(options for export_zh) when 导出 is clicked."""

    SHOWN = 8    # batches; more of them scroll

    def __init__(self, app, farm: str, files: list[Path], on_export):
        from tidypptsdd.gui import station_summary

        tk, ttk = app.tk, app.ttk
        self.app, self.farm, self.on_export = app, farm, on_export
        self.batches, self.problems = farm_batches(farm, app.config, app.station)
        known = {station for batch in self.batches for station in batch.stations}
        others = sorted({station_of(f) for f in files} - known) if self.batches else []
        self.start, self.end, self.stations = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self.visits, self.days = tk.BooleanVar(value=True), tk.BooleanVar(value=True)
        self.split = tk.BooleanVar(value=False)
        self.tags = tk.StringVar(value="first")
        self.chosen = {b.name: tk.BooleanVar(value=True) for b in self.batches}
        if others:
            self.chosen[""] = tk.BooleanVar(value=True)

        self.win = win = tk.Toplevel(app.root)
        win.title(f"导出合并数据：{farm}")
        win.transient(app.root)
        win.resizable(False, False)
        body = ttk.Frame(win, padding=16)
        body.pack(fill="both", expand=True)
        body.columnconfigure(1, weight=1)
        ttk.Label(body, text="把全场各测定站、各天的数据合并成 CSV，不受“监控天数”限制，原始数据不改动。",
                  style="Muted.TLabel").grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 10))

        def field(row, label, widget):
            ttk.Label(body, text=label).grid(row=row, column=0, sticky="nw", padx=(0, 14), pady=6)
            widget.grid(row=row, column=1, sticky="ew", pady=6)

        def check(parent, text, hint, var):
            row = ttk.Frame(parent)
            row.pack(anchor="w", fill="x")
            ttk.Checkbutton(row, text=text, variable=var).pack(side="left")
            ttk.Label(row, text=hint, style="Muted.TLabel").pack(side="left", padx=(8, 0))

        days = ttk.Frame(body)
        date_field(days, self.start, empty="留空").pack(side="left")
        ttk.Label(days, text="到").pack(side="left", padx=8)
        date_field(days, self.end, empty="留空").pack(side="left")
        ttk.Label(days, text="留空 = 从始测日期到结测日期（没结测的到最后一个完整的一天）", style="Muted.TLabel").pack(side="left", padx=(10, 0))
        field(1, "日期", days)

        area = table = ttk.Frame(body)
        if len(self.chosen) > self.SHOWN:
            canvas = tk.Canvas(area, height=px(self.SHOWN * 25), highlightthickness=0,
                               background=ttk.Style().lookup("TFrame", "background"))
            bar = ttk.Scrollbar(area, command=canvas.yview)
            canvas.configure(yscrollcommand=bar.set)
            bar.pack(side="right", fill="y")
            canvas.pack(side="left", fill="both", expand=True)
            table = ttk.Frame(canvas)
            canvas.create_window(0, 0, window=table, anchor="nw")
            table.bind("<Configure>", lambda e: canvas.configure(scrollregion=(0, 0, e.width, e.height)))
        for batch in self.batches:
            check(table, batch.name, f"{station_summary(batch.stations)}　"
                  + (batches.span_text(batch.start, batch.end) or "没有设置测定日期"), self.chosen[batch.name])
        if others:
            check(table, OTHER, station_summary(others), self.chosen[""])
        if not self.batches:
            ttk.Label(area, text="这个场没有批次，导出全部测定站", style="Muted.TLabel").pack(anchor="w")
        field(2, "批次", area)

        stations = ttk.Frame(body)
        ttk.Entry(stations, textvariable=self.stations, width=28).pack(side="left")
        ttk.Label(stations, text="留空 = 所选批次的全部测定站" if self.batches else "留空 = 全部测定站",
                  style="Muted.TLabel").pack(side="left", padx=(10, 0))
        field(3, "测定站", stations)
        what = ttk.Frame(body)
        check(what, "访问明细", "一次访问一行，R 包 tidypptsda 可以直接读", self.visits)
        check(what, "每头猪每天", "一头猪一天一行，中文列名，用 Excel 看", self.days)
        field(4, "导出内容", what)
        tags = ttk.Frame(body)
        for value, text, hint in (("first", "最初的耳标号", "和现场档案一致；补打过耳标的猪另有一列写现在的号"),
                                  ("now", "现在的耳标号", "和监控报告一致；另有一列写最初的号")):
            row = ttk.Frame(tags)
            row.pack(anchor="w", fill="x")
            ttk.Radiobutton(row, text=text, value=value, variable=self.tags).pack(side="left")
            ttk.Label(row, text=hint, style="Muted.TLabel").pack(side="left", padx=(8, 0))
        field(5, "耳标号用", tags)
        if self.batches:
            apart = ttk.Frame(body)
            check(apart, "每个批次单独一份", "不勾 = 所选批次合并在一起", self.split)
            field(6, "分开存", apart)
        folder = settings.results_folder(app.data_root(), farm) / "合并数据"
        self.folder = ttk.Label(body, text=str(folder), wraplength=460, justify="left")
        field(7, "保存到", self.folder)
        buttons = ttk.Frame(body)
        buttons.grid(row=8, column=0, columnspan=2, sticky="ew", pady=(14, 0))
        ttk.Button(buttons, text="取消", command=win.destroy).pack(side="right")
        ttk.Button(buttons, text="导出", style="Accent.TButton", command=self.export).pack(side="right", padx=8)

    def options(self) -> dict:
        """For export_zh(). ValueError says what to change."""
        start, end = batches.parse_day(self.start.get()), batches.parse_day(self.end.get())
        if start and end and start > end:
            raise ValueError("开始日期在结束日期之后。")
        if not self.visits.get() and not self.days.get():
            raise ValueError("请至少勾选一种导出内容。")
        chosen = [name for name, var in self.chosen.items() if var.get()]
        if self.chosen and not chosen:
            raise ValueError("请至少勾选一个批次。")
        typed = self.stations.get().strip()
        sites = settings.sites_of(self.farm, self.app.profile_names(), self.app.station)
        return {"start": start, "end": end, "batches": self.batches,
                "only": None if len(chosen) == len(self.chosen) else chosen,
                "stations": groups.stations(typed, sites, self.app.config, self.app.station) if typed else None,
                "visits": self.visits.get(), "days": self.days.get(), "split": self.split.get(),
                "tags": self.tags.get()}

    def export(self):
        from tkinter import messagebox

        try:
            options = self.options()
        except ValueError as error:
            messagebox.showwarning("没有导出", str(error), parent=self.win)
            return
        self.win.destroy()
        self.on_export(options, self.problems)
