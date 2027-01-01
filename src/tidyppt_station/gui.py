"""The window: five tabs in one look (theme.py).

1. 系统关注   tidypptsdd's AlertPanel, for the site chosen on 数据下载
2. 数据下载   tidypptsdd's download, with a row for every station and day (progress.py)
3. 数据监控   tidypptsdm's desktop app, for one farm; the folders follow 设置
4. 运行统计   how many days the downloads and monitors went well, and what failed (statspage.py)
5. 设置       sites and accounts, 数据文件夹, browser, scheduled tasks

The work is done by the classes of tidypptsdd and tidypptsdm; the pages are laid out here.
Their methods use the widgets by name (start_button, log_box, b_run ...), so these names stay.

When a download in the window is done, the monitor of the site's farm runs and its tab
opens; the daily scheduled downloads do the same (see cli.run).
"""

from __future__ import annotations

import datetime as dt
import os
import queue
import re
import tempfile
import threading
import traceback
from pathlib import Path

from tidypptsdd import gui as sdd_gui
from tidypptsdd.config import Config
from tidypptsdd.gui import station_summary
from tidypptsdd.downloader import date_range, parse_locations, plan_download
from tidypptsdm import gui as sdm_gui

from ._version import __version__
from . import (alertlog, alerttasks, batches, export, groups, guide, later, notify, results, runlog, runstats, scale,
               settings, single, theme, update, zone)
from .datepick import date_field
from .progress import ProgressTable
from .statspage import StatsPage

TITLE = "测定站一站式软件"
ALERTS, DOWNLOAD, MONITOR, STATS, SETTINGS = 0, 1, 2, 3, 4
PAGE = (14, 12, 14, 10)


def yesterday() -> dt.date:
    return dt.date.today() - dt.timedelta(days=1)


def short_text(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit - 1] + "…"


def short_path(path: str, limit: int = 36) -> str:
    """The end of a long path, which tells the folders apart."""
    return path if len(path) <= limit else "…" + path[-limit + 1:]


class TapQueue(queue.Queue):
    """A queue between a thread and the window that also keeps what the thread put in, for the
    record of the run. From listen() to release() its "done" waits, so that the window counts
    the days, or starts the next download, only after the record is written."""

    def __init__(self):
        super().__init__()
        self.tap: list = []
        self.held: list | None = None

    def put(self, item, *args, **kwargs):
        kind = item[0] if isinstance(item, tuple) else None
        if self.held is not None:
            self.tap.append((runlog.stamped(""), item))
            if kind == "done":
                self.held.append(item)
                return
        super().put(item, *args, **kwargs)

    def listen(self):
        self.tap, self.held = [], []

    def lines(self, kind: str) -> list[str]:
        """The texts of the log lines since listen(), each with its time."""
        return [stamp + str(item[1]) for stamp, item in self.tap if isinstance(item, tuple) and item[0] == kind]

    def release(self):
        held, self.held, self.tap = self.held or [], None, []
        for item in held:
            self.put(item)


class AlertPanel(sdd_gui.AlertPanel):
    """tidypptsdd's 系统关注 tab in the layout of this program. The page address of a site
    (rarely needed) is set with the site on 设置."""

    def __init__(self, app: "StationApp", parent):
        tk, ttk = app.tk, app.ttk
        self.app, self.config, self.win = app, app.config, parent
        self.messages: queue.Queue = queue.Queue()
        self.busy = False
        self.profile = tk.StringVar(value=app.v["profile"].get().strip() or self.config.active_profile)
        self.url, self.minutes = tk.StringVar(), tk.StringVar(value="10")
        self.task_text, self.summary, self.warning = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self.today_text = tk.StringVar()
        page = ttk.Frame(parent, padding=PAGE, style="Ground.TFrame")
        page.pack(fill="both", expand=True)

        card = theme.Card(page)
        card.outer.pack(fill="x")
        strip = theme.Strip(card.line(pady=(4, 6)))
        strip.label("站点", "StripMuted")
        self.box = strip.add(ttk.Combobox(strip.frame, textvariable=self.profile, values=app.profile_names(),
                                          state="readonly", width=12))
        self.box.bind("<<ComboboxSelected>>", lambda e: self.load())
        strip.line()
        self.state_label = strip.label("")
        strip.line()
        strip.label(self.today_text, "StripMuted")

        row = card.line(pady=(2, 4))
        ttk.Label(row, text="定时删除　每").pack(side="left")
        ttk.Entry(row, textvariable=self.minutes, width=5).pack(side="left", padx=6)
        ttk.Label(row, text="分钟").pack(side="left")
        self.on_button = ttk.Button(row, text="开启定时", command=self.schedule_on)
        self.on_button.pack(side="left", padx=(12, 0))
        self.off_button = ttk.Button(row, text="关闭定时", command=self.schedule_off)
        self.off_button.pack(side="left", padx=8)
        ttk.Button(row, text="所有定时任务…", command=self.manage_tasks).pack(side="left")
        ttk.Label(row, text="Windows 计划任务，关闭程序后照常运行", style="Muted.TLabel").pack(side="left", padx=12)
        if os.name != "nt":
            self.on_button.configure(state="disabled")

        # from the bottom up, so that a low window shrinks the tables and not the buttons
        buttons = ttk.Frame(page, style="Ground.TFrame")
        buttons.pack(side="bottom", fill="x", pady=(12, 0))
        self.run_button = ttk.Button(buttons, text="立即检查并删除", style="Ground.Main.TButton", command=lambda: self.run(True))
        self.run_button.pack(side="right")
        self.look_button = ttk.Button(buttons, text="只检查不删除", style="Ground.TButton", command=lambda: self.run(False))
        self.look_button.pack(side="right", padx=8)
        card = theme.Card(page, foot=True)
        card.outer.pack(fill="both", expand=True, pady=(12, 0))
        self.log_bar = theme.LogBar(card, app.mono_font, self.open_log)
        self.log_box = self.log_bar.box

        head = card.line(pady=(2, 2))
        stats = card.wide()
        stats.columnconfigure(0, weight=1)
        stats.rowconfigure(2, weight=1)
        ttk.Label(head, text="历史统计", style="Section.TLabel").pack(side="left")
        for i, (text, command) in enumerate((("打开历史文件", self.open_history), ("清除记录…", self.clear_records),
                                             ("刷新", self.refresh))):
            if i:
                ttk.Label(head, text="·", style="Muted.TLabel").pack(side="right")
            ttk.Button(head, text=text, style="Link.TButton", command=command).pack(side="right")
        ttk.Label(head, textvariable=self.summary, style="Strong.TLabel").pack(side="left", padx=(12, 0))
        self.warning_label = ttk.Label(stats, textvariable=self.warning, style="Alert.TLabel", justify="left")
        self.warning_label.bind("<Configure>", lambda e: self.warning_label.configure(
            wraplength=str(max(100, e.width - scale.px(24)))))
        self.tabs = tabs = ttk.Notebook(stats)
        tabs.grid(row=2, column=0, sticky="nsew")
        self.day_tree = self._tree(tabs, "每日汇总", self.DAY_COLUMNS)
        self.kind_tree = self._tree(tabs, "按警报类型", self.KIND_COLUMNS)
        self.station_tree = self._tree(tabs, "按测定站", self.STATION_COLUMNS)
        self.recent_tree = self._tree(tabs, "全部记录", self.RECENT_COLUMNS)
        for tree in (self.day_tree, self.kind_tree, self.station_tree, self.recent_tree):
            tree.configure(height=3)
            for bar in tree.master.winfo_children():
                if bar.winfo_class() == "TScrollbar":
                    bar.grid_configure(padx=(0, 3), pady=2)
            theme.align_headings(tree)
            tree.tag_configure("bad", foreground=theme.C["bad"], background=theme.C["bad_bg"])
        self.sorters = [theme.Sorter(tree) for tree in (self.day_tree, self.kind_tree, self.station_tree,
                                                        self.recent_tree)]

        self.load()
        self.win.after(150, self.pump)
        self.win.after(60_000, self.auto_refresh)

    def load(self):
        """The site was chosen: its address and its 定时删除."""
        self.url.set(self.config.alert_urls.get(self.profile.get().strip(), ""))
        entry = self.entry()
        if entry:
            self.minutes.set(str(entry.get("minutes", 10)))
        self.refresh()

    def entry(self) -> dict | None:
        return next((s for s in self.config.alert_schedules if s.get("name") == self.task_name()), None)

    asked = 0
    seen: tuple = ()

    def refresh(self, wait: bool = False):
        """The state at once; 历史统计 is counted in the background, because a long history takes a second."""
        self.show_state()
        self.asked += 1
        asked, site, sites, answer = self.asked, self.profile.get().strip(), self.app.profile_names(), []
        self.seen = alertlog.stamp(), dt.datetime.now()

        def count():
            try:
                answer.append(alertlog.statistics(site, sites))
            except Exception as error:  # noqa: BLE001 - say so on the page
                answer.append(error)

        def look():
            if asked != self.asked or not self.win.winfo_exists():
                return
            if not answer:
                self.win.after(50, look)
            elif isinstance(answer[0], Exception):
                self.summary.set(f"记录读不出来：{answer[0]}")
            else:
                self.show(answer[0])

        thread = threading.Thread(target=count, daemon=True)
        thread.start()
        if wait:
            thread.join()
        look()

    def show_state(self):
        entry = self.entry()
        if not entry:
            state, style = "定时删除未开启", "StripMuted"
        elif entry.get("paused"):
            state, style = "定时删除已暂停", "StripMuted"
        else:
            state, style = f"✓ 定时删除已开启，每 {entry.get('minutes')} 分钟", "StripOk"
        others = len(self.others_on())
        if others:
            state += f"（另有 {others} 个站点开着）"
        self.state_label.configure(text=state, style=f"{style}.TLabel")

    def show(self, found: dict):
        """What alertlog.statistics() counted."""
        today = f"今天检查 {found['checks']} 次，删除 {found['deleted']} 条" if found["checks"] else ""
        self.today_text.set("　".join(filter(None, (today, self.last_run().replace("。", "　").strip()))) or "还没有运行过")
        repeated, others = found["repeated"], found["others"]
        texts = []
        if repeated:
            shown = "；".join(f"{r['名字']} {r['次数']} 次（{r['类型']}，最近 {r['最近一次'][5:]}）" for r in repeated[:4])
            more = f" 等 {len(repeated)} 个测定站" if len(repeated) > 4 else ""
            texts.append(f"反复报警（24 小时内，同一测定站 1 小时内 3 次以上）：{shown}{more}。"
                         "这通常是设备真有问题，删除警报解决不了，请到现场检查。")
        if others:
            texts.append(f"站点“{'、'.join(others)}”{'也' if repeated else ''}有反复报警，在上面选站点查看。")
        self.warning.set("⚠ " + "\n".join(texts) if texts else "")
        if texts:
            self.warning_label.grid(row=1, column=0, sticky="ew", padx=15, pady=(4, 2))
        else:
            self.warning_label.grid_remove()
        self.app.nav.badge(ALERTS, "!" if texts else "")
        total = found["total"]
        self.summary.set(f"累计 {total} 次，{len(found['kinds'])} 种类型，{len(found['stations'])} 个测定站；"
                         f"最近一次 {found['last']}" if total else "还没有记录")
        self.tabs.tab(3, text="全部记录" if total <= alertlog.SHOWN else f"最近 {alertlog.SHOWN} 条")
        bad = {r["名字"] for r in repeated}
        for tree, rows, columns, marked in (
                (self.day_tree, found["days"], self.DAY_COLUMNS, lambda r: r["出错"]),
                (self.kind_tree, found["kinds"], self.KIND_COLUMNS, lambda r: False),
                (self.station_tree, found["stations"], self.STATION_COLUMNS, lambda r: r["名字"] in bad),
                (self.recent_tree, found["recent"], self.RECENT_COLUMNS, lambda r: False)):
            tree.delete(*tree.get_children())
            for row in rows:
                tree.insert("", "end", values=[row.get(k, "") for k, _ in columns], tags=("bad",) if marked(row) else ())
        for sorter in self.sorters:
            sorter.again()

    def auto_refresh(self):
        """Every minute, when the scheduled task has added something; now and then without that,
        because 反复报警 are those of the last 24 hours."""
        try:
            stamp, at = self.seen
            if not self.busy and (stamp != alertlog.stamp() or dt.datetime.now() - at > dt.timedelta(minutes=15)):
                self.refresh()
        except Exception:  # noqa: BLE001 - the window is closing
            return
        self.win.after(60_000, self.auto_refresh)

    def append(self, text: str):
        super().append(text)
        self.log_bar.newest()

    def clear_records(self):
        from tkinter import messagebox

        if self.busy:
            messagebox.showinfo("正在检查", "等这次检查完成后再清除。", parent=self.win)
            return None
        return ClearRecords(self)

    def open_log(self):
        self.app.open_window_log(sdd_gui.ALERTS_LOG, "还没有在窗口里检查过系统关注。定时删除的日志在“所有定时任务…”里查看。")

    def others_on(self) -> list[str]:
        """The other sites whose 定时删除 is on."""
        return [s.get("profile", "") for s in self.config.alert_schedules
                if s.get("name") != self.task_name() and not s.get("paused")]

    def schedule_off(self):
        """Close the task of this site. When it has none, show the tasks there are."""
        from tkinter import messagebox

        name, site = self.task_name(), self.profile.get().strip()
        known = any(s.get("name") == name for s in self.config.alert_schedules)
        try:
            removed = alerttasks.remove(name)
        except (RuntimeError, OSError) as error:
            messagebox.showwarning("没有关闭定时", str(error), parent=self.win)
            return None
        self.config.remove_alert_schedule(name)
        self.config.save()
        self.refresh()
        others = self.others_on()
        if known or removed:
            self.append(f"已关闭站点“{site}”的定时删除。"
                        + (f"还开着的站点：{'、'.join(others)}，在“所有定时任务…”里可以一起删除。" if others else ""))
            return None
        self.append(f"站点“{site}”没有开启定时删除。所有站点的任务在打开的窗口里，选中后点“删除”。")
        return self.manage_tasks()

    def manage_tasks(self):
        return alerttasks.TaskDialog(self)


class ClearRecords:
    """清除记录…: the alerts and checks of one site in the files on this computer."""

    CHOICES = (("all", "全部清除", None), ("old", "只清除 30 天以前的", 30))

    def __init__(self, panel: AlertPanel):
        tk, ttk = panel.app.tk, panel.app.ttk
        self.panel, self.site = panel, panel.profile.get().strip()
        self.win = win = tk.Toplevel(panel.app.root)
        win.title("清除警报记录")
        win.transient(panel.app.root)
        win.resizable(False, False)
        page = ttk.Frame(win, padding=(20, 16))
        page.pack(fill="both", expand=True)
        ttk.Label(page, text=f"清除站点“{self.site}”的警报记录", style="Section.TLabel").pack(anchor="w")
        self.which = tk.StringVar(value="all")
        self.counts = {}
        for value, text, days in self.CHOICES:
            alerts, checks = self.counts[value] = alertlog.count(self.site, days)
            ttk.Radiobutton(page, text=f"{text}　（{alerts:,} 条警报、{checks:,} 次检查）", value=value, variable=self.which,
                            command=self.chosen).pack(anchor="w", pady=(10, 0))
        ttk.Label(page, text="只删除本机的统计记录，网站上的系统关注和定时删除不受影响。", style="Muted.TLabel").pack(
            anchor="w", pady=(14, 0))
        ttk.Label(page, text="清除后不能恢复。", foreground=theme.C["bad"]).pack(anchor="w", pady=(4, 0))
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(16, 0))
        self.button = ttk.Button(row, text="清除", style="Main.TButton", command=self.clear)
        self.button.pack(side="right")
        ttk.Button(row, text="取消", command=win.destroy).pack(side="right", padx=8)
        win.bind("<Escape>", lambda e: win.destroy())
        self.chosen()
        root = panel.app.root
        win.update_idletasks()
        win.geometry(f"+{root.winfo_rootx() + max(0, (root.winfo_width() - win.winfo_reqwidth()) // 2)}"
                     f"+{root.winfo_rooty() + 200}")

    def chosen(self):
        self.button.configure(state="normal" if any(self.counts[self.which.get()]) else "disabled")

    def clear(self):
        from tkinter import messagebox

        days = next(d for value, _, d in self.CHOICES if value == self.which.get())
        try:
            alerts, checks = alertlog.clear(self.site, days)
        except OSError as error:
            messagebox.showwarning("没有清除", f"记录文件写不进去（可能正用 Excel 打开）：{error}", parent=self.win)
            return
        self.win.destroy()
        self.panel.refresh()
        self.panel.append(f"已清除站点“{self.site}”的记录：{alerts} 条警报、{checks} 次检查。")


class MonitorPanel(sdm_gui.App):
    """tidypptsdm's window inside the 数据监控 tab, for the farm chosen at the top.

    Its 导出文件夹 / 结果文件夹 are not picked: they are the farm's 原始数据 and 监控结果 in
    the data folder. The monitor reads the NonEmptyCSVs of every site of the farm."""

    def __init__(self, holder, station: "StationApp"):
        self.tk, self.ttk, self.root, self.station = station.tk, station.ttk, holder, station
        tk, ttk, st = self.tk, self.ttk, station
        self.q = TapQueue()
        self.last_report = self.last_folder = None
        self.busy = self.in_progress = False
        s = sdm_gui.load_settings()
        self.v_data, self.v_out = tk.StringVar(), tk.StringVar()
        self.v_days = tk.StringVar(value=str(s["days"]))
        self.v_width = tk.StringVar(value=str(s["station_width"]))
        self.v_low = tk.StringVar(value=str(s["low_feed_kg"]))
        self.v_unid = tk.StringVar(value=str(s["max_unidentified_pct"]))
        self.v_drop = tk.StringVar(value=str(s["max_feed_drop_pct"]))
        self.v_pigdrop = tk.StringVar(value=str(s.get("pig_drop_pct", 50.0)))
        self.v_stop, self.v_scale = tk.StringVar(value=str(s["stop_hours"])), tk.StringVar(value=str(s["scale_pct"]))
        self.v_station, self.v_format = tk.StringVar(value=s["station"]), tk.StringVar(value=s["format"])
        self.v_end, self.v_time = tk.StringVar(value=s.get("end_date", "")), tk.StringVar(value=s["time"])
        self.farm = tk.StringVar(value=st.station["monitor_farm"])
        self.auto_text, self.sites_text = tk.StringVar(), tk.StringVar()
        self.starts_text, self.when = tk.StringVar(), tk.StringVar()
        self.status = tk.StringVar(value="选择场，然后点“运行监控”；下载完成后也会自动运行。")
        page = ttk.Frame(holder, padding=PAGE, style="Ground.TFrame")
        page.pack(fill="both", expand=True)

        card = theme.Card(page)
        card.outer.pack(fill="x")
        strip = theme.Strip(card.line(pady=(4, 6)), "更改设置 ›", lambda: st.tabs.select(SETTINGS))
        strip.label("场", "StripMuted")
        self.farm_box = strip.add(ttk.Combobox(strip.frame, textvariable=self.farm, state="readonly", width=12))
        self.farm_box.bind("<<ComboboxSelected>>", lambda e: self.show_farm())
        strip.line()
        strip.label("今天的下载", "StripMuted")
        strip.label(self.sites_text)
        strip.line()
        # 全场下载完自动监控 is set on 数据下载 only; here it is shown
        strip.label(self.auto_text, "StripMuted")
        strip.line()
        strip.label("打开", "StripMuted")
        self.folder_links = {}
        for text, var in (("原始数据", self.v_data), ("监控结果", self.v_out)):
            link = self.folder_links[text] = strip.label(text, "StripLink")
            link.configure(cursor="hand2")
            link.bind("<Button-1>", lambda e, v=var: self.open_dir(v.get()))
        st.auto_monitor.trace_add("write", lambda *_: self.show_farm())
        tk.Frame(card.outer, bg=theme.C["border"], height=1).pack(fill="x", padx=1)
        self._build_settings(card.line(pady=(6, 0)))

        bottom = ttk.Frame(page, style="Ground.TFrame")
        bottom.pack(side="bottom", fill="x", pady=(12, 0))
        self.b_run = ttk.Button(bottom, text="▶ 运行监控", style="Ground.Main.TButton", command=self.run)
        self.b_run.pack(side="right")
        self.b_report = ttk.Button(bottom, text="打开报告", style="Ground.TButton", command=self.open_report,
                                   state="disabled")
        self.b_report.pack(side="right", padx=8)
        self.b_folder = ttk.Button(bottom, text="打开结果文件夹", style="Ground.TButton", command=self.open_folder, state="disabled")
        self.b_folder.pack(side="right")
        self.b_export = ttk.Button(bottom, text="导出合并数据…", style="Ground.TButton", command=self.export_data)
        self.b_export.pack(side="right", padx=8)
        self.bar = ttk.Progressbar(bottom, mode="determinate", maximum=1.0, length=200)
        self.bar.pack(side="left")
        ttk.Label(bottom, textvariable=self.status, style="Ground.TLabel").pack(side="left", padx=(12, 0))
        card = theme.Card(page, foot=True)
        self.log_bar = theme.LogBar(card, st.mono_font, self.open_log, "运行信息")
        self.log = self.log_bar.box
        head = card.line(pady=(4, 8))
        ttk.Label(head, text="监控结果", style="Section.TLabel").pack(side="left")
        ttk.Label(head, textvariable=self.when, style="Muted.TLabel").pack(side="left", padx=(12, 0))
        st.stats_link(head, runstats.MONITOR)
        self.results = results.ResultView(st, page, card, self.open_report)
        card.outer.pack(fill="both", expand=True, pady=(10, 0))
        self.log.mark_set("prog", "end")
        self.log.mark_gravity("prog", "left")
        holder.after(100, self._poll)

    def _build_settings(self, box):
        ttk = self.ttk
        head = ttk.Frame(box)
        head.pack(fill="x")
        self.fold = ttk.Label(head, style="Section.TLabel", cursor="hand2")
        self.fold.pack(side="left")
        self.fold_text = ttk.Label(head, style="Muted.TLabel", cursor="hand2")
        self.fold_text.pack(side="left", padx=(12, 0))
        for label in (self.fold, self.fold_text):
            label.bind("<Button-1>", lambda e: self.toggle_settings())
        self.fields = grid = ttk.Frame(box)

        def field(row, column, label, widget, unit=""):
            left = 20 if column else 0
            ttk.Label(grid, text=label).grid(row=row, column=3 * column, sticky="w", padx=(left, 8), pady=3)
            widget.grid(row=row, column=3 * column + 1, sticky="w", pady=3)
            ttk.Label(grid, text=unit, style="Muted.TLabel").grid(row=row, column=3 * column + 2, sticky="w", padx=(6, 0))

        def entry(var, width=8):
            return ttk.Entry(grid, textvariable=var, width=width)

        field(0, 0, "监控天数", entry(self.v_days), "天")
        field(0, 1, "低采食阈值", entry(self.v_low), "kg/天")
        field(0, 2, "未识别报警", entry(self.v_unid), "%")
        field(1, 0, "站号位数", entry(self.v_width), "编号末尾几位是站号")
        field(1, 1, "站采食下降报警", entry(self.v_drop), "%（比前几天平均）")
        field(1, 2, "个体采食骤降", entry(self.v_pigdrop), "%（0 = 不检查）")
        ttk.Label(grid, text="监控到哪天").grid(row=2, column=0, sticky="w", padx=(0, 8), pady=3)
        last = date_field(grid, self.v_end, 11, latest=yesterday, empty="留空")
        last.grid(row=2, column=1, columnspan=2, sticky="w", pady=3)
        ttk.Label(last, text="留空 = 最后一天", style="Muted.TLabel").pack(side="left", padx=(8, 0))
        field(2, 1, "测定站类型", ttk.Combobox(grid, textvariable=self.v_station, state="readonly", width=8,
                                          values=list(sdm_gui.STATION_CHOICES)))
        kinds = ttk.Frame(grid)
        ttk.Radiobutton(kinds, text="Excel", value="xlsx", variable=self.v_format).pack(side="left")
        ttk.Radiobutton(kinds, text="CSV", value="csv", variable=self.v_format).pack(side="left", padx=(8, 0))
        ttk.Label(grid, text="表格格式").grid(row=2, column=6, sticky="w", padx=(20, 8), pady=3)
        kinds.grid(row=2, column=7, columnspan=2, sticky="w")
        ttk.Label(grid, text="测定日期").grid(row=3, column=0, sticky="w", padx=(0, 8), pady=3)
        starts = ttk.Frame(grid)        # as wide as the columns above, however long its text is
        starts.pack_propagate(False)
        starts.grid(row=3, column=1, columnspan=5, sticky="nswe", pady=3)
        ttk.Button(starts, text="按批次设置…", style="Small.TButton", command=self.edit_starts).pack(side="left")
        ttk.Label(starts, textvariable=self.starts_text, style="Muted.TLabel").pack(side="left", padx=(10, 0))
        ttk.Label(grid, text="猪只登记").grid(row=3, column=6, sticky="w", padx=(20, 8), pady=3)
        pigs = ttk.Frame(grid)
        pigs.grid(row=3, column=7, columnspan=2, sticky="w", pady=3)
        ttk.Button(pigs, text="换耳标…", style="Small.TButton", command=self.edit_retags).pack(side="left")
        ttk.Button(pigs, text="离场猪…", style="Small.TButton", command=self.edit_removed).pack(side="left", padx=(6, 0))
        field(4, 0, "停机报警", entry(self.v_stop), "小时以上没有记录")
        field(4, 1, "体重秤报警", entry(self.v_scale), "%（整站一起偏）")
        for var in (self.v_days, self.v_low, self.v_unid, self.v_drop, self.v_pigdrop, self.v_stop, self.v_scale, self.v_end):
            var.trace_add("write", lambda *_: self._draw_fold())
        self.settings_open = bool(self.station.station["monitor_settings_open"])
        self._draw_fold()

    def toggle_settings(self):
        self.settings_open = not self.settings_open
        self.station.station["monitor_settings_open"] = self.settings_open
        settings.save(self.station.station)
        self._draw_fold()

    def _draw_fold(self):
        self.fold.configure(text="监控设置 ▾" if self.settings_open else "监控设置 ▸")
        if self.settings_open:
            self.fields.pack(fill="x", pady=(4, 0))
            self.fold_text.configure(text="点标题收起")
        else:
            self.fields.pack_forget()
            end = self.v_end.get().strip()
            n = len(batches.with_dates(self.farm.get(), self.station.config.schedules, self.station.station))
            self.fold_text.configure(
                text=f"{self.v_days.get()} 天{'，到 ' + end if end else ''} · 低采食 {self.v_low.get()} kg/天 · "
                     f"未识别 {self.v_unid.get()}% · 站下降 {self.v_drop.get()}% · 个体骤降 {self.v_pigdrop.get()}% · "
                     f"停机 {self.v_stop.get()} 小时 · 体重秤 {self.v_scale.get()}%"
                     + (f" · {n} 批设了测定日期" if n else ""))

    def edit_starts(self):
        """测定日期 of each batch of this farm."""
        from tkinter import messagebox

        self.show_farm()
        if not self.farm.get():
            messagebox.showinfo("还没有站点", "请先在“设置”页签保存站点。", parent=self.root)
            return None
        return batches.BatchDates(self.station, self.farm.get(), self.show_farm)

    # ------------------------------------------------------------------ farm
    def show_farm(self, farm: str | None = None):
        st = self.station
        names = st.farm_names()
        self.farm_box.configure(values=names)
        farm = farm or self.farm.get() or (names[0] if names else "")
        self.farm.set(farm)
        st.station["monitor_farm"] = farm
        self.starts_text.set(short_text(batches.short_text(farm, st.config.schedules, st.station), 80))
        self._draw_fold()
        self.show_results(farm)
        root = st.data_root()
        if not farm or not root:
            self.v_data.set("")
            self.v_out.set("")
            self.sites_text.set("先在“设置”页签保存站点并选数据文件夹")
            return
        sites = settings.sites_of(farm, st.profile_names(), st.station) or [farm]
        self.v_data.set(str(Path(root) / farm / settings.RAW))
        self.v_out.set(str(settings.results_folder(root, farm)))
        self.auto_text.set("✓ 下载完自动监控" if st.auto_monitor.get() else "下载完不自动监控")
        paused = settings.paused_sites(st.config.schedules)
        got = {site: settings.downloaded_today("site", site) for site in sites}
        text = "　".join(f"{site} " + ("✓ 已下载" if got[site] else "○ 定时已暂停" if site in paused else "○ 还没下载")
                        for site in sites)
        if len(text) > 24:      # many sites: the links after it stay in the window
            left = list(got.values()).count(False)
            text = f"{len(sites)} 个站点，" + (f"{left} 个还没下载" if left else "都 ✓ 已下载")
        self.sites_text.set(text)

    def show_results(self, farm: str) -> None:
        """What the last monitor of the farm found, here or by a scheduled task."""
        found = results.load(farm) if farm else None
        if not self.results.show(found):
            return
        self.when.set(f"{found['day']} 的数据，{found['at'][5:16].replace('T', ' ')} 运行" if found else "")
        self.last_report, self.last_folder = (Path(found["report"]), Path(found["folder"])) if found else (None, None)
        for button, path in ((self.b_report, self.last_report), (self.b_folder, self.last_folder)):
            button.configure(state="normal" if path and path.exists() else "disabled")

    def _line(self, text: str, tag: str | None) -> None:
        super()._line(text, tag)
        self.log_bar.newest()

    def open_log(self) -> None:
        from tkinter import messagebox

        from tidypptsdm._zh import LOG_NAME

        path = Path(self.v_out.get() or ".") / LOG_NAME
        if self.v_out.get() and path.exists():
            sdd_gui.open_path(path)
        else:
            messagebox.showinfo("没有日志", "这个场还没有运行过监控。", parent=self.root)

    @staticmethod
    def open_dir(path: str):
        if path and Path(path).is_dir():
            sdd_gui.open_path(Path(path))

    def _settings(self) -> dict:
        from tidypptsdm._messages import Abort

        self.show_farm()
        if not self.farm.get():
            raise Abort("还没有站点。请先在“设置”页签保存站点并选数据文件夹。")
        if not Path(self.v_data.get()).is_dir():
            raise Abort(f"场“{self.farm.get()}”还没有下载过数据：{self.v_data.get()} 不存在。")
        settings.save(self.station.station)
        return super()._settings()

    started_by_download = False

    def _work(self, s: dict) -> None:
        """The monitor, and its record for 运行统计."""
        farm, how = self.farm.get(), "自动" if self.started_by_download else "手动"
        self.started_by_download = False
        self.q.listen()
        try:
            self._monitor_farm(s)
            self.record(farm, how, s)
        finally:
            self.q.release()

    @runlog.quiet
    def record(self, farm: str, how: str, s: dict) -> None:
        lines, done = self.q.lines("line"), self.q.held[-1] if self.q.held else ("done", False)
        runlog.keep_log(f"数据监控：场“{farm}”（窗口）", lines)
        first = last = ""
        if done[1]:
            last = Path(done[3]).name        # the folder of the report is the last day
            first = (dt.date.fromisoformat(last) - dt.timedelta(days=int(s["days"]) - 1)).isoformat()
        runlog.monitor_done(how, farm, lines, first, last, done[4] if done[1] else None, ok=bool(done[1]))

    def run(self) -> None:
        super().run()
        if self.busy:
            self.b_export.configure(state="disabled")

    def _done(self, *args) -> None:
        self.b_export.configure(state="normal")
        if args[0] == "export":
            self._exported(args[1])
            return
        super()._done(*args)
        self.show_results(self.farm.get())
        if not args[0] and not self.log_bar.shown:      # the reason is in the lines
            self.log_bar.toggle()
        self.station.stats.refresh()
        self.go_on()

    def go_on(self) -> None:
        site, self.monitor_next = self.monitor_next, None
        if site:
            self.station.start_monitor(site)

    # ------------------------------------------------------------------ 导出合并数据
    exporting = False
    monitor_next: str | None = None     # a site downloaded meanwhile: its farm is monitored after what runs now

    def export_data(self):
        """Ask what to export; the files are written in the background."""
        from tkinter import messagebox

        from tidypptsdm._messages import Abort

        if self.busy:
            return None
        try:
            s = self._settings()
        except Abort as error:
            messagebox.showinfo("没有导出", str(error), parent=self.root)
            return None
        st, farm = self.station, self.farm.get()
        files, clashes = settings.farm_files(st.data_root(), farm, st.profile_names(), st.station)
        if not files:
            messagebox.showinfo("没有导出", f"场“{farm}”的原始数据里还没有数据文件。", parent=self.root)
            return None

        def start(options: dict, problems: list[str]) -> None:
            if self.busy:           # a monitor started while the window was open
                messagebox.showinfo("没有导出", "数据监控正在运行，请等它完成后再导出。", parent=self.root)
                return
            self.busy = self.exporting = True
            for button in (self.b_run, self.b_export):
                button.configure(state="disabled")
            self.status.set("正在导出…")
            self.log.configure(state="normal")
            self.log.delete("1.0", "end")
            self.in_progress = False
            self.log.configure(state="disabled")
            if clashes:
                problems = [f"⚠ 这些测定站在同一个场的多个站点都有数据，没有导出：{settings.clash_text(clashes)}", *problems]
            for line in problems:
                self.q.put(("line", line, "warn"))
            args = self._monitor_args(s)
            options = {**options, "farm": farm, "station": args["station"], "time_zone": args["time_zone"]}
            threading.Thread(target=self._export, args=(files, s["out"], options), daemon=True).start()

        return export.ExportDialog(st, farm, files, start)

    def _export(self, files: list[Path], out: str, options: dict) -> None:
        from tidypptsdm._export import export_zh
        from tidypptsdm._zh import FileSink, TeeSink, open_log

        log = open_log(out)
        sink = TeeSink(sdm_gui._QueueSink(self.q), FileSink(log) if log else None)
        folders = None
        try:
            folders = export_zh(files, out, sink, **options)
        except Exception:  # noqa: BLE001 - never leave the window waiting
            sink.line("✗ 程序出错，详细信息已写入监控结果文件夹里的 tidypptsdm.log。", "bad")
            sink.detail(traceback.format_exc())
        finally:
            if log:
                log.write("\n")
                log.close()
            self.q.put(("done", "export", folders))

    def _exported(self, folders: list[Path] | None) -> None:
        self.busy = self.exporting = False
        self.b_run.configure(state="normal")
        if folders:
            self.last_folder = folders[0] if len(folders) == 1 else folders[0].parent
            self.b_folder.configure(state="normal")
            self.status.set("导出完成，点“打开结果文件夹”查看。")
        else:
            self.bar["value"] = 0
            self.status.set("没有导出，原因见运行信息。")
        self.go_on()

    def _monitor_farm(self, s: dict) -> None:
        st = self.station
        files, clashes = settings.farm_files(st.data_root(), self.farm.get(), st.profile_names(), st.station)
        if clashes:
            self.q.put(("line", "⚠ 这些测定站在同一个场的多个站点都有数据，没有放进监控："
                        + settings.clash_text(clashes), "warn"))
        if not files:
            self.q.put(("line", f"场“{self.farm.get()}”的原始数据里还没有数据文件（NonEmptyCSVs）。", "bad"))
            self.q.put(("done", False, None, None, 0, 0))
            return
        dates, problems = batches.station_dates(self.farm.get(), st.config, st.station)
        for line in problems:
            self.q.put(("line", line, "warn"))
        missing = settings.not_downloaded(st.data_root(), self.farm.get(), st.profile_names(), st.station)
        self._run({**s, "data": files, "test_dates": dates, "not_downloaded": missing})

    def _run(self, s: dict) -> None:
        """As tidypptsdm's _work(), which does not hand over what the monitor found."""
        from tidypptsdm._watch import listed
        from tidypptsdm._zh import FileSink, TeeSink, open_log, run_zh

        log = open_log(s["out"])
        sink = TeeSink(sdm_gui._QueueSink(self.q), FileSink(log) if log else None)
        found = None
        try:
            found = run_zh(s["data"], s["out"], sink, format=s["format"], end_date=s["end_date"] or None,
                           **self._monitor_args(s))
        except Exception:  # noqa: BLE001 - never leave the window waiting
            sink.line("✗ 程序出错，详细信息已写入监控结果文件夹里的 tidypptsdm.log。", "bad")
            sink.detail(traceback.format_exc())
        finally:
            if log:
                log.write("\n")
                log.close()
        if found is None:
            self.q.put(("done", False, None, None, 0, 0))
            return
        results.save(self.farm.get(), found, s.get("not_downloaded"))
        levels = listed(found["watch"].alerts)["level"]      # as many as the tab shows
        self.q.put(("done", True, found["report"], found["folder"], int((levels != "absent").sum()),
                    int((levels == "danger").sum())))

    @staticmethod
    def _monitor_args(s: dict) -> dict:
        return {**sdm_gui.App._monitor_args(s), "test_dates": s.get("test_dates"),
                "not_downloaded": s.get("not_downloaded"), "time_zone": zone.for_data()}


class StationApp(sdd_gui.App):
    def __init__(self, root, config: Config):
        self.station = settings.load()
        sdd_gui.AlertPanel = AlertPanel          # the panel that tidypptsdd's App puts in the tab
        self.fill_jobs: list[tuple] = []         # 补下选中的: what is still to be downloaded
        super().__init__(root, config)
        self.messages = TapQueue()
        self.monitor = MonitorPanel(self.monitor_tab, self)
        self.stats = StatsPage(self, self.stats_tab)
        self.monitor.show_farm()
        for name in ("url", "username", "profile", "download_path", "browser"):
            self.v[name].trace_add("write", lambda *_: self.update_strip())
        self.headless.trace_add("write", lambda *_: self.update_strip())
        self.farm.trace_add("write", lambda *_: self.update_strip())
        self.update_strip()
        self.tabs.select(ALERTS if config.profiles else SETTINGS)   # a site comes first
        self.on_tab()
        runlog.tidy()
        runlog.note_plan(config, self.station)
        self.stats.refresh()
        self.nav.link("使用说明", guide.open_guide, button=True)
        self.look_link = self.nav.link("", self.toggle_look)
        if update.app_root():            # the exe; a Python package is updated with pip
            self.nav.link("检查更新", lambda: UpdateDialog(self))
        self.nav_zoom = self.nav.zoomer(self.step_zoom)
        self.doing = self.nav.tag()
        self.show_doing()
        self.show_look()
        for step, keys in ((-1, ("minus", "KP_Subtract")), (1, ("equal", "plus", "KP_Add")), (0, ("0", "KP_0"))):
            for key in keys:
                root.bind(f"<Control-Key-{key}>", lambda e, step=step: self.step_zoom(step))
        root.after(3000, self.follow_system)
        self.got: set[str] = set()       # the sites downloaded in this window today, whatever the days
        self.today, self.runs_seen = dt.date.today(), self.runs_stamp()
        root.after(30_000, self.tick)

    def come_forward(self):
        """The program was started again: show this window instead of a second one."""
        root = self.root
        if root.state() in ("iconic", "withdrawn"):
            root.deiconify()
        root.lift()
        root.attributes("-topmost", True)       # above the others, also when Windows keeps the focus
        root.after(300, lambda: root.attributes("-topmost", False))
        root.focus_force()

    def show_doing(self):
        """What the program is doing now, in the tag at the top: also seen from the other pages."""
        if single.asked():
            self.come_forward()
        busy = [text for text, on in (
            (f"下载中 {self.percent()}".strip(), str(self.start_button.cget("state")) == "disabled"),
            ("监控中", self.monitor.busy), ("处理警报中", self.alerts.busy)) if on]
        text, style = ("◐ " + "，".join(busy), "Warn.Tag.TLabel") if busy else ("● 空闲", "Ok.Tag.TLabel")
        if str(self.doing.cget("text")) != text:
            self.doing.configure(text=text, style=style)
        self.root.after(500, self.show_doing)

    def percent(self) -> str:
        return f"{float(self.progress.cget('value')) / float(self.progress.cget('maximum')):.0%}" if self.total else ""

    # ------------------------------------------------------------------ left open for days
    def tick(self):
        """Twice a minute: a new day has begun, or a scheduled task has run meanwhile."""
        try:
            zone.refresh()
            self.show_clock()
            self.new_day()
            seen = self.runs_stamp()
            if seen != self.runs_seen:
                self.runs_seen = seen
                self.stats.refresh()
                if not self.monitor.busy:
                    self.monitor.show_farm()
        finally:
            self.root.after(30_000, self.tick)

    @staticmethod
    def runs_stamp():
        try:
            return runlog.path().stat().st_mtime_ns
        except OSError:
            return None

    def new_day(self):
        """昨天, 前天 and 近7天 are those of the new day; dates that were typed stay. Not during a download."""
        today = dt.date.today()
        if today == self.today or self.before_fill or str(self.start_button.cget("state")) == "disabled":
            return
        chosen, before = (self.v["date_start"].get().strip(), self.v["date_end"].get().strip()), self.today
        self.today = today
        self.got.clear()
        for back, span in self.date_buttons.values():
            if chosen == self.quick_range(back, span, before):
                self.quick_dates(back, span)
        self.mark_dates()
        if not self.monitor.busy:
            self.monitor.show_farm()
        self.stats.refresh()
        self.alerts.refresh()

    @staticmethod
    def quick_range(back: int, span: int, today: dt.date) -> tuple[str, str]:
        end = today - dt.timedelta(days=back)
        return (end - dt.timedelta(days=span - 1)).isoformat(), end.isoformat()

    # ------------------------------------------------------------------ larger and smaller
    def step_zoom(self, step: int):
        """－, ＋, or a click on the number (0) for 100 %."""
        at = scale.ZOOMS.index(scale.ZOOM) + step if step else scale.ZOOMS.index(1.0)
        if 0 <= at < len(scale.ZOOMS) and scale.ZOOMS[at] != scale.ZOOM:
            self.set_zoom(scale.ZOOMS[at])

    def set_zoom(self, zoom: float):
        """Show everything in this size at once, and next time too. What is running goes on."""
        theme.zoom(self.root, zoom)
        self.root.minsize(960, 640)
        make_room(self.root)
        if picture := app_icon(self.root, 34):
            self.nav.picture.configure(image=picture)
            self.nav.picture.image = picture
        self.nav.show()
        for label in (self.alerts.warning_label, self.monitor.results.detail):      # as wide as they are now
            label.event_generate("<Configure>", width=label.winfo_width())
        self.stats.resize()
        self.monitor.results.days.resize()
        self.nav_zoom.show()
        self.station["zoom"] = zoom
        settings.save(self.station)

    # ------------------------------------------------------------------ 时区
    def show_clock(self):
        self.clock.set(f"现在 {dt.datetime.now():%m-%d %H:%M}")

    def show_zone(self):
        self.zones = zone.choices()
        self.zone_box.configure(values=list(self.zones))
        self.zone_box.set(next(text for text, value in self.zones.items() if value == zone.name))
        self.show_clock()

    def set_zone(self):
        """时区 was chosen: from now on everything goes by this clock, the daily tasks too."""
        from tkinter import messagebox

        chosen = self.zones[self.zone_box.get()]
        self.zone_box.selection_clear()
        if chosen == zone.name:
            return
        if self.before_fill or self.monitor.busy or self.alerts.busy or str(self.start_button.cget("state")) == "disabled":
            self.show_zone()
            messagebox.showinfo("没有改时区", "正在下载、监控或处理警报，请等它完成后再改时区。", parent=self.root)
            return
        zone.use(chosen)
        self.station["zone"] = chosen
        settings.save(self.station)
        self.show_zone()
        problems = self.renew_tasks()
        self.new_day()                  # it may be another day there
        self.stats.refresh()
        if problems:
            messagebox.showwarning("有定时任务没有改", "这些定时下载任务仍按原来的时区运行，请在“定时下载任务…”里逐个重新保存：\n\n"
                                   + "\n".join(problems), parent=self.root)

    def renew_tasks(self) -> list[str]:
        """Each daily task in Windows again, at its time on the chosen clock. Returns what went wrong."""
        from . import farmtask

        problems = []
        for entry in self.config.schedules if os.name == "nt" else []:
            try:
                (farmtask.register if farmtask.is_farm_task(entry) else sdd_gui.register_schedule)(entry)
            except (RuntimeError, ValueError, OSError, KeyError) as error:
                problems.append(f"{entry.get('name')}：{error}")
        return problems

    # ------------------------------------------------------------------ light and dark
    def toggle_look(self):
        self.look.set("light" if theme.is_dark() else "dark")
        self.set_look()

    def set_look(self):
        """外观 was chosen: keep it, and show it at once."""
        self.station["look"] = self.look.get()
        settings.save(self.station)
        self.show_look()

    def show_look(self):
        look = self.look.get() if self.look.get() in theme.LOOKS else theme.system_look()
        if theme.is_dark() != (look == "dark"):
            theme.switch(self.root, look)
            self.nav.show()
            self.stats.draw()
            self.monitor.results.days.draw()
        self.look_link.configure(text="浅色模式" if theme.is_dark() else "深色模式")

    def follow_system(self):
        """跟随系统: Windows was changed while the program is open."""
        if self.look.get() not in theme.LOOKS:
            self.show_look()
        self.root.after(3000, self.follow_system)

    # ------------------------------------------------------------------ layout
    def _build(self):
        tk, ttk = self.tk, self.ttk
        self.v["locations"].set("")         # chosen anew each time, see fresh_locations()
        self.farm, self.alert_url = tk.StringVar(), tk.StringVar()
        self.layout_text, self.site_text = tk.StringVar(), tk.StringVar()
        self.farm_text, self.account_text, self.folder_text = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self.now_text, self.task_count = tk.StringVar(), tk.StringVar()
        self.stats_text = {kind: tk.StringVar() for kind in (runstats.DOWNLOAD, runstats.MONITOR)}
        self.schedule_scope = tk.StringVar(value="site")
        self.scope_site, self.scope_farm = tk.StringVar(), tk.StringVar()
        self.auto_monitor = tk.BooleanVar(value=bool(self.station["monitor_after_download"]))
        self.tabs = ttk.Notebook(self.root, style="Main.TNotebook", padding=0)
        self.alerts_tab, self.download_tab, self.monitor_tab, self.stats_tab, self.settings_tab = (
            ttk.Frame(self.tabs, style="Ground.TFrame") for _ in range(5))
        for tab, text in ((self.alerts_tab, "系统关注"), (self.download_tab, "数据下载"),
                          (self.monitor_tab, "数据监控"), (self.stats_tab, "运行统计"), (self.settings_tab, "设置")):
            self.tabs.add(tab, text=text)
        self.nav = theme.NavBar(self.root, self.tabs, "测定站一站式", app_icon(self.root, 34))
        self.doing = None
        self.nav.frame.pack(fill="x")
        self.tabs.pack(fill="both", expand=True)
        self.tabs.bind("<<NotebookTabChanged>>", lambda e: self.on_tab(), add="+")
        self._build_settings()
        self._build_download()
        for name in ("profile", "download_path"):
            self.v[name].trace_add("write", lambda *_: self.update_layout())
        for name in ("profile", "locations"):
            self.v[name].trace_add("write", lambda *_: self.update_scope())
        self.v["locations"].trace_add("write", lambda *_: self.typed_for())
        self.farm.trace_add("write", lambda *_: (self.update_layout(), self.update_scope()))
        self.schedule_scope.trace_add("write", lambda *_: self.scope_name())
        self.refresh_groups()
        self.refresh_schedule_count()

    def _build_download(self):
        ttk, v = self.ttk, self.v
        page = ttk.Frame(self.download_tab, padding=PAGE, style="Ground.TFrame")
        page.pack(fill="both", expand=True)

        card = theme.Card(page, foot=True)
        card.outer.pack(fill="x")
        options = card.foot()
        strip = theme.Strip(card.line(pady=(4, 6)), "更改设置 ›", lambda: self.tabs.select(SETTINGS))
        strip.label("站点", "StripMuted")
        self.profile_box = strip.add(ttk.Combobox(strip.frame, textvariable=v["profile"], state="readonly", width=12,
                                                  values=self.profile_names()))
        self.profile_box.bind("<<ComboboxSelected>>", lambda e: self.load_profile(v["profile"].get()))
        strip.label(self.farm_text, "StripMuted")
        strip.line()
        strip.label(self.account_text)
        strip.line()
        self.headless_label = strip.label("")
        strip.line()
        strip.label("保存到", "StripMuted")
        strip.label(self.folder_text)

        self.tk.Frame(card.outer, bg=theme.C["border"], height=1).pack(fill="x", padx=1)
        form = card.line(pady=(10, 10))
        form.columnconfigure(1, weight=1)
        ttk.Label(form, text="测定站").grid(row=0, column=0, sticky="w", padx=(0, 12))
        ttk.Entry(form, textvariable=v["locations"]).grid(row=0, column=1, sticky="ew")
        self.clear_button = ttk.Button(form, text="清除", style="Small.TButton", command=lambda: v["locations"].set(""))
        self.clear_button.grid(row=0, column=2, padx=(8, 0))
        ttk.Label(form, text="如 606, 607、601-610 或分组名", style="Muted.TLabel").grid(row=0, column=3, padx=(10, 0))
        self.group_bar = ttk.Frame(form)
        self.group_bar.grid(row=1, column=1, columnspan=3, sticky="ew", pady=(6, 0))
        ttk.Label(form, textvariable=v["stations"], style="Hint.TLabel").grid(
            row=2, column=1, columnspan=3, sticky="w", pady=(4, 0))
        ttk.Label(form, text="日期").grid(row=3, column=0, sticky="w", pady=(6, 0))
        dates = ttk.Frame(form)
        dates.grid(row=3, column=1, columnspan=3, sticky="ew", pady=(6, 0))
        self.date_fields = {}
        for i, name in enumerate(("date_start", "date_end")):
            if i:
                ttk.Label(dates, text="至").pack(side="left", padx=8)
            field = self.date_fields[name] = date_field(dates, v[name], marks=self.missing_days, latest=yesterday,
                                                        on_pick=lambda name=name: self.keep_order(name))
            field.pack(side="left", padx=(0, 6 * i))
        self.date_buttons = {}
        for text, back, span in (("昨天", 1, 1), ("前天", 2, 1), ("近7天", 1, 7)):
            button = ttk.Button(dates, text=text, command=lambda b=back, s=span: self.quick_dates(b, s))
            button.pack(side="left", padx=(6, 0))
            self.date_buttons[button] = (back, span)
        ttk.Label(dates, text="年-月-日，逐天下载", style="Muted.TLabel").pack(side="left", padx=(12, 0))
        for name in ("date_start", "date_end"):
            v[name].trace_add("write", lambda *_: self.mark_dates())
        self.mark_dates()
        ttk.Checkbutton(options, text="全场下载完自动监控", style="Foot.TCheckbutton", variable=self.auto_monitor,
                        command=self.save_station).pack(side="left")
        ttk.Checkbutton(options, text="已下载完整的也重新下载", style="Foot.TCheckbutton", variable=self.again).pack(side="left", padx=(16, 0))
        ttk.Button(options, text="所有定时任务…", style="Foot.TButton", command=self.manage_schedules).pack(side="right")
        self.schedule_button = ttk.Button(options, text="添加定时…", style="Foot.TButton", command=self.add_schedule)
        self.schedule_button.pack(side="right", padx=8)
        ttk.Label(options, textvariable=v["schedule_count"], style="LogLink.TLabel").pack(side="right")
        ttk.Label(options, text="每天定时：", style="LogLink.TLabel").pack(side="right")

        # from the bottom up, so that a low window shrinks the table and not the buttons
        bottom = ttk.Frame(page, style="Ground.TFrame")
        bottom.pack(side="bottom", fill="x", pady=(12, 0))
        self.start_button = ttk.Button(bottom, text="▶ 开始下载", style="Ground.Main.TButton", command=self.start)
        self.start_button.pack(side="right")
        self.stop_button = ttk.Button(bottom, text="停止", style="Ground.Stop.TButton", command=self.stop, state="disabled")
        self.stop_button.pack(side="right", padx=8)
        ttk.Button(bottom, text="打开保存文件夹", style="Ground.TButton", command=self.open_folder).pack(side="right")
        self.progress = ttk.Progressbar(bottom, mode="determinate", length=200)
        self.progress.pack(side="left")
        ttk.Label(bottom, textvariable=self.now_text, style="Ground.TLabel").pack(side="left", padx=(12, 0))
        card = theme.Card(page, foot=True)
        card.outer.pack(fill="both", expand=True, pady=(12, 0))
        self.log_bar = theme.LogBar(card, self.mono_font, self.show_download_log)
        self.log_box = self.log_bar.box
        head = card.line(pady=(4, 8))
        ttk.Label(head, text="下载进度", style="Section.TLabel").pack(side="left")
        numbers = ttk.Frame(head, width=1)
        numbers.pack(side="left")
        ttk.Label(head, textvariable=v["status"], style="Muted.TLabel").pack(side="left", padx=(12, 0))
        self.stats_link(head, runstats.DOWNLOAD)
        self.table = ProgressTable(card.wide(), self.site_folder, sdd_gui.open_path, numbers)

    def stats_link(self, head, kind: str):
        """近30天 in short on the right of a title; a click opens 运行统计."""
        link = self.ttk.Label(head, text="运行统计 ›", style="Strong.TLabel", cursor="hand2")
        link.pack(side="right")
        text = self.ttk.Label(head, textvariable=self.stats_text[kind], style="Muted.TLabel", cursor="hand2")
        text.pack(side="right", padx=(0, 10))
        for label in (link, text):
            label.bind("<Button-1>", lambda e: self.tabs.select(STATS))

    def _build_settings(self):
        ttk, v = self.ttk, self.v
        page = ttk.Frame(self.settings_tab, padding=PAGE, style="Ground.TFrame")
        page.pack(fill="both", expand=True)
        for column in (0, 1):
            page.columnconfigure(column, weight=1, uniform="half")

        def section(title, row, column=0, span=1):
            card = theme.Card(page)
            card.outer.grid(row=row, column=column, columnspan=span, sticky="nsew", padx=(12 if column else 0, 0),
                            pady=(10 if row else 0, 0))
            ttk.Label(card.line(pady=(2, 4)), text=title, style="Section.TLabel").pack(anchor="w")
            return card.line(pady=(0, 2), fill="both", expand=True)

        box = section("站点与账号", 0, span=2)
        box.columnconfigure(1, weight=1)
        self.site_tree = tree = ttk.Treeview(box, columns=("站点", "所属场", "网址"), show="headings", height=6,
                                             selectmode="browse")
        for name, width in (("站点", 100), ("所属场", 90), ("网址", 180)):
            tree.heading(name, text=name, anchor="w")
            tree.column(name, width=width, anchor="w")
        tree.grid(row=0, column=0, sticky="ns", padx=(0, 20))
        tree.bind("<<TreeviewSelect>>", lambda e: self.pick_site())
        form = ttk.Frame(box)
        form.grid(row=0, column=1, sticky="nsew")
        form.columnconfigure((1, 3), weight=1)

        def field(row, column, label, var, span=1, **options):
            ttk.Label(form, text=label).grid(row=row, column=2 * column, sticky="w", pady=4,
                                             padx=(16 if column else 0, 8))
            entry = ttk.Entry(form, textvariable=var, width=10, **options)
            entry.grid(row=row, column=2 * column + 1, columnspan=span, sticky="ew", pady=4)
            return entry

        self.name_entry = field(0, 0, "站点", v["profile"])
        field(0, 1, "所属场", self.farm)
        field(1, 0, "网址", v["url"])
        field(1, 1, "用户名", v["username"])
        field(2, 0, "密码", v["password"], show="●")
        remember = ttk.Frame(form)
        remember.grid(row=2, column=2, columnspan=2, sticky="w", padx=(16, 0))
        ttk.Checkbutton(remember, text="记住密码", variable=self.remember,
                        state="normal" if self.can_remember else "disabled").pack(side="left")
        ttk.Label(remember, text="加密保存在本机" if self.can_remember else "", style="Muted.TLabel").pack(side="left")
        field(3, 0, "关注页面", self.alert_url, span=3)
        ttk.Label(form, text="可不填：默认打开 网址/system/AlarmPage.web，再不行从“维护”菜单进入",
                  style="Muted.TLabel").grid(row=4, column=1, columnspan=3, sticky="w")
        buttons = ttk.Frame(form)
        buttons.grid(row=5, column=0, columnspan=4, sticky="ew", pady=(10, 0))
        ttk.Button(buttons, text="保存站点", style="Accent.TButton", command=self.save_profile).pack(side="left")
        ttk.Button(buttons, text="新建", command=self.new_profile).pack(side="left", padx=8)
        ttk.Button(buttons, text="删除", command=self.delete_profile).pack(side="left")
        ttk.Label(buttons, textvariable=self.site_text, style="Hint.TLabel").pack(side="left", padx=(12, 0))

        box = section("保存位置", 1, span=2)
        box.columnconfigure(1, weight=1)
        ttk.Label(box, text="数据文件夹").grid(row=0, column=0, padx=(0, 10))
        folder = ttk.Entry(box, textvariable=v["download_path"])
        folder.grid(row=0, column=1, sticky="ew")
        folder.bind("<FocusOut>", lambda e: self.save_choices())
        ttk.Button(box, text="选择…", command=self.browse).grid(row=0, column=2, padx=8)
        ttk.Button(box, text="打开", command=self.open_folder).grid(row=0, column=3)
        ttk.Label(box, textvariable=self.layout_text, style="Muted.TLabel").grid(
            row=1, column=1, columnspan=3, sticky="w", pady=(6, 0))

        box = section("运行方式", 2)
        row = ttk.Frame(box)
        row.pack(anchor="w")
        ttk.Label(row, text="浏览器").pack(side="left", padx=(0, 12))
        for text, value in (("Edge", "edge"), ("Chrome", "chrome")):
            ttk.Radiobutton(row, text=text, value=value, variable=v["browser"], command=self.save_choices).pack(
                side="left", padx=(0, 12))
        ttk.Checkbutton(box, text="后台运行（不显示浏览器窗口）", variable=self.headless,
                        command=self.save_choices).pack(anchor="w", pady=(6, 0))

        row = ttk.Frame(box)
        row.pack(anchor="w", pady=(6, 0))
        self.look = self.tk.StringVar(value=self.station["look"])
        ttk.Label(row, text="外观").pack(side="left", padx=(0, 24))
        for text, value in (("跟随系统", "system"), ("浅色", "light"), ("深色", "dark")):
            ttk.Radiobutton(row, text=text, value=value, variable=self.look, command=self.set_look).pack(side="left", padx=(0, 12))

        row = ttk.Frame(box)
        row.pack(anchor="w", pady=(6, 0))
        ttk.Label(row, text="时区").pack(side="left", padx=(0, 24))
        self.zone_box = ttk.Combobox(row, state="readonly", width=26, height=16)
        self.zone_box.pack(side="left")
        self.zone_box.bind("<<ComboboxSelected>>", lambda e: self.set_zone())
        self.clock = self.tk.StringVar()
        ttk.Label(row, textvariable=self.clock, style="Muted.TLabel").pack(side="left", padx=(12, 0))
        self.show_zone()

        box = section("定时任务", 2, 1)
        ttk.Label(box, textvariable=self.task_count).pack(anchor="w")
        row = ttk.Frame(box)
        row.pack(anchor="w", pady=(4, 0))
        ttk.Button(row, text="定时下载任务…", command=self.manage_schedules).pack(side="left")
        ttk.Button(row, text="定时删除任务…", command=lambda: self.alerts.manage_tasks()).pack(side="left", padx=8)
        row = ttk.Frame(box)
        row.pack(anchor="w", pady=(4, 0))
        self.notify = self.tk.BooleanVar(value=bool(self.station["notify"]))
        ttk.Checkbutton(row, text="下载失败或有严重警报时，在屏幕右下角通知", variable=self.notify,
                        command=self.save_station).pack(side="left")
        ttk.Button(row, text="试一下", style="Small.TButton", command=self.try_notify).pack(side="left", padx=8)

        box = ttk.Frame(page, style="Ground.TFrame")
        box.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        ttk.Label(box, text=f"版本 {__version__}，站点、密码和定时任务保存在本机，更新或重装不会丢失", style="Ground.Muted.TLabel").pack(side="left")
        ttk.Button(box, text="打开发布页", style="Ground.TButton", command=UpdateDialog.open_page).pack(side="right")
        ttk.Button(box, text="备用网址（GitHub）", style="Ground.TButton", command=guide.open_backup).pack(side="right", padx=8)
        ttk.Button(box, text="使用说明", style="Ground.TButton", command=guide.open_guide).pack(side="right")
        self.fill_sites()

    def try_notify(self):
        """试一下: a message as the scheduled tasks show it."""
        from tkinter import messagebox

        answer: list[str] = []
        thread = threading.Thread(target=lambda: answer.append(notify.show(
            "tidyppt-station 通知测试", ["定时下载重试后仍然失败，或监控发现严重警报时，会这样通知。"])), daemon=True)
        thread.start()

        def wait():
            if thread.is_alive():
                self.root.after(100, wait)
            elif answer and answer[0]:
                messagebox.showwarning("没有显示通知", answer[0], parent=self.root)

        wait()

    def on_tab(self):
        """系统关注 shows the site chosen on 数据下载; 数据监控 that site's farm."""
        if not getattr(self, "alerts", None):
            return
        current = self.tabs.index("current")
        if current == ALERTS:
            self.alerts.show_site(self.v["profile"].get().strip())
        elif current == MONITOR and getattr(self, "monitor", None) and not self.monitor.busy:
            self.monitor.show_farm(self.site_farm())
        elif current == STATS:
            self.stats.show_farm(self.site_farm())
        elif current == SETTINGS:
            self.refresh_schedule_count()
        if current == DOWNLOAD:
            self.stats.refresh()

    def update_strip(self):
        """The green line of 数据下载: where it downloads from and to."""
        site = self.v["profile"].get().strip()
        self.farm_text.set(f"所属场 {self.site_farm()}" if site else "请选择站点")
        account = " · ".join(filter(None, (self.v["url"].get().strip(), self.v["username"].get().strip())))
        self.account_text.set(short_path(account) or "还没有填网址和账号")
        hidden, browser = self.headless.get(), "Chrome" if self.v["browser"].get() == "chrome" else "Edge"
        self.headless_label.configure(text=f"✓ {browser} 后台运行" if hidden else f"{browser} 显示窗口",
                                      style="StripOk.TLabel" if hidden else "StripMuted.TLabel")
        self.folder_text.set(short_path(self.site_folder(site)) or "还没有选数据文件夹")
        self.nav.line.configure(text=" · ".join(filter(None, (f"v{__version__}", short_text(site, 10)))))

    def missing_days(self) -> tuple[set[str], str]:
        """For the calendar: the days of this site whose data are not complete."""
        return self.stats.missing_days.get(self.v["profile"].get().strip(), set()), "红色：还有数据没下载到"

    def keep_order(self, name: str):
        """A first day after the last one, or the other way round, makes it one day."""
        first, last = self.v["date_start"].get().strip(), self.v["date_end"].get().strip()
        if first > last:
            self.v["date_end" if name == "date_start" else "date_start"].set(self.v[name].get())

    def mark_dates(self):
        chosen = self.v["date_start"].get().strip(), self.v["date_end"].get().strip()
        for button, (back, span) in self.date_buttons.items():
            on = chosen == self.quick_range(back, span, dt.date.today())
            button.configure(style="SmallOn.TButton" if on else "Small.TButton")

    def refresh_groups(self):
        ttk = self.ttk
        for child in self.group_bar.winfo_children():
            child.destroy()
        self.group_buttons = {}
        for name in self.groups_of(self.v["profile"].get().strip())[:8]:
            button = self.group_buttons[name] = ttk.Button(self.group_bar, text=name,
                                                           command=lambda n=name: self.toggle_group(n))
            button.pack(side="left", padx=(0, 6))
        ttk.Button(self.group_bar, text="管理分组…", style="Small.TButton", command=self.manage_groups).pack(side="left")
        self.update_stations()

    def groups_of(self, site: str) -> list[str]:
        return groups.offered(site, self.config, self.station)

    def typed_locations(self) -> list[str]:
        return self.v["locations"].get().replace("，", ",").replace(",", " ").split()

    def toggle_group(self, name: str):
        parts = self.typed_locations()
        if name in parts:
            self.v["locations"].set(" ".join(part for part in parts if part != name))
        else:
            self.add_to_locations(name)

    def update_stations(self):
        chosen = self.typed_locations()
        site = self.v["profile"].get().strip()
        try:
            text = (station_summary(parse_locations(" ".join(chosen), groups.for_site(site, self.config, self.station)))
                    if chosen else "填写测定站编号（如 606, 607 或 601-610），或点上面的分组")
        except ValueError as error:
            text = f"⚠ {error}"
        self.v["stations"].set(text)
        self.clear_button.configure(state="normal" if chosen else "disabled")
        for name, button in self.group_buttons.items():
            button.configure(style="PickOn.TButton" if name in chosen else "Pick.TButton",
                             text=f"✓ {name}" if name in chosen else name)

    def manage_groups(self):
        dialog = GroupDialog(self)
        dialog.win.geometry("680x420")
        dialog.listbox.configure(selectbackground=theme.C["select"], selectforeground=theme.C["text"],
                                 highlightbackground=theme.C["border"], highlightcolor=theme.C["border"])
        dialog.spec.configure(highlightbackground=theme.C["line"], highlightcolor=theme.C["accent"])
        return dialog

    def save_choices(self):
        """What is chosen on 设置 is kept at once, also when nothing is downloaded."""
        self.remember_choices()
        try:
            self.config.save()
        except OSError:
            pass

    def browse(self):
        super().browse()
        self.save_choices()

    # ------------------------------------------------------------------ farms and folders
    def data_root(self) -> str:
        return self.v["download_path"].get().strip()

    def site_farm(self, site: str | None = None) -> str:
        site = (site if site is not None else self.v["profile"].get()).strip()
        if site == self.v["profile"].get().strip() and self.farm.get().strip():
            return self.farm.get().strip()
        return settings.farm_of(site, self.station) if site else ""

    def farm_names(self) -> list[str]:
        return settings.farms(self.profile_names(), self.station)

    def site_folder(self, site: str) -> str:
        root = self.data_root()
        return str(settings.raw_folder(root, site, self.station)) if root and site else root

    def update_layout(self):
        site, root = self.v["profile"].get().strip(), self.data_root()
        if not site or not root:
            self.layout_text.set("每个场一个文件夹：原始数据（下载的 CSV）和监控结果（报告）")
            return
        farm = self.farm.get().strip() or site
        s = {**self.station, "farms": {**self.station.get("farms", {}), site: farm}}
        raw = settings.raw_folder(root, site, s).relative_to(root)
        results = settings.results_folder(root, farm).relative_to(root)
        self.layout_text.set(f"“{site}”下载到 {raw}，监控结果在 {results}（都在数据文件夹里）")

    def update_scope(self):
        site = self.v["profile"].get().strip()
        farm = self.farm.get().strip() or site
        s = {**self.station, "farms": {**self.station.get("farms", {}), site: farm}}
        sites = settings.sites_of(farm, self.profile_names(), s) if farm else []
        if site and site not in sites:
            sites.append(site)
        self.scope_site.set(f"当前站点“{site}”" if site else "当前站点")
        order = " → ".join(sites)
        self.scope_farm.set(f"整个场“{farm}”（{order}，依次下载，全部下完后监控）" if farm
                            else "整个场（依次下载场里的每个站点）")

    def scope_name(self):
        """The task's default name: 一场全场 for the whole farm, else the first station or group.
        Not the name of a task for something else, which the new one would replace."""
        from . import farmtask

        site, typed = self.v["profile"].get().strip(), self.v["locations"].get().strip()
        if self.schedule_scope.get() == "farm":
            name = f"{self.site_farm()}全场"
            same = farmtask.is_farm_task(self.config.schedule(name))
        else:
            name = farmtask.first_of(typed)
            task = self.config.schedule(name) or {}
            same = (task.get("profile"), task.get("locations")) == (site, typed) and not farmtask.is_farm_task(task)
        self.default_name = name if same or not name else farmtask.free_name(self.config, name, site)
        self.v["schedule_name"].set(self.default_name)

    def make_schedule(self, parent=None):
        """The parent of the questions is the window 添加定时, when that is open."""
        from tkinter import messagebox

        from . import farmtask

        if self.schedule_scope.get() != "farm":
            name = self.v["schedule_name"].get().strip() or self.v["locations"].get().strip()
            if farmtask.may_use(self.config, name, parent or self.root):
                super().make_schedule()
            return
        site = self.v["profile"].get().strip()
        if not site or self.config.profile(site) is None:
            messagebox.showwarning("没有设置定时", "请先保存站点。", parent=self.root)
            return
        if not self.save_profile(quiet=True):
            return
        self.remember_choices()
        self.config.save()
        farm = self.site_farm(site)
        name = self.v["schedule_name"].get().strip() or f"{farm}全场"
        return farmtask.AddFarmTask(self, farm, name, self.v["schedule_time"].get().strip())

    def add_schedule(self):
        return AddSchedule(self)

    def manage_schedules(self):
        from . import farmtask

        return farmtask.schedule_dialog_class()(self)

    def refresh_schedule_count(self):
        super().refresh_schedule_count()
        n = len(self.config.alert_schedules)
        if getattr(self, "stats", None):         # a task was added, changed, paused or deleted
            runlog.note_plan(self.config, self.station)
            self.stats.refresh()
        self.task_count.set(f"定时下载：{self.v['schedule_count'].get()}；定时删除系统关注：" + (f"{n} 个" if n else "没有"))

    def save_station(self):
        self.station["monitor_after_download"] = bool(self.auto_monitor.get())
        self.station["notify"] = bool(self.notify.get())
        settings.save(self.station)
        runlog.note_plan(self.config, self.station)

    # ------------------------------------------------------------------ sites
    def fill_sites(self):
        """The list on 设置, with the current site selected."""
        tree, current = self.site_tree, self.v["profile"].get().strip()
        tree.delete(*tree.get_children())
        self.shown_site = ""
        for i, p in enumerate(self.config.profiles):
            item = tree.insert("", "end", iid=str(i), values=(p.name, settings.farm_of(p.name, self.station), p.url))
            if p.name == current:
                self.shown_site = p.name
                tree.selection_set(item)
                tree.see(item)

    def pick_site(self):
        chosen = self.site_tree.selection()
        if chosen:
            name = self.config.profiles[int(chosen[0])].name
            if name != self.shown_site:   # a click, not the selection that fill_sites sets
                self.site_text.set("")
                self.load_profile(name)

    # ------------------------------------------------------------------ 测定站
    #
    # The field starts empty, and again for another site: what was typed last may be for other
    # stations or for another site. 补下 puts its own stations in the field for a while
    # (before_fill is set) and end_fill() puts back what was there.
    locations_site = ""         # the site that the text in the field is for; "" for one not saved yet

    def typed_for(self):
        """The field was changed: it is for the site that is chosen."""
        if not self.before_fill:
            site = self.v["profile"].get().strip()
            self.locations_site = site if self.config.profile(site) else ""

    def fresh_locations(self, site: str):
        """Empty for another site; the same one, loaded again, keeps what is typed."""
        if not self.before_fill:
            if site != self.locations_site:
                self.v["locations"].set("")
            self.locations_site = site
        self.refresh_groups()

    def remember_choices(self):
        """config.locations is what was downloaded last, for `run` without --locations: an empty field keeps it."""
        before = self.config.locations
        super().remember_choices()
        self.config.locations = self.config.locations or before

    def load_profile(self, name: str):
        super().load_profile(name)
        if self.config.profile(name) is not None:
            self.fresh_locations(name)
            self.farm.set(settings.farm_of(name, self.station))
            self.alert_url.set(self.config.alert_urls.get(name, ""))
        self.fill_sites()

    def new_profile(self):
        for var in (self.v["profile"], self.v["url"], self.v["username"], self.v["password"], self.farm,
                    self.alert_url):
            var.set("")
        self.v["locations"].set("")
        self.fresh_locations("")
        self.remember.set(False)
        self.fill_sites()
        self.name_entry.focus_set()
        self.site_text.set("填写站点名称、网址和账号后点“保存站点”")

    def save_profile(self, quiet: bool = False) -> bool:
        from tkinter import messagebox

        site = self.v["profile"].get().strip()
        try:
            farm = settings.check_farm_name(self.farm.get()) or site
        except ValueError as error:
            messagebox.showwarning("没有保存", str(error), parent=self.root)
            return False
        if self.alert_url.get().strip():
            self.config.alert_urls[site] = self.alert_url.get().strip()
        else:
            self.config.alert_urls.pop(site, None)
        if not super().save_profile(quiet=True):
            return False
        farms = self.station.setdefault("farms", {})
        if farm == site:
            farms.pop(site, None)
        else:
            farms[site] = farm
        self.save_station()
        if not self.locations_site and not self.before_fill:     # typed before this site was saved: for this one
            self.locations_site = site
        self.fresh_locations(site)
        self.farm.set(farm)
        self.fill_sites()
        self.site_text.set("" if quiet else f"✓ 已保存站点“{site}”")
        if self.alerts.profile.get().strip() == site:
            self.alerts.url.set(self.config.alert_urls.get(site, ""))
        if getattr(self, "monitor", None):
            self.monitor.show_farm()
        return True

    def delete_profile(self):
        site = self.v["profile"].get().strip()
        existed = self.config.profile(site) is not None
        super().delete_profile()
        if self.config.profile(site) is None and site in self.station.get("farms", {}):
            self.station["farms"].pop(site)
            self.save_station()
        self.fill_sites()
        if existed and self.config.profile(site) is None:
            self.close_alert_task(site)

    def close_alert_task(self, site: str):
        """The site is deleted: its 定时删除 could not log in any more, and 系统关注 no longer offers the site."""
        from tkinter import messagebox

        name = alerttasks.PREFIX + site
        if not any(s.get("name") == name for s in self.config.alert_schedules):
            return
        try:
            alerttasks.remove(name)
        except (RuntimeError, OSError) as error:
            messagebox.showwarning("定时删除没有关闭", str(error), parent=self.root)
            return
        self.config.remove_alert_schedule(name)
        self.config.save()
        self.refresh_schedule_count()
        self.alerts.refresh()

    # ------------------------------------------------------------------ download -> monitor
    def checked_job(self, need_dates: bool = True):
        if not self.v["locations"].get().strip():
            raise ValueError("请先选测定站：点一下分组按钮，或填测定站编号。")
        site, before = self.v["profile"].get().strip(), self.config.active_profile
        self.config.active_profile = site       # its groups count, also when its name was typed just now
        try:
            job, total = super().checked_job(need_dates)
        finally:
            self.config.active_profile = before
        if not site:
            raise ValueError("请先选择站点，或在“设置”页签新建：数据按站点所属的场存放。")
        job.download_path = self.site_folder(site)
        if not self.before_fill:
            self.locations_site = site      # used for it, also when its name was typed just now
        return job, total

    downloading_site = ""
    downloading_last = "9999"       # the last day of the download

    def start(self):
        self.downloading_last = self.v["date_end"].get().strip()
        self.downloading_site = self.v["profile"].get().strip()
        super().start()

    def worker(self, job):
        """The download, after the list of what it will download is shown in the table."""
        try:
            todo, _, _ = plan_download(Path(job.download_path).expanduser(), parse_locations(job.locations, job.groups),
                                       date_range(job.date_start, job.date_end), job.again, job.catch_up)
        except (ValueError, OSError):   # the download itself says what is wrong
            todo = []
        self.messages.put(("plan", todo))
        self.messages.listen()
        try:
            record = self.record(job)
            super().worker(job)
            lines = self.messages.lines("log")
            if record:
                record.end(lines, stopped=self.stop_event.is_set())
            runlog.keep_log(f"窗口下载：站点“{self.downloading_site}”", lines)
        finally:
            self.messages.release()

    @runlog.quiet
    def record(self, job):
        site = self.downloading_site
        return runlog.Download("手动", "", settings.farm_of(site, self.station),
                               {site: (job.download_path, parse_locations(job.locations, job.groups))},
                               date_range(job.date_start, job.date_end))

    # ------------------------------------------------------------------ 补下选中的
    def fill(self, missing: list[tuple[str, str, str]], spans: dict | None = None):
        """Download these (site, station, day) one site after the other; what is complete is skipped.
        spans: {(site, station): its test days}: stations with others are downloaded apart, because
        a download has the same days for all its stations."""
        jobs: dict[tuple, tuple[set, set]] = {}
        for site, station, day in missing:
            stations, days = jobs.setdefault((site, (spans or {}).get((site, station))), (set(), set()))
            stations.add(station)
            days.add(day)
        self.fill_came, self.fill_failed = False, 0
        self.before_fill = [self.v[n].get() for n in ("profile", "locations", "date_start", "date_end")]
        self.again_before, self.locations_before = self.again.get(), self.config.locations
        self.again.set(False)
        self.fill_jobs = [(site, sorted(stations), min(days), max(days)) for (site, _), (stations, days) in jobs.items()]
        self.next_fill()

    def next_fill(self) -> bool:
        """Start the next site of 补下选中的. False when there is none, or it cannot start."""
        if not self.fill_jobs:
            return False
        site, stations, first, last = self.fill_jobs.pop(0)
        self.tabs.select(DOWNLOAD)
        self.load_profile(site)
        for name, value in (("locations", " ".join(stations)), ("date_start", first), ("date_end", last)):
            self.v[name].set(value)
        self.start()
        if str(self.start_button.cget("state")) != "disabled":    # no password, for example: start() said so
            self.end_fill()
            return False
        return True

    def end_fill(self):
        """The site, stations and dates that were typed before 补下选中的."""
        self.fill_jobs = []
        if self.before_fill:
            (site, *rest), self.before_fill = self.before_fill, None
            self.again.set(self.again_before)
            self.load_profile(site)
            for name, value in zip(("locations", "date_start", "date_end"), rest):
                self.v[name].set(value)
            self.config.locations = self.locations_before
            self.save_choices()         # start() saved the site and the stations of 补下

    before_fill: list | None = None
    locations_before = ""
    again_before = False
    fill_came, fill_failed = False, 0       # whether there is data to monitor; the files that did not come

    def filled(self, title: str, body: str):
        """One download of 补下 is done: count what came, for after_fill()."""
        found = re.match(r"有数据 (\d+) 个，无数据 (\d+) 个，失败 (\d+) 个", body)
        if title == "下载未完成":               # it could not log in, or the site broke off
            came = sum(state in ("ok", "empty") for state in self.table.state.values())
            self.fill_came = self.fill_came or came > 0
            self.fill_failed += max(1, len(self.table.state) - came)
        elif found:
            ok, empty, failed = map(int, found.groups())
            self.fill_came = self.fill_came or ok + empty > 0
            self.fill_failed += failed
        else:                                   # all were complete already
            self.fill_came = True

    def after_fill(self, site: str, stopped: bool):
        """补下 is over. With 全场下载完自动监控 the farm is monitored once, with the data that are
        there: it does not wait for today's downloads of the other sites, as after_download() does."""
        if self.monitor.farm.get() == self.site_farm(site) and not self.monitor.busy:
            self.monitor.show_farm(self.site_farm(site))
        if not self.auto_monitor.get():
            return
        if stopped:
            self.append("补下已停止，没有自动监控。可以接着补下，或在“数据监控”页签点“运行监控”。")
        elif not self.fill_came:
            self.append("没有补到新的数据，没有自动监控。")
        else:
            if self.fill_failed:
                self.append(f"还有 {self.fill_failed} 个文件没补到，先用已有的数据监控。补到后会再监控一次。")
            if self.monitor.busy:
                self.append("数据监控页签正在运行，等它完成后再监控一次。")
                self.monitor.monitor_next = site
            else:
                self.start_monitor(site)

    def append(self, text: str):
        super().append(text)
        self.log_bar.newest()
        self.table.line(text)
        self.show_now()

    def show_now(self):
        """The percentage and the station that is being downloaded, next to the progress bar."""
        done, total = float(self.progress.cget("value")), float(self.progress.cget("maximum"))
        self.now_text.set("　".join(filter(None, (f"{done / total:.0%}" if self.total else "", self.table.now_text()))))

    def follow_task(self, name: str, log: Path, on_done=None, timeout_s: int = 90):
        def done():
            self.table.finish()
            self.show_now()
            self.stats.refresh()
            if on_done:
                on_done()

        self.tabs.select(DOWNLOAD)
        self.table.start([], (self.config.schedule(name) or {}).get("profile", ""))
        super().follow_task(name, log, done, timeout_s)

    def open_window_log(self, name: str, missing: str):
        from tkinter import messagebox

        from tidypptsdd.cli import log_path

        path = log_path(name)
        if path.exists():
            sdd_gui.open_path(path)
        else:
            messagebox.showinfo("没有日志", missing, parent=self.root)

    def start_monitor(self, site: str):
        farm = self.site_farm(site)
        self.append(f"→ 接着运行数据监控：场“{farm}”（结果见“数据监控”页签）…")
        self.tabs.select(MONITOR)
        self.monitor.show_farm(farm)
        self.monitor.started_by_download = True
        self.monitor.v_end.set("")      # up to the last day that was downloaded
        self.monitor.run()

    def after_download(self, site: str) -> list[str] | None:
        """A download in the window is done. With 全场下载完自动监控 the farm is monitored
        once all its sites are downloaded today. Returns what the farm still waits for,
        [] when the monitor started, None when there is no monitor this time."""
        if settings.covers_yesterday(self.downloading_last):
            settings.mark_downloaded(site)
        self.got.add(site)
        farm = self.site_farm(site)
        if self.monitor.farm.get() == farm and not self.monitor.busy:
            self.monitor.show_farm(farm)
        if not self.auto_monitor.get():
            return None
        waiting = settings.still_waiting(farm, self.profile_names(), self.config.schedules, self.station, got=self.got)
        if waiting:
            self.append(settings.waiting_text(farm, waiting))
            return None
        for text in settings.given_up_lines(farm, self.config, self.station):
            self.append(text)
        if self.monitor.exporting:
            self.append("正在导出合并数据，导出完再运行数据监控。")
            self.monitor.monitor_next = site
            return None
        if self.monitor.busy:
            self.append("数据监控正在运行，这次下载完不再另外监控。")
            return None
        self.start_monitor(site)
        return []

    def pump(self):
        from tkinter import messagebox

        while True:
            try:
                kind, payload = self.messages.get_nowait()
            except queue.Empty:
                break
            if kind == "log":
                self.append(payload)
            elif kind == "plan":
                self.table.start(payload, self.downloading_site)
            elif kind == "done":
                self.table.finish()
                self.show_now()
                self.start_button.configure(state="normal")
                self.stop_button.configure(state="disabled")
                title, body, ok = payload
                downloaded = title != "下载未完成" and not self.stop_event.is_set()
                self.stats.refresh()
                filling = self.before_fill is not None
                if filling:
                    self.filled(title, body)
                if self.fill_jobs and not self.stop_event.is_set():
                    if downloaded:
                        self.got.add(self.downloading_site)
                        if settings.covers_yesterday(self.downloading_last):
                            settings.mark_downloaded(self.downloading_site)
                    if self.next_fill():
                        continue
                self.end_fill()
                if ok:      # no box to click away: the table and this line say it
                    stopped = self.stop_event.is_set()
                    self.set_status(f"{'已停止' if stopped else '✓ 下载完成'}：{body.partition('。')[0]}")
                if filling:
                    if downloaded:
                        self.got.add(self.downloading_site)
                        if settings.covers_yesterday(self.downloading_last):
                            settings.mark_downloaded(self.downloading_site)
                    self.after_fill(self.downloading_site, self.stop_event.is_set())
                elif downloaded:
                    self.after_download(self.downloading_site)
                if not ok:
                    messagebox.showwarning(title, body, parent=self.root)
        self.root.after(150, self.pump)


class GroupDialog(sdd_gui.GroupDialog):
    """管理分组 with 归属站点: two sites can each have a group of the same name. A group is
    (site, name) here, with "" for 所有站点."""

    ALL = "所有站点"

    def __init__(self, app: StationApp):
        self.owner = app.tk.StringVar(app.root, self.ALL)
        self.keys: list[tuple[str, str]] = []
        super().__init__(app)
        self.listbox.configure(width=22)
        right = self.spec.master
        for widget in right.grid_slaves():
            if int(widget.grid_info()["row"]) >= 2:
                widget.grid_configure(columnspan=2)
        app.ttk.Label(right, text="归属站点").grid(row=0, column=1, sticky="w", padx=(12, 0))
        app.ttk.Combobox(right, textvariable=self.owner, values=[self.ALL, *app.profile_names()], state="readonly",
                         width=14).grid(row=1, column=1, sticky="ew", padx=(12, 0), pady=(4, 10))
        self.owner.trace_add("write", lambda *_: self.preview())
        if self.keys:
            self.select(next((key for key in self.keys if key[0] == app.v["profile"].get().strip()), self.keys[0]))
        else:
            self.new()

    def site(self) -> str:
        return "" if self.owner.get() == self.ALL else self.owner.get()

    def found(self) -> dict[tuple[str, str], str]:
        """Every group, the sites in their order and 所有站点 last."""
        shared, owned = groups.split(self.config, self.app.station)
        order = [*self.app.profile_names(), ""]
        return {(site, name): spec for site in order
                for name, spec in sorted(({**owned, "": shared}).get(site, {}).items(), key=lambda g: g[0].casefold())}

    def reload(self):
        self.keys = list(self.found())
        self.listbox.delete(0, "end")
        for site, name in self.keys:
            self.listbox.insert("end", f"{site or self.ALL} · {name}")

    def select(self, key):
        if key in self.keys:        # tidypptsdd's window selects by the name alone while it opens: not here
            self.listbox.selection_clear(0, "end")
            self.listbox.selection_set(self.keys.index(key))
            self.listbox.see(self.keys.index(key))
            self.show(key)

    def on_select(self, _event=None):
        if chosen := self.listbox.curselection():
            self.show(self.keys[chosen[0]])

    def show(self, key: tuple[str, str]):
        self.editing = key
        self.name.set(key[1])
        self.spec.delete("1.0", "end")
        self.spec.insert("1.0", self.found().get(key, ""))
        self.owner.set(key[0] or self.ALL)

    def new(self):
        super().new()
        site = self.app.v["profile"].get().strip()
        self.owner.set(site if site in self.app.profile_names() else self.ALL)

    def sites(self, site: str) -> list[str]:
        """Where a group of this site is used."""
        return [site] if site else self.app.profile_names()

    def preview(self):
        text = self.spec.get("1.0", "end").strip()
        try:
            self.summary.set(station_summary(groups.stations(text, self.sites(self.site()), self.config, self.app.station))
                             if text else "例如：101,102,103 210-205")
        except ValueError as error:
            self.summary.set(f"⚠ {error}")

    def put(self, found: dict[tuple[str, str], str], check: tuple[str, str] | None = None) -> bool:
        """Save these groups. ValueError when the one to check cannot be read; False when the
        person would rather keep them, because daily tasks could not run any more."""
        from tkinter import messagebox

        config, station = self.config, self.app.station
        before = config.groups, station.get("site_groups"), station.get("group_sites")
        broken = groups.unreadable(config, station)
        kept = {site: x for site, x in groups.split(config, station)[1].items() if site not in self.app.profile_names()}

        def back():
            config.groups, station["site_groups"], station["group_sites"] = before

        config.groups = {name: spec for (site, name), spec in found.items() if not site}
        station["site_groups"] = kept
        for (site, name), spec in found.items():
            if site:
                kept.setdefault(site, {})[name] = spec
        station["group_sites"] = {}
        try:
            if check:
                groups.stations(check[1], self.sites(check[0]), config, station)
            if more := sorted(groups.unreadable(config, station) - broken):
                if not messagebox.askyesno("定时任务会受影响", f"这样改以后，定时任务“{'、'.join(more)}”里写的分组就找不到了，"
                                           "到点会下载失败，要在“所有定时任务”里重新填。\n\n仍然要改吗？", parent=self.win):
                    back()
                    return False
            settings.save(station)      # first: a group that moves to a site is never in neither file
            if settings.load()["site_groups"] != station["site_groups"]:
                raise OSError("station.json 写不进去，分组没有保存。")
            config.save()
        except (ValueError, OSError):
            back()
            settings.save(station)
            raise
        self.reload()
        self.app.refresh_groups()
        return True

    def save(self):
        from tkinter import messagebox

        from tidypptsdd.config import check_group_name

        found = self.found()
        try:
            key = self.site(), check_group_name(self.name.get())
            if self.editing:
                found.pop(self.editing, None)
            if any(site == key[0] and name.casefold() == key[1].casefold() for site, name in found):
                raise ValueError(f"“{key[0] or self.ALL}”已经有分组“{key[1]}”。要改它，请在左边选中后修改。")
            found[key] = self.spec.get("1.0", "end").strip()
            if self.put(found, key):
                self.select(key)
        except (ValueError, OSError) as error:
            messagebox.showwarning("没有保存", str(error), parent=self.win)

    def delete(self):
        from tkinter import messagebox

        if not self.editing:
            return
        site, name = self.editing
        if not messagebox.askyesno("删除分组", f"删除“{site or self.ALL}”的分组“{name}”？", parent=self.win):
            return
        found = self.found()
        found.pop(self.editing, None)
        try:
            if self.put(found):
                self.new()
        except OSError as error:
            messagebox.showwarning("没有删除", str(error), parent=self.win)


class AddSchedule:
    """添加定时: name and time of a daily task, for this site or for every site of its farm."""

    def __init__(self, app: StationApp):
        ttk, v = app.ttk, app.v
        self.app = app
        self.window = win = app.tk.Toplevel(app.root)
        win.title("添加每天定时下载")
        win.transient(app.root)
        win.resizable(False, False)
        body = ttk.Frame(win, padding=16)
        body.pack(fill="both", expand=True)
        body.columnconfigure(1, weight=1)
        ttk.Label(body, text="每天到点下载昨天的数据（Windows 计划任务），关闭程序后照常运行。", style="Muted.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
        scope = ttk.Frame(body)
        ttk.Radiobutton(scope, value="site", variable=app.schedule_scope, textvariable=app.scope_site).pack(anchor="w")
        ttk.Radiobutton(scope, value="farm", variable=app.schedule_scope, textvariable=app.scope_farm).pack(anchor="w")
        for row, (label, widget, sticky) in enumerate((
                ("范围", scope, "w"), ("测定站", ttk.Label(body, textvariable=v["locations"], wraplength=460), "w"),
                ("名称", ttk.Entry(body, textvariable=v["schedule_name"], width=24), "w"),
                ("时间", ttk.Entry(body, textvariable=v["schedule_time"], width=8), "w")), 1):
            ttk.Label(body, text=label).grid(row=row, column=0, sticky="nw", padx=(0, 12), pady=5)
            widget.grid(row=row, column=1, sticky=sticky, pady=5)
        buttons = ttk.Frame(body)
        buttons.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(12, 0))
        ttk.Button(buttons, text="取消", command=win.destroy).pack(side="right")
        self.button = ttk.Button(buttons, style="Accent.TButton", command=self.add,
                                 state="normal" if os.name == "nt" else "disabled")
        self.button.pack(side="right", padx=8)
        self.trace = app.schedule_scope.trace_add("write", lambda *_: self.label())
        self.traces = [(v[name], v[name].trace_add("write", lambda *_: self.rename())) for name in ("profile", "locations")]
        app.scope_name()             # not the name of the task that was added last
        win.bind("<Destroy>", self.closed)
        self.label()

    def label(self):
        """For a farm, its sites and their stations are asked in a second window."""
        self.button.configure(text="下一步…" if self.app.schedule_scope.get() == "farm" else "添加定时")

    def closed(self, event):
        if event.widget is self.window:
            self.app.schedule_scope.trace_remove("write", self.trace)
            for var, trace in self.traces:
                var.trace_remove("write", trace)

    def rename(self):
        """Another site or other stations are chosen behind this window: a name that was not typed follows."""
        if self.app.v["schedule_name"].get().strip() == self.app.default_name:
            self.app.scope_name()

    def add(self):
        before = self.app.config.schedules
        dialog = self.app.make_schedule(self.window)
        if dialog or self.app.config.schedules is not before:   # a new list: the task was added
            self.window.destroy()


class UpdateDialog:
    """检查更新: the newest version on GitHub, and a small update from there or from a file."""

    def __init__(self, app: StationApp):
        tk, ttk = app.tk, app.ttk
        self.app, self.release, self.answers = app, None, queue.Queue()
        self.window = win = tk.Toplevel(app.root)
        win.title("更新程序")
        win.transient(app.root)
        win.resizable(False, False)
        body = ttk.Frame(win, padding=16)
        body.pack(fill="both", expand=True)
        self.text = tk.StringVar()
        ttk.Label(body, textvariable=self.text, wraplength=460, justify="left").pack(anchor="w", fill="x")
        ttk.Label(body, text="更新不会改动站点、密码、定时任务和已下载的数据。", style="Muted.TLabel").pack(
            anchor="w", pady=(8, 12))
        row = ttk.Frame(body)
        row.pack(fill="x")
        self.main = ttk.Button(row, text="更新", style="Accent.TButton", command=self.update, state="disabled")
        self.main.pack(side="left")
        self.file = ttk.Button(row, text="从文件更新…", command=self.from_file)
        self.file.pack(side="left", padx=8)
        ttk.Button(row, text="打开发布页", command=self.open_page).pack(side="left")
        ttk.Button(row, text="关闭", command=win.destroy).pack(side="right", padx=(24, 0))
        self.run("正在检查有没有新版本……", update.latest, self.found)

    def run(self, text: str, work, then) -> None:
        """work() in the background, then `then(result)` here."""
        self.text.set(text)
        self.main.configure(state="disabled")
        self.file.configure(state="disabled")

        def background():
            try:
                self.answers.put((then, work()))
            except update.UpdateError as error:
                self.answers.put((self.failed, error))
            except Exception as error:  # noqa: BLE001
                self.answers.put((self.failed, f"没有更新：{type(error).__name__}: {error}"))

        threading.Thread(target=background, daemon=True).start()
        self.wait()

    def wait(self) -> None:
        if not self.window.winfo_exists():
            return
        try:
            then, result = self.answers.get_nowait()
        except queue.Empty:
            self.window.after(100, self.wait)
            return
        self.file.configure(state="normal")
        then(result)

    def failed(self, error) -> None:
        self.text.set(str(error))

    def found(self, release: update.Release) -> None:
        if not update.is_newer(release):
            self.text.set(f"现在用的 {__version__} 已经是最新版本。")
        elif not release.url:
            self.text.set(f"有新版本 {release.version}（现在是 {__version__}），没有找到小更新包。刚发布的版本请过半小时再试，或从发布页下载完整的程序。")
        else:
            self.release = release
            size = f"需要下载 {release.size / 1e6:.1f} MB" if release.size else "只需下载小更新包"
            self.text.set(f"有新版本 {release.version}（现在是 {__version__}），{size}。")
            self.main.configure(state="normal")

    def update(self) -> None:
        def work():
            with tempfile.TemporaryDirectory() as folder:
                return self.install(update.download(self.release, Path(folder)))

        self.run(f"正在下载并检查 {self.release.version}，大约需要半分钟……", work, self.done)

    def from_file(self) -> None:
        from tkinter import filedialog

        name = filedialog.askopenfilename(parent=self.window, title="选择更新包", filetypes=[("更新包", "*.zip")])
        if name:
            self.run("正在检查更新包，大约需要半分钟……", lambda: self.install(Path(name)), self.done)

    @staticmethod
    def install(package: Path) -> str:
        return update.install(package, update.app_root(), update.runtime())

    def done(self, version: str) -> None:
        self.text.set(f"已更新到 {version}。关闭程序再打开就会使用新版本，定时任务下次运行时自动使用。")

    @staticmethod
    def open_page() -> None:
        import webbrowser

        webbrowser.open(update.RELEASES)


def _schedule_folder(app: StationApp):
    """所有定时任务's 同首页: the folder of the task's site, as the main window would use."""

    def main_folder(dialog) -> str:
        site = dialog.v["profile"].get().strip()
        return app.site_folder(site) if site else app.data_root()

    sdd_gui.ScheduleDialog.main_folder = main_folder


def app_icon(root, size: int):
    """The program's icon in the window, about this large at 100 %."""
    import tkinter as tk

    try:
        icon = tk.PhotoImage(master=root, file=str(Path(__file__).parent / "icon.png"))
    except tk.TclError:
        return None
    wanted = scale.px(size)
    # the nearest of zoom / subsample, which Tk can do itself
    up, down = min(((u, d) for u in range(1, 5) for d in range(1, 33)),
                   key=lambda f: (abs(icon.width() * f[0] / f[1] - wanted), f[0]))
    return icon.zoom(up).subsample(down) if up > 1 else icon.subsample(down)


def set_icon(root) -> bool:
    """The program's icon for this window and every dialog. In the package, not in the exe,
    so that a small update brings it too."""
    import tkinter as tk

    folder = Path(__file__).parent
    try:
        if root.tk.call("tk", "windowingsystem") == "win32":
            root.iconbitmap(default=str(folder / "icon.ico"))  # Windows picks the size it needs
        else:
            root.iconphoto(True, tk.PhotoImage(master=root, file=str(folder / "icon.png")))
    except tk.TclError:  # the program works without its icon
        return False
    return True


def place_window(root, saved: dict) -> None:
    """As large and where it was last time; in the middle of nowhere (a screen that is gone) it is not."""
    height = min(760, int(root.winfo_screenheight() / scale.S) - 90)        # above the taskbar of a small screen
    try:
        width, height = max(960, int(saved["size"][0])), max(640, int(saved["size"][1]))
        x, y = (int(n) for n in saved["at"])
    except (KeyError, TypeError, ValueError, IndexError):
        root.geometry(f"1080x{height}")
        return
    root.geometry(f"{width}x{height}" + (f"+{x}+{y}" if on_a_screen(root, x + scale.px(60), y + scale.px(10)) else ""))
    if saved.get("zoomed") and os.name == "nt":
        root.state("zoomed")


def make_room(root) -> None:
    """After a zoom: at least the width in which every page shows all, if the screen has it."""
    wide, tall = root.winfo_width(), root.winfo_height()
    wanted = min(scale.px(1080), root.winfo_screenwidth() - 16)
    if root.state() != "normal" or wide >= wanted or not on_a_screen(root, root.winfo_x() + 60, root.winfo_y() + 10):
        return
    left = root.winfo_x()
    if left < root.winfo_screenwidth():     # not on a second screen
        left = max(0, min(left, root.winfo_screenwidth() - wanted - 16))
    root.geometry(f"{round(wanted / scale.S)}x{round(tall / scale.S)}+{left}+{root.winfo_y()}")


def on_a_screen(root, x: int, y: int) -> bool:
    if os.name != "nt":
        return 0 <= x < root.winfo_screenwidth() and 0 <= y < root.winfo_screenheight()
    import ctypes
    from ctypes import wintypes

    find = ctypes.windll.user32.MonitorFromPoint
    find.argtypes, find.restype = (wintypes.POINT, wintypes.DWORD), ctypes.c_void_p
    return bool(find(wintypes.POINT(x, y), 0))


def close_window(root, station: dict) -> None:
    """Remember the size (at 100 %) and the place."""
    try:
        zoomed = root.state() == "zoomed"
        window = dict(station.get("window") or {}, zoomed=zoomed)
        if not zoomed and root.state() == "normal":
            window.update(size=[round(root.winfo_width() / scale.S), round(root.winfo_height() / scale.S)],
                          at=[root.winfo_x(), root.winfo_y()])
        station["window"] = window
        settings.save(station)
    finally:
        root.destroy()


def run_gui(autoclose_ms: int | None = None, on_ready=None, hidden: bool = False) -> None:
    """Open the window. autoclose_ms closes it again (self-test of the exe); hidden: never shown."""
    import tkinter as tk

    settings.use_own_folder()
    scale.aware()
    root = tk.Tk()
    scale.install(root, settings.load()["zoom"])
    if hidden:
        root.withdraw()
    root.title(f"tidyppt-station {__version__} - {TITLE}")
    set_icon(root)
    look = settings.load()["look"]
    theme.use(look if look in theme.LOOKS else theme.system_look())
    StationApp.base_font, StationApp.mono_font = theme.apply(root)
    root.bind("<Map>", lambda e: theme.title_bar(root) if e.widget is root else None)
    root.minsize(960, 640)
    place_window(root, settings.load()["window"])
    app = StationApp(root, Config.load())
    root.protocol("WM_DELETE_WINDOW", lambda: close_window(root, app.station))
    _schedule_folder(app)
    root.after(200, later.load_quietly)     # the window is drawn by then
    if on_ready:
        on_ready(app)
    if autoclose_ms:
        root.after(autoclose_ms, root.destroy)
    root.mainloop()


def main() -> None:
    from tidypptsdd._tkcheck import setup_tcl_tk

    setup_tcl_tk()
    settings.use_own_folder()
    if single.may_open():
        run_gui()
