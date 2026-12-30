"""监控结果 on the 数据监控 tab: the numbers and alerts of the last monitor of a farm.

Every monitor, in the window or by a task, leaves them in 监控结果\\<场>.json beside the
settings, so that the tab also shows what the last scheduled run found."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from . import daily, runlog, settings, theme
from .skins import Tags

COLUMNS = (("级别", 64), ("新/持续", 84), ("测定站", 70), ("猪", 100), ("情况", 110), ("说明", 520))
LEVELS = {"严重": "bad", "警告": "warn", "待确认": "wait"}      # and the order of the rows
TAGS = {"严重": "Bad", "警告": "Warn", "待确认": "Muted"}
CARDS = (("bad", "严重", "bad"), ("warn", "警告", "warn"), ("wait", "待确认", "muted"), ("stations", "测定站", "text"),
         ("pigs", "当天来吃过料的猪", "text"), ("feed", "头均采食", "text"))


def file(farm: str) -> Path:
    safe = "".join("_" if c in '\\/:*?"<>|' else c for c in farm)
    return settings.folder() / settings.RESULTS / f"{safe}.json"


def of_run(result: dict, not_downloaded=None) -> dict:
    """What the tab shows of run_zh's result. not_downloaded: as run_zh() got it."""
    from tidypptsdm._watch import alerts_table

    monitor, table = result["monitor"], alerts_table(result["watch"])
    rows = [["" if value is None or value != value else str(value) for value in row]
            for row in table[[c for c, _ in COLUMNS]].itertuples(index=False)]
    end = monitor.settings["end_date"]
    days = daily.numbers(monitor, not_downloaded)
    # the cards and 采食量汇总 show the same numbers: a pig that ate at two stations is one pig
    farm = dict(zip(days["days"], days["farm"])).get(str(end)[:10])
    pigs, feed = (farm[2], farm[4]) if farm else (0, None)
    return {"at": dt.datetime.now().isoformat(timespec="seconds"), "day": str(end)[:10], "rows": rows,
            "stations": int(monitor.stations["location"].nunique()), "pigs": pigs, "feed": feed,
            "report": str(result["report"]), "folder": str(result["folder"]), "daily": days}


def save(farm: str, result: dict, not_downloaded=None) -> dict | None:
    """Keep what a monitor found. None when that failed; the monitor is not disturbed."""
    summary = runlog.quiet(of_run)(result, not_downloaded)
    if summary:
        try:
            file(farm).parent.mkdir(parents=True, exist_ok=True)
            file(farm).write_text(json.dumps(summary, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
    return summary


def load(farm: str) -> dict | None:
    try:
        summary = json.loads(file(farm).read_text(encoding="utf-8"))
        return summary if {"at", "day", "rows", "stations", "pigs", "feed", "report", "folder"} <= set(summary) else None
    except (OSError, ValueError, TypeError):
        return None


class ResultView:
    """Six numbers in a row, and under them the alerts, the severe ones first, or the pigs and the
    feed of each day (daily.py)."""

    def __init__(self, app, parent, card, on_open):
        """parent: where the numbers go; card: the one for the alerts."""
        tk, ttk = app.tk, app.ttk
        self.summary: dict | None = None
        self.shown = False
        self.cards = ttk.Frame(parent, style="Ground.TFrame")
        self.cards.pack(fill="x", pady=(10, 0))
        self.numbers = {}
        for i, (key, title, color) in enumerate(CARDS):
            small = theme.Card(self.cards)
            small.outer.grid(row=0, column=i, sticky="ew", padx=(10 if i else 0, 0))
            inside = small.line(pady=(1, 0), padx=14)
            self.cards.columnconfigure(i, weight=1, uniform="card")
            var = tk.StringVar(value="–")
            label = ttk.Label(inside, textvariable=var, style="Number.TLabel", foreground=theme.C["faint"])
            label.pack(anchor="w")
            ttk.Label(inside, text=title, style="Muted.TLabel").pack(anchor="w")
            self.numbers[key] = (var, label, color)
        self.detail = ttk.Label(card.outer, style="Muted.TLabel", justify="left")      # a long 说明 does not fit in its cell
        self.detail.pack(side="bottom", fill="x", padx=16, pady=(6, 7))
        self.detail.bind("<Configure>", lambda e: self.detail.configure(wraplength=str(max(100, e.width - 4))))
        bar = card.line(pady=(0, 6))
        place = card.wide()
        inside = ttk.Frame(place)
        self.tree = tree = ttk.Treeview(inside, columns=[c for c, _ in COLUMNS], show="headings", height=3,
                                        selectmode="browse")
        for name, width in COLUMNS:
            tree.heading(name, text=name, anchor="w")
            tree.column(name, width=width, minwidth=40, anchor="w", stretch=name == "说明")
        scroll = ttk.Scrollbar(inside, command=tree.yview)
        tree.configure(yscrollcommand=Tags(tree, {"级别": TAGS.get}).scroll(scroll))
        scroll.pack(side="right", fill="y", padx=(0, 3), pady=2)
        tree.pack(side="left", fill="both", expand=True)
        tree.bind("<Double-1>", lambda e: on_open() if tree.identify_row(e.y) else None)
        tree.bind("<<TreeviewSelect>>", lambda e: self.explain())
        self.sorter = theme.Sorter(tree, {"级别": list(LEVELS)})
        self.hint = ttk.Label(tree, style="Muted.TLabel")
        self.days = daily.Days(app, bar, place, inside, self.explain)

    def explain(self) -> None:
        """The whole text of the row that is chosen, or of the cell in 采食头数."""
        if not hasattr(self, "days"):       # the pages are being made
            return
        words = self.days.words()
        if words is not None:
            picked = self.days.page == "采食头数" and self.days.heads.chosen
            self.detail.configure(text=words, foreground=theme.C["text" if picked else "muted"])
            return
        chosen = self.tree.selection()
        if chosen:
            level, since, station, pig, what, why = self.tree.item(chosen[0], "values")
            who = f"测定站 {station}" + (f"，猪 {pig}" if pig else "")
            self.detail.configure(text=f"{who}，{what}：{why}", foreground=theme.C["text"])
        else:
            self.detail.configure(text="点一行看完整说明，双击打开报告，点表头排序。" if self.tree.get_children() else "",
                                  foreground=theme.C["muted"])

    def show(self, summary: dict | None) -> bool:
        """False: this is what is shown already."""
        if summary == self.summary and self.shown:
            return False
        self.shown = True
        self.summary = summary
        rows = summary["rows"] if summary else []
        count = {tag: sum(row[0] == level for row in rows) for level, tag in LEVELS.items()}
        texts = {**{tag: str(n) for tag, n in count.items()}, "stations": f"{summary['stations']} 台",
                 "pigs": f"{summary['pigs']} 头",
                 "feed": "–" if summary["feed"] is None else f"{summary['feed']:.2f} kg"} if summary else {}
        for key, (var, label, color) in self.numbers.items():
            var.set(texts.get(key, "–"))
            label.configure(foreground=theme.C[color if summary and count.get(key, 1) else "faint"])
        self.tree.delete(*self.tree.get_children())
        for row in rows:
            self.tree.insert("", "end", values=row, tags=(LEVELS.get(row[0], ""),))
        self.sorter.again()
        self.days.show(summary)
        self.explain()
        if rows:
            self.hint.place_forget()
        else:
            self.hint.configure(text="没有警报，测定站和猪都正常。" if summary else "运行监控后，这里列出警报，严重的在最前面。")
            self.hint.place(relx=0.5, rely=0.6, anchor="center")
        return True
