"""A field for a day, with a calendar that opens under it."""

from __future__ import annotations

import calendar
import datetime as dt

from . import theme
from .scale import px

WEEK = "一二三四五六日"


def _day(text: str) -> dt.date | None:
    try:
        return dt.date.fromisoformat(text.strip())
    except ValueError:
        return None


def date_field(parent, var, width: int = 12, marks=None, latest=None, empty: str = "", on_pick=None):
    """An entry and the button that opens the calendar, in a frame.

    marks() -> the days ("2026-12-28") to show in red, with the words for the line below;
    latest() -> the last day that makes sense (later ones are pale); empty: the text of the
    button that empties the field, when it may be empty; on_pick: called after a day was chosen."""
    from tkinter import ttk

    frame = ttk.Frame(parent)
    entry = ttk.Entry(frame, textvariable=var, width=width)
    entry.pack(side="left")
    button = ttk.Button(frame, text="▾", style="Drop.TButton", takefocus=False,
                        command=lambda: Calendar(entry, var, marks, latest, empty, on_pick))
    button.pack(side="left", padx=(2, 0))
    entry.bind("<Alt-Down>", lambda e: button.invoke())
    frame.entry, frame.button = entry, button
    return frame


class Calendar:
    """One month. It closes when a day is chosen, on Esc, and on a click beside it."""

    CELL = (32, 26)

    def __init__(self, entry, var, marks=None, latest=None, empty: str = "", on_pick=None):
        import tkinter as tk
        from tkinter import ttk

        self.tk, self.ttk, self.entry, self.var, self.empty, self.on_pick = tk, ttk, entry, var, empty, on_pick
        self.marked, self.words = marks() if marks else (set(), "")
        self.latest = latest() if latest else None
        self.chosen = _day(var.get())
        first = self.chosen or self.latest or dt.date.today()
        self.year, self.month = first.year, first.month
        self.images: dict = {}
        self.win = win = tk.Toplevel(entry)
        win.withdraw()
        win.overrideredirect(True)
        win.transient(entry.winfo_toplevel())
        outer, self.box = theme.boxed(win, border="line", padding=(10, 8))
        outer.pack(fill="both", expand=True)
        for i in range(7):
            self.box.columnconfigure(i, uniform="day")
        head = ttk.Frame(self.box)
        head.grid(row=0, column=0, columnspan=7, sticky="ew", pady=(0, 4))
        self._arrow(head, "‹", -1).pack(side="left")
        self._arrow(head, "›", 1).pack(side="right")
        self.title = ttk.Label(head, style="Section.TLabel", anchor="center")
        self.title.pack(fill="x", expand=True)
        for i, name in enumerate(WEEK):
            ttk.Label(self.box, text=name, style="Muted.TLabel").grid(row=1, column=i)
        self.days: dict[dt.date, object] = {}
        self.draw()
        self.foot()
        self._place()
        win.deiconify()
        win.lift()
        win.bind("<Escape>", lambda e: self.close())
        win.bind("<Button-1>", self._outside)
        win.bind("<MouseWheel>", lambda e: self.turn(-1 if e.delta > 0 else 1))
        win.bind("<Prior>", lambda e: self.turn(-1))
        win.bind("<Next>", lambda e: self.turn(1))
        self.before = win.grab_current()        # a dialog may have the grab
        try:
            win.focus_force()
            win.grab_set()      # a click anywhere in the program comes here
        except tk.TclError:     # not visible yet
            pass
        self.at = self._corner()
        self._watch()

    def _arrow(self, parent, text: str, step: int):
        label = self.ttk.Label(parent, text=text, style="Section.TLabel", cursor="hand2", padding=(8, 0))
        label.bind("<Button-1>", lambda e: self.turn(step))
        return label

    def turn(self, step: int) -> None:
        month = self.year * 12 + self.month - 1 + step
        if 12 * 2000 <= month < 12 * 2100:
            self.year, self.month = month // 12, month % 12 + 1
            self.draw()

    def _image(self, color: str):
        if color not in self.images:
            self.images[color] = theme.rounded(self.win, *px(self.CELL), px(5), theme.C[color], theme.C["page"])
        return self.images[color]

    def draw(self) -> None:
        """Six weeks always, so that the window keeps its size."""
        self.title.configure(text=f"{self.year} 年 {self.month} 月")
        for label in self.days.values():
            label.destroy()
        self.days = {}
        today = dt.date.today()
        first = dt.date(self.year, self.month, 1)
        length = calendar.monthrange(self.year, self.month)[1]
        for i in range(42):
            day = first + dt.timedelta(days=i - first.weekday())
            inside = 0 <= i - first.weekday() < length
            red = inside and day.isoformat() in self.marked
            ground = "fill" if day == self.chosen else "bad_bg" if red else "page"
            ink = "bad" if red else "text" if inside and not (self.latest and day > self.latest) else "faint"
            label = self.tk.Label(self.box, image=self._image(ground), text=str(day.day), compound="center", bd=0,
                                  bg=theme.C["page"], fg="#FFFFFF" if ground == "fill" else theme.C[ink],
                                  font="TkDefaultFont", cursor="hand2")
            if day == today:
                label.configure(font="TkHeadingFont")
            label.grid(row=2 + i // 7, column=i % 7, pady=1)
            label.bind("<Button-1>", lambda e, d=day: self.pick(d.isoformat()))
            self.days[day] = label

    def foot(self) -> None:
        if not (self.marked and self.words) and not self.empty:
            return
        row = self.ttk.Frame(self.box)
        row.grid(row=9, column=0, columnspan=7, sticky="ew", pady=(6, 0))
        if self.marked and self.words:
            self.ttk.Label(row, text=self.words, foreground=theme.C["bad"]).pack(side="left")
        if self.empty:
            link = self.ttk.Label(row, text=self.empty, style="Hint.TLabel", cursor="hand2")
            link.pack(side="right")
            link.bind("<Button-1>", lambda e: self.pick(""))

    def _place(self) -> None:
        """Under the field; above it when there is no room below."""
        self.win.update_idletasks()
        w, h = self.win.winfo_reqwidth(), self.win.winfo_reqheight()
        x, y = self.entry.winfo_rootx(), self.entry.winfo_rooty()
        below = y + self.entry.winfo_height() + 2
        if below + h > self.win.winfo_screenheight() and y - h - 2 >= 0:
            below = y - h - 2
        self.win.geometry(f"+{x}+{below}")

    def _corner(self):
        top = self.entry.winfo_toplevel()
        return top.winfo_rootx(), top.winfo_rooty()

    def _watch(self) -> None:
        """The window under it was moved: it does not hang in the air."""
        if not self.win.winfo_exists():
            return
        if self._corner() != self.at:
            self.close()
        else:
            self.win.after(150, self._watch)

    def _outside(self, event):
        x, y = event.x_root - self.win.winfo_rootx(), event.y_root - self.win.winfo_rooty()
        if not (0 <= x < self.win.winfo_width() and 0 <= y < self.win.winfo_height()):
            self.close()

    def pick(self, text: str) -> str:
        self.close()
        self.var.set(text)
        if self.on_pick:
            self.on_pick()
        return "break"

    def close(self) -> None:
        if not self.win.winfo_exists():
            return
        self.win.grab_release()
        self.win.destroy()
        if self.before is not None and self.before.winfo_exists():
            self.before.grab_set()
        self.entry.focus_set()
