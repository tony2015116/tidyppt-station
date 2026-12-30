"""下载进度: one row per station and day, read from the lines of tidypptsdd's download log."""

from __future__ import annotations

import re

from pathlib import Path

from .skins import Tags
from .theme import C, Sorter

LINE = re.compile(r"[✓○✗]?\s*测定站 (.+?)，(\d{4}-\d\d-\d\d)(：有数据 → |：无数据 → | 失败：| 没有下载成功：)(.*)", re.S)
KINDS = {"：有数据 → ": "ok", "：无数据 → ": "empty", " 失败：": "fail", " 没有下载成功：": "retry"}
STATES = {  # text, the colour of its tag
    "wait": ("○ 等待", "Muted"), "now": ("◐ 下载中", "Warn"), "ok": ("✔ 有数据", "Ok"), "empty": ("– 无数据", "Empty"),
    "fail": ("✘ 失败", "Bad"), "retry": ("↻ 稍后重试", "Info"), "none": ("· 没有下载", "Muted"),
}
KIND_OF = dict(STATES.values())
COLUMNS = (("#", 50), ("测定站", 90), ("日期", 110), ("状态", 120), ("保存位置 / 说明", 420))
SITE = re.compile(r"—— 站点 \d+/\d+：(.+?)（")


class ProgressTable:
    def __init__(self, parent, folder_of=lambda site: "", open_file=lambda path: None, head=None):
        """folder_of(site): where its files are, for a double click on a row; head: the row above
        the table, for the numbers of files that are done."""
        from tkinter import ttk

        self.folder_of, self.open_file = folder_of, open_file
        self.site = ""

        self.tree = tree = ttk.Treeview(parent, columns=[c[0] for c in COLUMNS], show="headings", height=4,
                                        selectmode="browse")
        for name, width in COLUMNS:
            tree.heading(name, text=name, anchor="w")
            tree.column(name, width=width, anchor="w", stretch=name == COLUMNS[-1][0])
        for state in ("wait", "none"):
            tree.tag_configure(state, foreground=C["muted"])
        tree.tag_configure("now", background=C["now_bg"])
        scroll = ttk.Scrollbar(parent, command=tree.yview)
        tree.configure(yscrollcommand=Tags(tree, {"状态": KIND_OF.get}).scroll(scroll))
        scroll.pack(side="right", fill="y", padx=(0, 3), pady=2)
        tree.pack(side="left", fill="both", expand=True)
        self.hint = ttk.Label(tree, text="点“开始下载”后，这里每台测定站、每天一行，显示下载结果。", style="Muted.TLabel")
        self.sorter = Sorter(tree)
        self.head, self.numbers, self.shown, self.counting = head, {}, [], False
        for name, kind in (("共", "Muted"), ("完成", "Ok"), ("失败", "Bad")) if head else ():
            self.numbers[name] = ttk.Label(head, style=f"{kind}.Tag.TLabel")
        tree.bind("<Double-1>", self.open_row)
        self.start([])

    def open_row(self, event) -> None:
        file = self.files.get(self.tree.identify_row(event.y))
        if file is not None and file.is_file():
            self.open_file(file)

    def start(self, todo: list[tuple[str, str]], site: str = "") -> None:
        """A new download of these (day, station); [] when they are not known beforehand."""
        self.site, self.files = site, {}
        self.sorter.clear()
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
        self.count()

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
        if not self.counting:       # once for many rows
            self.counting = True
            self.tree.after_idle(self.count)

    def count(self) -> None:
        self.counting = False
        states = list(self.state.values())
        numbers = {"共": len(states), "完成": sum(s in ("ok", "empty") for s in states), "失败": states.count("fail")}
        for name, label in self.numbers.items():
            if str(label.cget("text")) != (text := f"{name} {numbers[name]}"):
                label.configure(text=text)
        shown = [name for name in self.numbers if numbers[name]]
        if shown != self.shown:
            self.shown = shown
            for name, label in self.numbers.items():
                label.pack_forget()
                if name in shown:
                    label.pack(side="left", padx=(8, 0))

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
        elif site := SITE.match(text):   # the next site of a farm may have the same station numbers
            self.site, self.rows = site[1], {}
        elif found := LINE.match(text):
            station, day, kind, note = found.groups()
            self.set(station, day, KINDS[kind], note)
            if KINDS[kind] in ("ok", "empty") and self.folder_of(self.site):
                self.files[self.rows[station, day]] = Path(self.folder_of(self.site)) / note.strip()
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
