"""The 运行统计 tab: how many days the downloads and monitors of a farm went well, a coloured
cell for each day, and what failed and why. The numbers come from runstats.py."""

from __future__ import annotations

import csv
import datetime as dt
import queue
import threading

from . import runlog, runstats, theme
from .runstats import DOWNLOAD, MONITOR, NAMES, STATES
from .skins import Tags

COLORS = {"ok": "day_ok", "late": "day_late", "fail": "day_fail", "off": "day_off", None: "day_none"}     # in theme.C
RANGES = ((7, "近7天"), (30, "近30天"), (90, "近90天"))
TAGS = {"成功": "Ok", "已补上": "Info", "失败": "Bad", "没运行": "Muted"}
ALL = "全部批次"
STATS = 3               # this page in the bar at the top
TABLES = {
    "失败和没运行": (("日期", 104), ("项目", 75), ("批次", 70), ("测定站", 95), ("数据日期", 105), ("原因", 300), ("现在", 185)),
    "每日汇总": (("日期", 104), ("数据下载", 80), ("有数据", 60), ("无数据", 60), ("失败", 50), ("数据监控", 80), ("警报", 50),
             ("说明", 400)),
    "按批次": (("批次", 90), ("站点", 130), ("成功", 70), ("已补上", 70), ("失败", 70), ("没运行", 70), ("最近一次失败", 110),
            ("失败最多的测定站", 260)),
}


class DayCells:
    """数据下载 above 数据监控: a ring with the share of days that are complete, the days in
    numbers under one legend, and a rounded cell for each day."""

    LEFT, TOP, ROW, CELL, COLUMN = 388, 30, 58, 34, 58
    HEIGHT = TOP + 2 * ROW + 2
    NUMBERS = 146

    def __init__(self, parent, on_pick):
        import tkinter as tk
        from tkinter import font

        self.canvas = tk.Canvas(parent, bg=theme.C["page"], highlightthickness=0)
        self.scale = float(self.canvas.tk.call("tk", "scaling")) / (96 / 72)
        self.canvas.configure(height=round(self.HEIGHT * self.scale))
        family = font.nametofont("TkDefaultFont", root=self.canvas).actual("family")
        self.fonts = {"text": (family, 9), "small": (family, 8), "bold": (family, 9, "bold"),
                      "tiny": (family, 8, "bold"), "title": (family, 10, "bold"), "number": (family, 15, "bold")}
        self.images: dict = {}
        self.result: runstats.Result | None = None
        self.picked, self.over, self.on_pick = "", None, on_pick
        self.canvas.bind("<Configure>", lambda e: self.draw())
        self.canvas.bind("<Button-1>", self.click)
        self.canvas.bind("<Motion>", self.move)
        self.canvas.bind("<Leave>", lambda e: self.tell(None))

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
            self.text(right, 10, f"{runstats.short(day.day)} 周{week}　{kind}：{NAMES[state] or '没有记录'}", "bold",
                      anchor="e", tags="tell")
        else:
            self.text(right, 10, f"{runstats.short(days[0].day)} 至 {runstats.short(days[-1].day)}", color="muted",
                      anchor="e", tags="tell")

    def draw(self):
        self.canvas.delete("all")
        if not self.result or self.canvas.winfo_width() < 2:
            return
        C, days, step = theme.C, self.result.days, self.step()
        for j, state in enumerate(STATES):
            x = self.NUMBERS + self.COLUMN * j
            self.pill(x, 6, x + 9, 15, COLORS[state], 4.5)
            self.text(x + 13, 10, NAMES[state], "small", "label")
        gap = 1.5 if step > 12 else 1 if step > 6 else 0.5
        for r, kind in enumerate((DOWNLOAD, MONITOR)):
            y, count = self.TOP + r * self.ROW, self.result.count(kind)
            known, middle = sum(count[s] for s in STATES), y + self.CELL / 2
            n = round(44 * self.scale)
            self.image(0, middle - 22, theme.ring, n, 5 * self.scale, [(count[s], C[COLORS[s]]) for s in STATES],
                       C["day_none"], C["page"])
            share = (count["ok"] + count["late"]) / known if known else None
            self.text(22, middle, "–" if share is None else f"{int(100 * share)}%",
                      "tiny" if share == 1 else "bold", anchor="center")
            self.text(54, middle - 8, kind, "title")
            self.text(54, middle + 10, "数据齐的天数" if kind == DOWNLOAD else "监控过的天数", "small", "muted")
            for j, state in enumerate(STATES):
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
                self.text(x if step > 26 else x + step / 2, y, "今天", "bold", anchor="center" if step > 26 else "e")
            elif (today - i) % every == 0 and (marked is None or abs(i - marked) * step > 44):
                self.text(x, y, runstats.short(day.day), color="muted", anchor="center")
        self.tell(self.over if self.over and self.over[0] < len(days) else None)


class StatsPage:
    def __init__(self, app, parent):
        tk, ttk = app.tk, app.ttk
        self.app, self.answers = app, queue.Queue()
        self.asked = 0
        self.result: runstats.Result | None = None
        self.day = ""
        self.days = 30
        self.farm, self.batch = tk.StringVar(), tk.StringVar(value=ALL)
        self.head_text, self.note = tk.StringVar(), tk.StringVar()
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
        strip.label("按运行的日期统计，窗口里和定时运行的都算", "StripMuted")

        tk.Frame(card.outer, bg=theme.C["border"], height=1).pack(fill="x", padx=1)
        self.cells = DayCells(card.line(pady=(10, 4)), self.pick)
        self.cells.canvas.pack(fill="x")

        # from the bottom up, so that a low window shrinks the table and not the buttons
        bottom = ttk.Frame(page, style="Ground.TFrame")
        bottom.pack(side="bottom", fill="x", pady=(10, 0))
        self.fill_button = ttk.Button(bottom, text="补下选中的", style="Ground.Main.TButton", command=self.fill,
                                      state="disabled")
        self.fill_button.pack(side="right")
        self.log_button = ttk.Button(bottom, text="查看当天日志", style="Ground.TButton", command=self.open_log)
        self.log_button.pack(side="right", padx=8)
        ttk.Button(bottom, text="导出表格", style="Ground.TButton", command=self.export).pack(side="right")
        ttk.Label(bottom, textvariable=self.note, style="Ground.Muted.TLabel").pack(side="left")
        card = theme.Card(page)
        card.outer.pack(fill="both", expand=True, pady=(12, 0))
        head = card.line(pady=(4, 2))
        ttk.Label(head, text="明细", style="Section.TLabel").pack(side="left")
        self.head_label = ttk.Label(head, textvariable=self.head_text, style="Strong.TLabel")
        self.head_label.pack(side="left", padx=(12, 0))
        self.all_button = ttk.Button(head, text="显示全部", style="Small.TButton", command=lambda: self.pick(""))
        self.hint = ttk.Label(head, text="点上面的一格，只看那一天", style="Muted.TLabel")
        self.hint.pack(side="right")

        self.tabs = ttk.Notebook(card.wide())
        self.tabs.pack(fill="both", expand=True)
        self.trees, self.sorters = {}, []
        self.missing_days: dict[str, set[str]] = {}      # site -> the data days that are not complete
        self.missing_farms: dict[str, int] = {}          # farm -> how many stations wait for data
        for title, columns in TABLES.items():
            frame = ttk.Frame(self.tabs)
            self.tabs.add(frame, text=title)
            tree = self.trees[title] = ttk.Treeview(frame, columns=[c[0] for c in columns], show="headings", height=3)
            for name, width in columns:
                tree.heading(name, text=name, anchor="w")
                tree.column(name, width=width, minwidth=40, anchor="w",
                            stretch=name in ("原因", "说明", "失败最多的测定站"))
            scroll = ttk.Scrollbar(frame, command=tree.yview)
            tree.configure(yscrollcommand=Tags(tree, {name: TAGS.get for name in ("数据下载", "数据监控", "项目") if name in tree["columns"]}).scroll(scroll))
            scroll.pack(side="right", fill="y", padx=(0, 3), pady=2)
            tree.pack(side="left", fill="both", expand=True)
            tree.tag_configure("off", foreground=theme.C["muted"])
            tree.bind("<<TreeviewSelect>>", lambda e: self.selected())
            self.sorters.append(theme.Sorter(tree))
        self.rows: dict[str, runstats.Row] = {}
        self.mark_days()
        app.root.after(150, self.poll)

    # ------------------------------------------------------------------ what is shown
    def show_farm(self, farm: str):
        if farm and farm != self.farm.get() or not self.result or farm != self.result.farm:
            self.batch.set(ALL)
            self.day = ""
        self.farm.set(farm)
        self.refresh()

    def set_days(self, days: int):
        self.days = days
        self.day = ""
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
            self.asked, app.data_root(), farm, batch, self.days, others, dict(app.station), app.farm_names())).start()

    def count(self, asked: int, root: str, farm: str, batch: str, days: int, others: dict, station: dict,
              farms: list[str]):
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
            self.answers.put((asked, result, texts, missing, {name: len(one.missing()) for name, one in done.items()}))
        except Exception as error:  # noqa: BLE001 - say so on the page instead of showing old numbers
            self.answers.put((asked, error, {}, {}, {}))

    def poll(self):
        try:
            while True:
                asked, result, texts, days, farms = self.answers.get_nowait()
                if asked == self.asked:
                    self.missing_days, self.missing_farms = days, farms
                    stations = sum(farms.values())
                    self.app.nav.badge(STATS, "99+" if stations > 99 else str(stations) if stations else "")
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

    def draw(self):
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
        if self.day:
            self.head_text.set(f"只看 {self.day}")
            self.all_button.pack(side="left", padx=10)
            self.hint.pack_forget()
        else:
            self.all_button.pack_forget()
            self.hint.pack(side="right")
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

    # ------------------------------------------------------------------ buttons
    def chosen(self) -> list[runstats.Row]:
        tree = self.trees["失败和没运行"]
        return [self.rows[item] for item in tree.selection() if item in self.rows]

    def selected(self):
        on = any(row.missing for row in self.chosen())
        self.fill_button.configure(state="normal" if on else "disabled")

    def fill(self):
        from tkinter import messagebox

        missing = list(dict.fromkeys(unit for row in self.chosen() for unit in row.missing))
        if not missing:
            return
        if str(self.app.start_button.cget("state")) == "disabled":
            messagebox.showinfo("正在下载", "现在的下载完成后再补下。", parent=self.app.root)
            return
        if unknown := sorted({site for site, _, _ in missing if self.app.config.profile(site) is None}):
            messagebox.showwarning("没有补下", f"站点“{'、'.join(unknown)}”已经删除，不能下载。", parent=self.app.root)
            return
        self.app.fill(missing)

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

        title = self.tabs.tab("current", "text")
        tree = self.trees[title]
        name = filedialog.asksaveasfilename(
            parent=self.app.root, title="导出表格", defaultextension=".csv", filetypes=[("CSV（Excel 可以打开）", "*.csv")],
            initialfile=f"运行统计_{self.farm.get()}_{title}_{dt.date.today()}.csv")
        if not name:
            return
        try:
            with open(name, "w", encoding="utf-8-sig", newline="") as handle:
                writer = csv.writer(handle)
                writer.writerow(tree["columns"])
                writer.writerows(tree.item(item, "values") for item in tree.get_children())
        except OSError as error:
            messagebox.showwarning("没有导出", f"文件写不进去（可能正用 Excel 打开）：{error}", parent=self.app.root)
