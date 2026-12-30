"""监控结果 on the 数据监控 tab: the numbers and alerts of the last monitor of a farm.

Every monitor, in the window or by a task, leaves them in 监控结果\\<场>.json beside the
settings, so that the tab also shows what the last scheduled run found."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from . import runlog, settings, theme

COLUMNS = (("级别", 64), ("新/持续", 84), ("测定站", 70), ("猪", 100), ("情况", 110), ("说明", 520))
LEVELS = {"严重": "bad", "警告": "warn", "待确认": "wait"}      # tags, and the order of the rows
CARDS = (("bad", "严重", "bad"), ("warn", "警告", "warn"), ("wait", "待确认", "muted"), ("stations", "测定站", "text"),
         ("pigs", "当天来吃过料的猪", "text"), ("feed", "头均采食", "text"))


def file(farm: str) -> Path:
    safe = "".join("_" if c in '\\/:*?"<>|' else c for c in farm)
    return settings.folder() / settings.RESULTS / f"{safe}.json"


def of_run(result: dict) -> dict:
    """What the tab shows of run_zh's result."""
    from tidypptsdm._watch import alerts_table

    monitor, table = result["monitor"], alerts_table(result["watch"])
    rows = [["" if value is None or value != value else str(value) for value in row]
            for row in table[[c for c, _ in COLUMNS]].itertuples(index=False)]
    end = monitor.settings["end_date"]
    last = monitor.stations[monitor.stations["date"] == end]
    pigs = float(last["n_pigs"].sum())
    feed = float((last["feed_per_pig_kg"].fillna(0) * last["n_pigs"]).sum()) / pigs if pigs else None
    return {"at": dt.datetime.now().isoformat(timespec="seconds"), "day": str(end)[:10], "rows": rows,
            "stations": int(monitor.stations["location"].nunique()), "pigs": int(pigs), "feed": feed,
            "report": str(result["report"]), "folder": str(result["folder"])}


def save(farm: str, result: dict) -> dict | None:
    """Keep what a monitor found. None when that failed; the monitor is not disturbed."""
    summary = runlog.quiet(of_run)(result)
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
    """Six numbers in a row, and the alerts under them, the severe ones first."""

    def __init__(self, app, parent, on_open):
        tk, ttk = app.tk, app.ttk
        self.summary: dict | None = None
        self.shown = False
        self.cards = ttk.Frame(parent)
        self.cards.pack(fill="x", pady=(0, 8))
        self.numbers = {}
        for i, (key, title, color) in enumerate(CARDS):
            outer, inside = theme.boxed(self.cards, padding=(14, 6))
            outer.grid(row=0, column=i, sticky="ew", padx=(8 if i else 0, 0))
            self.cards.columnconfigure(i, weight=1, uniform="card")
            var = tk.StringVar(value="–")
            label = ttk.Label(inside, textvariable=var, style="Number.TLabel", foreground=theme.C["faint"])
            label.pack(anchor="w")
            ttk.Label(inside, text=title, style="Muted.TLabel").pack(anchor="w")
            self.numbers[key] = (var, label, color)
        self.detail = ttk.Label(parent, style="Muted.TLabel", justify="left")      # a long 说明 does not fit in its cell
        self.detail.pack(side="bottom", fill="x", pady=(6, 0))
        self.detail.bind("<Configure>", lambda e: self.detail.configure(wraplength=str(max(100, e.width - 4))))
        self.outer, inside = theme.boxed(parent, padding=0)
        self.outer.pack(fill="both", expand=True)
        self.tree = tree = ttk.Treeview(inside, columns=[c for c, _ in COLUMNS], show="headings", height=3,
                                        selectmode="browse")
        for name, width in COLUMNS:
            tree.heading(name, text=name, anchor="w")
            tree.column(name, width=width, minwidth=40, anchor="w", stretch=name == "说明")
        for tag, ink, ground in (("bad", "bad", "bad_bg"), ("warn", "warn", "warn_bg"), ("wait", "muted", "off_bg")):
            tree.tag_configure(tag, foreground=theme.C[ink], background=theme.C[ground])
        scroll = ttk.Scrollbar(inside, command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        tree.pack(side="left", fill="both", expand=True)
        tree.bind("<Double-1>", lambda e: on_open() if tree.identify_row(e.y) else None)
        tree.bind("<<TreeviewSelect>>", lambda e: self.explain())
        self.sorter = theme.Sorter(tree, {"级别": list(LEVELS)})
        self.hint = ttk.Label(tree, style="Muted.TLabel")

    def explain(self) -> None:
        """The whole text of the row that is chosen."""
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
        self.explain()
        if rows:
            self.hint.place_forget()
        else:
            self.hint.configure(text="没有警报，测定站和猪都正常。" if summary else "运行监控后，这里列出警报，严重的在最前面。")
            self.hint.place(relx=0.5, rely=0.6, anchor="center")
        return True
