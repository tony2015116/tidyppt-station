"""The 运行统计 tab: how many days the downloads and monitors of a farm went well, a coloured
cell for each day, and what failed and why. The numbers come from runstats.py.

按数据日期 shows another count in its place (datadays.py): whether the data of each day are
there, and a row of days for each station. Its part of the page is DataPart."""

from __future__ import annotations

import csv
import datetime as dt
import queue
import threading

from . import datadays, runlog, runstats, settings, theme
from .runstats import DOWNLOAD, MONITOR, NAMES, STATES
from .skins import Tags

COLORS = {"ok": "day_ok", "late": "day_late", "fail": "day_fail", "off": "day_off", None: "day_none",
          "part": "day_part", "miss": "day_fail", "empty": "day_empty", "wait": "day_wait"}     # in theme.C
RANGES = ((7, "近7天"), (30, "近30天"), (90, "近90天"))
TAGS = {"成功": "Ok", "已补上": "Info", "失败": "Bad", "没运行": "Muted",
        "完成": "Ok", "部分": "Warn", "等今天下载": "Info", "没有": "Bad", "监控过": "Ok", "要再监控": "Warn", "没监控": "Bad"}
RUN, DATA = "run", "data"
MODES = ((RUN, "按运行日期"), (DATA, "按数据日期"))
ALL = "全部批次"
STATS = 3               # this page in the bar at the top
TABLES = {
    "失败和没运行": (("日期", 104), ("项目", 75), ("批次", 70), ("测定站", 95), ("数据日期", 105), ("原因", 300), ("现在", 185)),
    "每日汇总": (("日期", 104), ("数据下载", 80), ("有数据", 60), ("无数据", 60), ("失败", 50), ("数据监控", 80), ("警报", 50),
             ("说明", 400)),
    "按批次": (("批次", 90), ("站点", 130), ("成功", 70), ("已补上", 70), ("失败", 70), ("没运行", 70), ("最近一次失败", 110),
            ("失败最多的测定站", 260)),
}

DATA_COLUMNS = (("数据日期", 104), ("数据下载", 100), ("应有", 60), ("有数据", 60), ("无数据", 60), ("缺", 50), ("数据监控", 90),
                ("缺的测定站", 400))
SECONDS = 1.5           # about what one file takes


class DayCells:
    """数据下载 above 数据监控: a ring with the share of days that are complete, the days in
    numbers under one legend, and a rounded cell for each day."""

    LEFT, TOP, ROW, CELL, COLUMN = 388, 30, 58, 34, 58
    HEIGHT = TOP + 2 * ROW + 2
    NUMBERS = 146
    STATES, GOOD, LAST = STATES, ("ok", "late"), "今天"
    NAMES = {DOWNLOAD: NAMES, MONITOR: NAMES}
    ABOUT = {DOWNLOAD: "数据齐的天数", MONITOR: "监控过的天数"}

    def __init__(self, parent, on_pick):
        import tkinter as tk

        self.canvas = tk.Canvas(parent, bg=theme.C["page"], highlightthickness=0)
        self.resize()
        self.result: runstats.Result | None = None
        self.picked, self.over, self.on_pick = "", None, on_pick
        self.canvas.bind("<Configure>", lambda e: self.draw())
        self.canvas.bind("<Button-1>", self.click)
        self.canvas.bind("<Motion>", self.move)
        self.canvas.bind("<Leave>", lambda e: self.tell(None))

    def resize(self) -> None:
        """The size of the screen and of the zoom."""
        from tkinter import font

        family = font.nametofont("TkDefaultFont", root=self.canvas).actual("family")
        self.fonts = {name: theme.named_font(self.canvas._root(), f"Cells_{name}", family, *how) for name, how in {
            "text": (9,), "small": (8,), "bold": (9, "bold"), "tiny": (8, "bold"), "title": (10, "bold"),
            "number": (15, "bold")}.items()}
        self.images: dict = {}
        self.scale = float(self.canvas.tk.call("tk", "scaling")) / (96 / 72)
        self.canvas.configure(height=round(self.HEIGHT * self.scale))

    def text(self, x, y, text, font="text", color="text", anchor="w", **options):
        return self.canvas.create_text(x * self.scale, y * self.scale, text=text, font=self.fonts[font],
                                       fill=theme.C[color], anchor=anchor, **options)

    def image(self, x, y, make, *args):
        """An image drawn once by theme.rounded or theme.ring, at its upper left corner."""
        key = (make.__name__, str(args))
        if key not in self.images:
            self.images[key] = make(self.canvas, *args)
        self.canvas.create_image(round(x * self.scale), round(y * self.scale), image=self.images[key], anchor="nw")

    def pill(self, x0, y0, x1, y1, color: str, radius: float = 4):
        w, h = (max(1, round(b * self.scale) - round(a * self.scale)) for a, b in ((x0, x1), (y0, y1)))
        self.image(x0, y0, theme.rounded, w, h, radius * self.scale, theme.C[color], theme.C["page"])

    def step(self) -> float:
        width = self.canvas.winfo_width() / self.scale - self.LEFT
        return min(48.0, width / max(1, len(self.result.days)))

    def cell_at(self, event) -> tuple[int, str] | None:
        y = event.y / self.scale - self.TOP
        if not self.result or not 0 <= y <= self.ROW + self.CELL:
            return None
        i = int((event.x / self.scale - self.LEFT) // self.step())
        return (i, DOWNLOAD if y < (self.ROW + self.CELL) / 2 else MONITOR) if 0 <= i < len(self.result.days) else None

    def click(self, event):
        if cell := self.cell_at(event):
            day = self.result.days[cell[0]].day
            self.on_pick("" if day == self.picked else day)

    def move(self, event):
        self.tell(self.cell_at(event))
        self.canvas.configure(cursor="hand2" if self.over else "")

    def tell(self, cell):
        """The day under the mouse in words, above the cells."""
        self.over = cell
        self.canvas.delete("tell")
        if not self.result or not self.result.days:
            return
        days, right = self.result.days, self.canvas.winfo_width() / self.scale - 2
        if cell:
            day, kind = days[cell[0]], cell[1]
            state = day.download if kind == DOWNLOAD else day.monitor
            week = "一二三四五六日"[dt.date.fromisoformat(day.day).weekday()]
            self.text(right, 10, f"{runstats.short(day.day)} 周{week}　{kind}：{self.words(day, kind, state)}", "bold",
                      anchor="e", tags="tell")
        else:
            self.text(right, 10, f"{runstats.short(days[0].day)} 至 {runstats.short(days[-1].day)}", color="muted",
                      anchor="e", tags="tell")

    def words(self, day, kind: str, state) -> str:
        return (self.NAMES[kind][state] or "没有记录") + (day.monitored if kind == MONITOR else "")

    def draw(self):
        self.canvas.delete("all")
        if not self.result or self.canvas.winfo_width() < 2:
            return
        C, days, step = theme.C, self.result.days, self.step()
        for j, state in enumerate(self.STATES):
            x = self.NUMBERS + self.COLUMN * j
            self.pill(x, 6, x + 9, 15, COLORS[state], 4.5)
            self.text(x + 13, 10, self.NAMES[DOWNLOAD][state], "small", "label")
        gap = 1.5 if step > 12 else 1 if step > 6 else 0.5
        for r, kind in enumerate((DOWNLOAD, MONITOR)):
            y, count = self.TOP + r * self.ROW, self.result.count(kind)
            known, middle = sum(count[s] for s in self.STATES), y + self.CELL / 2
            n = round(44 * self.scale)
            self.image(0, middle - 22, theme.ring, n, 5 * self.scale, [(count[s], C[COLORS[s]]) for s in self.STATES],
                       C["day_none"], C["page"])
            share = sum(count[s] for s in self.GOOD) / known if known else None
            self.text(22, middle, "–" if share is None else f"{int(100 * share)}%",
                      "tiny" if share == 1 else "bold", anchor="center")
            self.text(54, middle - 8, kind, "title")
            self.text(54, middle + 10, self.ABOUT[kind], "small", "muted")
            for j, state in enumerate(self.STATES):
                x = self.NUMBERS + self.COLUMN * j
                number = self.text(x, middle, str(count[state]), "number", "text" if count[state] else "faint")
                self.text(self.canvas.bbox(number)[2] / self.scale + 2, middle + 3, "天", "small", "muted")
            for i, day in enumerate(days):
                state, x = day.download if kind == DOWNLOAD else day.monitor, self.LEFT + i * step
                x0, x1 = x + gap, x + step - gap
                if day.day == self.picked:
                    self.pill(x0 - 2, y - 3, x1 + 2, y + self.CELL + 3, "text", 6)
                    self.pill(x0, y - 1, x1, y + self.CELL + 1, COLORS[state], 4)
                else:
                    self.pill(x0, y, x1, y + self.CELL, COLORS[state], 4)
        y = self.TOP + self.ROW + self.CELL + 17
        every = 1 if len(days) <= 7 else 7 if len(days) <= 31 else 14
        marked = next((i for i, d in enumerate(days) if d.day == self.picked), None)
        today = len(days) - 1
        for i, day in enumerate(days):
            x = self.LEFT + (i + 0.5) * step
            if i == marked and i != today:
                self.text(x, y, runstats.short(day.day), "bold", anchor="center")
            elif i == today:
                self.text(x if step > 26 else x + step / 2, y, self.LAST, "bold", anchor="center" if step > 26 else "e")
            elif (today - i) % every == 0 and (marked is None or abs(i - marked) * step > 44):
                self.text(x, y, runstats.short(day.day), color="muted", anchor="center")
        self.tell(self.over if self.over and self.over[0] < len(days) else None)


class DataCells(DayCells):
    """The same for the days of data, up to yesterday."""

    STATES, GOOD, LAST = datadays.STATES, ("ok",), "昨天"
    NAMES = {DOWNLOAD: datadays.NAMES, MONITOR: datadays.MONITORED}
    ABOUT = {DOWNLOAD: "所有测定站都有", MONITOR: "数据都监控过"}

    def words(self, day, kind: str, state) -> str:
        if day.to_come:
            return "今天的下载还没有完成"
        if state is None:
            return "不用下载" if kind == DOWNLOAD else "没有要监控的数据"
        if kind == MONITOR:
            return {"part": "监控以后又补了数据，要再监控一次"}.get(state, self.NAMES[kind][state])
        return {"ok": "所有测定站都有", "part": f"缺 {day.miss} 台", "miss": "一台都没有"}[state]


class Grid(DayCells):
    """测定站 × 数据日期: a row for each station, or for those of a batch with the same days. Its
    days stand under those of `above`."""

    HEIGHT = 60         # at least

    def __init__(self, parent, above: DataCells, on_tell):
        super().__init__(parent, lambda day: None)
        self.above, self.on_tell, self.merged, self.day = above, on_tell, True, ""
        self.rows: list[list[datadays.Station]] = []
        self.canvas.bind("<MouseWheel>", lambda e: self.wheel(-1 if e.delta > 0 else 1))
        self.canvas.bind("<Button-4>", lambda e: self.wheel(-1))
        self.canvas.bind("<Button-5>", lambda e: self.wheel(1))

    @property
    def height(self) -> int:
        return 30 if self.merged else 22

    def left(self) -> float:
        return self.LEFT + (self.above.canvas.winfo_rootx() - self.canvas.winfo_rootx()) / self.scale

    def wheel(self, way: int):
        if self.canvas.yview() != (0.0, 1.0):
            self.canvas.yview_scroll(3 * way, "units")

    def cell_at(self, event):
        if not self.result or not self.result.days:
            return None
        row = int((self.canvas.canvasy(event.y) / self.scale - 4) // self.height)
        i = int((event.x / self.scale - self.left()) // self.above.step())
        return (i, row) if 0 <= row < len(self.rows) and 0 <= i < len(self.result.days) else None

    def move(self, event):
        self.tell(self.cell_at(event))

    def tell(self, cell):
        self.over = cell
        if not cell:
            self.on_tell("")
            return
        (i, row), group = cell, self.rows[cell[1]]
        name = f"测定站 {group[0].name}" if len(group) == 1 else f"{group[0].batch} {len(group)} 台"
        self.on_tell(f"{runstats.short(self.result.days[i].day)}　{name}：{datadays.FILES[group[0].days[i]] or '不用下载'}")

    def draw(self):
        canvas = self.canvas
        canvas.delete("all")
        if not self.result or canvas.winfo_width() < 2 or self.above.canvas.winfo_width() < 2:
            return
        self.rows = self.result.rows(self.merged, self.day)
        left, step, tall = self.left(), self.above.step(), self.height
        gap, side = 1.5 if step > 12 else 1 if step > 6 else 0.5, 4 if self.merged else 2
        for n, group in enumerate(self.rows):
            first, y = group[0], 4 + n * tall
            middle = y + tall / 2
            self.text(0, middle, first.batch if len(first.batch) < 7 else first.batch[:6] + "…", color="label")
            names = datadays.names_text([s.name for s in group], 2)
            self.text(80, middle, names if len(names) < 18 else names[:16] + "…", "bold")
            if self.merged:
                self.text(218, middle, f"{len(group)} 台", "small", "muted")
            if first.missing:
                self.text(268, middle, f"{'每台' if len(group) > 1 else ''}缺 {first.missing} 天", "bold", "bad")
            elif "ok" in first.days or "empty" in first.days:
                self.text(268, middle, "齐了", "small", "muted")
            for i, state in enumerate(first.days):
                self.pill(left + i * step + gap, y + side, left + (i + 1) * step - gap, y + tall - side, COLORS[state], 3)
            if self.merged:
                canvas.create_line(0, (y + tall) * self.scale, (left - 14) * self.scale, (y + tall) * self.scale,
                                   fill=theme.C["border"])
        if not self.rows:
            self.text(0, 18, "这一天不缺数据" if self.day else "没有测定站", color="muted")
        canvas.configure(scrollregion=(0, 0, 1, (8 + len(self.rows) * tall) * self.scale), yscrollincrement=round(11 * self.scale))


class DataPart:
    """按数据日期: its cells above, its tables below, in the places of those of 按运行日期."""

    def __init__(self, page: "StatsPage", above, below):
        import tkinter as tk

        ttk = page.app.ttk
        self.page, self.result, self.day = page, None, ""
        self.cells = DataCells(above, self.pick)
        self.tabs = ttk.Notebook(below)
        frame = ttk.Frame(self.tabs)
        self.tabs.add(frame, text="测定站明细")
        bar = ttk.Frame(frame, padding=(15, 8, 15, 0))
        bar.pack(fill="x")
        self.buttons = {}
        for merged, text in ((True, "相同的合并"), (False, "每台一行")):
            self.buttons[merged] = ttk.Button(bar, text=text, command=lambda m=merged: self.set_merged(m))
            self.buttons[merged].pack(side="left", padx=(0, 6))
        self.legend = tk.Canvas(bar, bg=theme.C["page"], highlightthickness=0, height=1, width=1)
        self.legend.pack(side="right")
        self.grid = Grid(frame, self.cells, page.set_hint)
        scroll = ttk.Scrollbar(frame, command=self.grid.canvas.yview)
        self.grid.canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y", padx=(0, 3), pady=2)
        self.grid.canvas.pack(side="left", fill="both", expand=True, padx=(15, 4), pady=(4, 2))
        frame = ttk.Frame(self.tabs)
        self.tabs.add(frame, text="每日汇总")
        self.tree = page.table(frame, DATA_COLUMNS, ("缺的测定站",))
        self.mark()

    def set_merged(self, merged: bool):
        self.grid.merged = merged
        self.grid.canvas.yview_moveto(0)
        self.mark()
        self.grid.draw()

    def mark(self):
        for merged, button in self.buttons.items():
            button.configure(style="SmallOn.TButton" if merged == self.grid.merged else "Small.TButton")

    def pick(self, day: str):
        self.day = day
        self.grid.canvas.yview_moveto(0)
        self.page.draw()

    def draw_legend(self):
        canvas, grid, x = self.legend, self.grid, 0
        canvas.delete("all")
        for state, text in (("ok", "有数据"), ("empty", "无数据（也算有）"), ("miss", "缺"),
                            ("wait", datadays.FILES["wait"]), (None, "不用下载")):
            if state == "wait" and not (self.result and any(d.to_come for d in self.result.days)):
                continue
            n = round(11 * grid.scale)
            key = ("legend", COLORS[state], theme.C[COLORS[state]])
            if key not in grid.images:
                grid.images[key] = theme.rounded(canvas, n, n, 3 * grid.scale, theme.C[COLORS[state]], theme.C["page"])
            canvas.create_image(x, n, image=grid.images[key], anchor="w")
            item = canvas.create_text(x + n + 4 * grid.scale, n, text=text, anchor="w", font=grid.fonts["small"],
                                      fill=theme.C["label"])
            x = canvas.bbox(item)[2] + 14 * grid.scale
        canvas.configure(width=round(x), height=2 * n)

    def draw(self):
        self.cells.picked, self.grid.day = self.day, self.day
        self.cells.result = self.grid.result = self.result
        self.cells.draw()
        self.draw_legend()
        self.grid.draw()
        self.tree.delete(*self.tree.get_children())
        if not self.result:
            return
        for day in reversed(self.result.days):
            if self.day in ("", day.day):
                due = day.ok + day.empty + day.miss
                missing = [station for _, station, _ in self.result.missing(day.day)]
                self.tree.insert("", "end", values=(
                    day.day, datadays.NAMES[day.download], *((due, day.ok, day.empty, day.miss) if due else [""] * 4),
                    datadays.MONITORED[day.monitor], datadays.names_text(missing)))

    def head(self) -> tuple[str, bool]:
        """What the page says above the tables, and whether something is missing."""
        missing = self.result.missing(self.day)
        stations = len({unit[:2] for unit in missing})
        if self.day:
            return f"只看 {self.day}：" + (f"缺 {stations} 台" if missing else "不缺数据"), bool(missing)
        if missing:
            return f"{stations} 台测定站缺数据，一共缺 {len(missing)} 个文件", True
        if not any(d.ok + d.empty for d in self.result.days):
            return "还没有数据", False
        return "数据都齐了" + ("，昨天的等今天下载" if self.result.days[-1].to_come else ""), False

    def export_rows(self) -> tuple[list, list]:
        """The titles and the rows of 导出表格 for 测定站明细: a line for each station."""
        days = self.result.days
        return (["批次", "站点", "测定站", "缺几天", *(d.day for d in days)],
                [[s.batch, s.site, s.name, s.missing, *(datadays.FILES[state] for state in s.days)]
                 for (s,) in self.result.rows(False, self.day)])


class StatsPage:
    def __init__(self, app, parent):
        tk, ttk = app.tk, app.ttk
        self.app, self.answers = app, queue.Queue()
        self.asked = 0
        self.result: runstats.Result | None = None
        self.day = ""
        self.days = 30
        self.farm, self.batch = tk.StringVar(), tk.StringVar(value=ALL)
        self.head_text, self.note, self.hint_text = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self.mode = DATA if app.station.get("stats_by") == DATA else RUN
        page = ttk.Frame(parent, padding=(14, 12, 14, 10), style="Ground.TFrame")
        page.pack(fill="both", expand=True)

        card = theme.Card(page)
        card.outer.pack(fill="x")
        strip = theme.Strip(card.line(pady=(4, 6)))
        strip.label("场", "StripMuted")
        self.farm_box = strip.add(ttk.Combobox(strip.frame, textvariable=self.farm, state="readonly", width=12))
        self.farm_box.bind("<<ComboboxSelected>>", lambda e: self.show_farm(self.farm.get()))
        strip.label("批次", "StripMuted", 16)
        self.batch_box = strip.add(ttk.Combobox(strip.frame, textvariable=self.batch, state="readonly", width=12))
        self.batch_box.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        strip.line()
        self.range_buttons = {}
        for days, text in RANGES:
            self.range_buttons[days] = strip.add(
                ttk.Button(strip.frame, text=text, command=lambda d=days: self.set_days(d)), 6)
        strip.line()
        self.mode_buttons = {}
        for mode, text in MODES:
            self.mode_buttons[mode] = strip.add(
                ttk.Button(strip.frame, text=text, command=lambda m=mode: self.set_mode(m)), 6)

        tk.Frame(card.outer, bg=theme.C["border"], height=1).pack(fill="x", padx=1)
        above = card.line(pady=(10, 4))
        self.cells = DayCells(above, self.pick)

        # from the bottom up, so that a low window shrinks the table and not the buttons
        bottom = ttk.Frame(page, style="Ground.TFrame")
        bottom.pack(side="bottom", fill="x", pady=(10, 0))
        self.fill_button = ttk.Button(bottom, text="补下选中的", style="Ground.Main.TButton", command=self.fill,
                                      state="disabled")
        self.fill_button.pack(side="right")
        self.log_button = ttk.Button(bottom, text="查看当天日志", style="Ground.TButton", command=self.open_log)
        self.log_button.pack(side="right", padx=8)
        self.export_button = ttk.Button(bottom, text="导出表格", style="Ground.TButton", command=self.export)
        self.export_button.pack(side="right")
        ttk.Label(bottom, textvariable=self.note, style="Ground.Muted.TLabel").pack(side="left")
        card = theme.Card(page)
        card.outer.pack(fill="both", expand=True, pady=(12, 0))
        head = card.line(pady=(4, 2))
        ttk.Label(head, text="明细", style="Section.TLabel").pack(side="left")
        self.head_label = ttk.Label(head, textvariable=self.head_text, style="Strong.TLabel")
        self.head_label.pack(side="left", padx=(12, 0))
        self.all_button = ttk.Button(head, text="显示全部", style="Small.TButton", command=self.show_all)
        self.hint = ttk.Label(head, textvariable=self.hint_text, style="Muted.TLabel")
        self.hint.pack(side="right")

        below = card.wide()
        self.tabs = ttk.Notebook(below)
        self.trees, self.sorters = {}, []
        self.missing_days: dict[str, set[str]] = {}      # site -> the data days that are not complete
        self.missing_farms: dict[str, int] = {}          # farm -> how many stations wait for data
        for title, columns in TABLES.items():
            frame = ttk.Frame(self.tabs)
            self.tabs.add(frame, text=title)
            tree = self.trees[title] = self.table(frame, columns, ("原因", "说明", "失败最多的测定站"))
            tree.tag_configure("off", foreground=theme.C["muted"])
            tree.bind("<<TreeviewSelect>>", lambda e: self.selected())
        self.rows: dict[str, runstats.Row] = {}
        self.data = DataPart(self, above, below)
        self.mark_days()
        self.show_mode()
        app.root.after(150, self.poll)

    def table(self, frame, columns: tuple, wide: tuple):
        """A table with sorting and coloured tags; the columns in `wide` take the room that is left."""
        ttk = self.app.ttk
        tree = ttk.Treeview(frame, columns=[c[0] for c in columns], show="headings", height=3)
        for name, width in columns:
            tree.heading(name, text=name, anchor="w")
            tree.column(name, width=width, minwidth=40, anchor="w", stretch=name in wide)
        scroll = ttk.Scrollbar(frame, command=tree.yview)
        tags = Tags(tree, {name: TAGS.get for name in ("数据下载", "数据监控", "项目") if name in tree["columns"]})
        tree.configure(yscrollcommand=tags.scroll(scroll))
        scroll.pack(side="right", fill="y", padx=(0, 3), pady=2)
        tree.pack(side="left", fill="both", expand=True)
        self.sorters.append(theme.Sorter(tree))
        return tree

    # ------------------------------------------------------------------ what is shown
    def set_mode(self, mode: str):
        if mode == self.mode:
            return
        self.mode = self.app.station["stats_by"] = mode
        settings.save(self.app.station)
        self.show_mode()
        self.refresh()

    def resize(self):
        """After a zoom."""
        for cells in (self.cells, self.data.cells, self.data.grid):
            cells.resize()
        self.app.root.update_idletasks()        # they are drawn as wide as they are now
        self.draw()

    def show_mode(self):
        """The cells, the tables and the buttons of 按运行日期 or of 按数据日期."""
        data = self.mode == DATA
        for mode, button in self.mode_buttons.items():
            button.configure(style="SmallOn.TButton" if mode == self.mode else "Small.TButton")
        for widget in (self.cells.canvas, self.tabs, self.data.cells.canvas, self.data.tabs):
            widget.pack_forget()
        shown = self.data if data else self
        shown.cells.canvas.pack(fill="x")
        shown.tabs.pack(fill="both", expand=True)
        self.fill_button.configure(text="补下缺的数据" if data else "补下选中的")
        if data:
            self.log_button.pack_forget()
        else:
            self.log_button.pack(side="right", padx=8, before=self.export_button)
        self.export_button.pack_configure(padx=(0, 8) if data else 0)
        self.set_hint("")
        self.draw()

    def show_farm(self, farm: str):
        if farm and farm != self.farm.get() or not self.result or farm != self.result.farm:
            self.batch.set(ALL)
            self.day = self.data.day = ""
        self.farm.set(farm)
        self.refresh()

    def set_days(self, days: int):
        self.days = days
        self.day = self.data.day = ""
        self.mark_days()
        self.refresh()

    def mark_days(self):
        for days, button in self.range_buttons.items():
            button.configure(style="SmallOn.TButton" if days == self.days else "Small.TButton")

    def refresh(self):
        """Count again, in the background: this page, and 近30天 on 数据下载 and 数据监控."""
        app = self.app
        farm = self.farm.get() or app.site_farm()
        self.farm.set(farm)
        self.farm_box.configure(values=app.farm_names())
        names = list(dict.fromkeys(t["name"] for t in runlog.by_batch(runlog.tasks_now(app.config, app.station))
                                   if t["farm"] == farm))
        self.batch_box.configure(values=[ALL, *names])
        if self.batch.get() not in names:
            self.batch.set(ALL)
        batch = "" if self.batch.get() == ALL else self.batch.get()
        monitor = getattr(app, "monitor", None)
        others = {DOWNLOAD: app.site_farm(), MONITOR: monitor.farm.get() if monitor else ""}
        self.asked += 1
        threading.Thread(target=self.count, daemon=True, args=(
            self.asked, app.data_root(), farm, batch, self.days, others, dict(app.station), app.farm_names(),
            self.mode == DATA)).start()

    def count(self, asked: int, root: str, farm: str, batch: str, days: int, others: dict, station: dict,
              farms: list[str], by_data: bool = False):
        try:
            records, config = runlog.read(), self.app.config
            result = runstats.compute(root, farm, config, station, records, days, batch) if farm else None
            done = {name: result if (name, "", 30) == (farm, batch, days) else
                    runstats.compute(root, name, config, station, records)
                    for name in dict.fromkeys([*farms, *filter(None, others.values())])}
            texts = {kind: runstats.summary(done[name], kind) if name else "" for kind, name in others.items()}
            missing: dict[str, set] = {}
            for one in done.values():
                for row in one.rows:
                    for site, _, day in row.missing:
                        missing.setdefault(site, set()).add(day)
            data = datadays.compute(root, farm, config, station, records, days, batch) if by_data and farm else None
            self.answers.put((asked, result, texts, missing, {name: len(one.missing()) for name, one in done.items()}, data))
        except Exception as error:  # noqa: BLE001 - say so on the page instead of showing old numbers
            self.answers.put((asked, error, {}, {}, {}, None))

    def poll(self):
        try:
            while True:
                asked, result, texts, days, farms, data = self.answers.get_nowait()
                if asked == self.asked:
                    self.missing_days, self.missing_farms = days, farms
                    stations = sum(farms.values())
                    self.app.nav.badge(STATS, "99+" if stations > 99 else str(stations) if stations else "")
                    self.data.result = data
                    self.show(result, texts)
        except queue.Empty:
            pass
        self.app.root.after(150, self.poll)

    def show(self, result, texts: dict):
        for kind, text in texts.items():
            self.app.stats_text[kind].set(text)
        if isinstance(result, Exception):
            self.note.set(f"统计出错：{type(result).__name__}: {result}")
            return
        self.result = self.cells.result = result
        self.draw()

    def pick(self, day: str):
        self.day = day
        self.draw()

    def show_all(self):
        self.day = self.data.day = ""
        self.draw()

    def draw(self):
        if self.mode == RUN:
            self.draw_runs()
            return
        self.data.draw()
        for sorter in self.sorters:
            sorter.again()
        self.note.set("按定时任务里的测定站统计，手动和自动下载的都算。灰格 = 始测以前、结测或暂停以后，或第一份数据以前。")
        missing = False
        if self.data.result is None:
            self.head_text.set("正在统计…" if self.farm.get() else "先在“设置”页签保存站点并选数据文件夹")
        else:
            text, missing = self.data.head()
            self.head_text.set(text)
        self.place_head(self.data.day)
        self.head_label.configure(foreground=theme.C["bad" if missing else "accent"])
        self.fill_button.configure(state="normal" if missing else "disabled")

    def draw_runs(self):
        self.cells.picked = self.day
        self.cells.draw()
        for tree in self.trees.values():
            tree.delete(*tree.get_children())
        self.rows = {}
        result = self.result
        if result is None:
            self.head_text.set("先在“设置”页签保存站点并选数据文件夹")
            return
        fails, daily, batches = self.trees.values()
        for row in result.rows:
            if self.day in ("", row.day):
                item = fails.insert("", "end", tags=(row.state,), values=(
                    row.day, row.kind, row.batch, row.stations, row.data_days, row.reason, row.now))
                self.rows[item] = row
        blank = lambda value: "" if value is None else value  # noqa: E731
        for day in reversed(result.days):
            if self.day in ("", day.day):
                states = day.download, day.monitor
                tag = next((s for s in ("fail", "off") if s in states), "")
                daily.insert("", "end", tags=(tag,), values=(
                    day.day, NAMES[day.download], blank(day.ok), blank(day.empty), blank(day.fail),
                    NAMES[day.monitor], blank(day.alerts), day.note))
        for b in result.batches:
            batches.insert("", "end", values=(b.name, b.sites, *(f"{b.count[s]} 天" for s in STATES), b.last_failure, b.worst))
        for sorter in self.sorters:
            sorter.again()
        self.draw_head()
        states = {s for d in result.days for s in (d.download, d.monitor)}
        self.note.set("已补上 = 当天失败或没运行，后来补齐了。“无数据”不算失败。" + ("空白 = 没有记录。" if None in states else ""))
        self.selected()

    def draw_head(self):
        missing = self.result.missing()
        self.place_head(self.day)
        if self.day:
            self.head_text.set(f"只看 {self.day}")
        else:
            if missing:
                each = [f"{station}（{runstats.join(map(runstats.short, days), 3)}）" for station, days in missing.items()]
                self.head_text.set(f"还有 {len(missing)} 台测定站的数据没补上：{runstats.join(each, 3)}")
            elif any(self.result.count(DOWNLOAD).values()):
                others = [f"场“{farm}”还有 {n} 台测定站没补上" for farm, n in self.missing_farms.items()
                          if n and farm != self.result.farm]
                self.head_text.set("　".join(["数据都齐了", *others]))
            else:
                self.head_text.set("还没有运行记录")
        self.head_label.configure(foreground=theme.C["bad"] if missing and not self.day else theme.C["accent"])

    def set_hint(self, text: str):
        """text: the cell under the mouse, in words."""
        self.hint_text.set(text or "点上面的一格，只看那一天")

    def place_head(self, day: str):
        """显示全部 when only one day is shown; else the hint, which 按数据日期 also needs then."""
        if day:
            self.all_button.pack(side="left", padx=10)
        else:
            self.all_button.pack_forget()
        if day and self.mode == RUN:
            self.hint.pack_forget()
        else:
            self.hint.pack(side="right")

    # ------------------------------------------------------------------ buttons
    def chosen(self) -> list[runstats.Row]:
        tree = self.trees["失败和没运行"]
        return [self.rows[item] for item in tree.selection() if item in self.rows]

    def selected(self):
        on = any(row.missing for row in self.chosen())
        self.fill_button.configure(state="normal" if on else "disabled")

    def fill(self):
        from tkinter import messagebox

        data = self.data.result if self.mode == DATA else None
        missing = (data.missing(self.data.day) if data else
                   list(dict.fromkeys(unit for row in self.chosen() for unit in row.missing)))
        if not missing:
            return
        if str(self.app.start_button.cget("state")) == "disabled":
            messagebox.showinfo("正在下载", "现在的下载完成后再补下。", parent=self.app.root)
            return
        if unknown := sorted({site for site, _, _ in missing if self.app.config.profile(site) is None}):
            messagebox.showwarning("没有补下", f"站点“{'、'.join(unknown)}”已经删除，不能下载。", parent=self.app.root)
            return
        if data:
            minutes = max(1, round(len(missing) * SECONDS / 60))
            if not messagebox.askyesno("补下缺的数据", f"{len({u[:2] for u in missing})} 台测定站，一共 {len(missing)} 个文件，"
                                                 f"大约要 {minutes} 分钟。现在下载吗？", parent=self.app.root):
                return
        self.app.fill(missing, data.spans() if data else None)

    def log_day(self) -> str:
        """The day whose log is meant: the cell that is picked, or the row that is selected, or today."""
        tree = self.trees[self.tabs.tab("current", "text")]
        selection = tree.selection()
        if not self.day and selection and "日期" in tree["columns"]:
            return tree.set(selection[0], "日期")
        return self.day or dt.date.today().isoformat()

    def open_log(self):
        from tkinter import messagebox

        from tidypptsdd import gui as sdd_gui

        day = self.log_day()
        file = runlog.day_log(day)
        if file.exists():
            sdd_gui.open_path(file)
        else:
            messagebox.showinfo("没有日志", f"{day} 没有留下日志。日志从 0.3.3 版开始按天保存，保留 {runlog.LOG_DAYS} 天。",
                                parent=self.app.root)

    def export(self):
        from tkinter import filedialog, messagebox

        tabs = self.data.tabs if self.mode == DATA else self.tabs
        title = tabs.tab("current", "text")
        if self.mode == DATA and self.data.result is None:
            return
        if title == "测定站明细":
            columns, rows = self.data.export_rows()
        else:
            tree = self.data.tree if self.mode == DATA else self.trees[title]
            columns, rows = tree["columns"], [tree.item(item, "values") for item in tree.get_children()]
        name = filedialog.asksaveasfilename(
            parent=self.app.root, title="导出表格", defaultextension=".csv", filetypes=[("CSV（Excel 可以打开）", "*.csv")],
            initialfile=f"运行统计_{self.farm.get()}_{'按数据日期_' if self.mode == DATA else ''}{title}_{dt.date.today()}.csv")
        if not name:
            return
        try:
            with open(name, "w", encoding="utf-8-sig", newline="") as handle:
                writer = csv.writer(handle)
                writer.writerow(columns)
                writer.writerows(rows)
        except OSError as error:
            messagebox.showwarning("没有导出", f"文件写不进去（可能正用 Excel 打开）：{error}", parent=self.app.root)
