"""下载进度: one row per station and day, read from the lines of tidypptsdd's download log."""

from __future__ import annotations

import re

from .theme import BAD, C, HEAD, OK, WARN, boxed

LINE = re.compile(r"[✓○✗]?\s*测定站 (.+?)，(\d{4}-\d\d-\d\d)(：有数据 → |：无数据 → | 失败：| 没有下载成功：)(.*)", re.S)
KINDS = {"：有数据 → ": "ok", "：无数据 → ": "empty", " 失败：": "fail", " 没有下载成功：": "retry"}
STATES = {  # text, colour, background
    "wait": ("○  等待", C["muted"], C["page"]), "now": ("◐  下载中", WARN, "#FFF4D6"),
    "ok": ("✔  有数据", OK, "#E8F5EC"), "empty": ("–  无数据", "#7A5D00", "#FBF6E2"),
    "fail": ("✘  失败", BAD, "#FDE8E7"), "retry": ("↻  稍后重试", HEAD, "#E8F2F6"),
    "none": ("·  没有下载", C["muted"], "#F1F2F4"),
}
COLUMNS = (("#", 44, "center"), ("测定站", 90, "center"), ("日期", 110, "center"), ("状态", 110, "center"),
           ("保存位置 / 说明", 420, "w"))


class ProgressTable:
    def __init__(self, parent):
        from tkinter import ttk

        self.outer, inside = boxed(parent, padding=0)
        self.tree = tree = ttk.Treeview(inside, columns=[c[0] for c in COLUMNS], show="headings", height=4,
                                        selectmode="browse")
        for name, width, anchor in COLUMNS:
            tree.heading(name, text=name, anchor=anchor)
            tree.column(name, width=width, anchor=anchor, stretch=name == COLUMNS[-1][0])
        for state, (_, color, background) in STATES.items():
            tree.tag_configure(state, foreground=color, background=background)
        scroll = ttk.Scrollbar(inside, command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        tree.pack(side="left", fill="both", expand=True)
        self.hint = ttk.Label(tree, text="点“开始下载”后，这里每台测定站、每天一行，显示下载结果。", style="Muted.TLabel")
        self.start([])

    def start(self, todo: list[tuple[str, str]]) -> None:
        """A new download of these (day, station); [] when they are not known beforehand."""
        self.tree.delete(*self.tree.get_children())
        self.rows: dict[tuple[str, str], str] = {}
        self.state: dict[str, str] = {}
        self.now: str | None = None
        for day, station in todo:
            self.set(station, day, "wait")
        if todo:
            self.hint.place_forget()
        else:
            self.hint.place(relx=0.5, rely=0.5, anchor="center")

    def set(self, station: str, day: str, state: str, note: str = "") -> None:
        item = self.rows.get((station, day))
        if item is None:
            self.hint.place_forget()
            number = len(self.tree.get_children()) + 1
            item = self.rows[station, day] = self.tree.insert("", "end", values=(number, station, day, "", ""))
        self._state(item, state, note)

    def _state(self, item: str, state: str, note: str) -> None:
        self.state[item] = state
        self.tree.item(item, tags=(state,))
        self.tree.set(item, "状态", STATES[state][0])
        self.tree.set(item, COLUMNS[-1][0], note)

    def _next(self) -> None:
        """The first waiting row is being downloaded now; after the last one, those to try again."""
        self.now = next((i for s in ("wait", "retry") for i, state in self.state.items() if state == s), None)
        if self.now:
            self._state(self.now, "now", "")
            self.tree.see(self.now)

    def line(self, text: str) -> None:
        """A line of the download log."""
        if text.startswith("登录成功"):
            self._next()
        elif text.startswith("—— 站点 "):   # the next site of a farm may have the same station numbers
            self.rows = {}
        elif found := LINE.match(text):
            station, day, kind, note = found.groups()
            self.set(station, day, KINDS[kind], note)
            self.tree.see(self.rows[station, day])
            self._next()

    def finish(self) -> None:
        """The download ended or was stopped: nothing is waiting any more."""
        self.now = None
        for item, state in self.state.items():
            if state in ("wait", "now", "retry"):
                self._state(item, "none", "")

    def now_text(self) -> str:
        if not self.now:
            return ""
        _, station, day, *_ = self.tree.item(self.now, "values")
        return f"正在下载 {station}（{day}）"
