"""The window on a screen that Windows shows at 125 %, 150 % or more.

A program that does not say it knows about this is drawn small and then enlarged by Windows,
which blurs the text. aware() says so; then Tk makes the fonts larger by itself, but not the
distances in pixels. install() enlarges these, here and in the windows of tidypptsdd and
tidypptsdm, which are written for 100 %.

The rule: a number is a distance at 100 % and is enlarged; a string ("240") is what it says.
At 100 % nothing is changed.
"""

from __future__ import annotations

import re
import sys

S = 1.0         # 1.5 on a screen at 150 %
DISTANCES = {"padx", "pady", "ipadx", "ipady", "padding", "wraplength", "minsize", "pad", "rowheight", "thickness",
             "tabmargins", "indicatorsize", "arrowsize", "length", "spacing1", "spacing2", "spacing3"}
BOXES = {"Frame", "TFrame", "Toplevel"}         # width and height are pixels here, elsewhere letters and lines
_installed = False


def aware() -> None:
    """Before the first window: this program draws itself in the size of the screen."""
    if not sys.platform.startswith("win"):
        return
    import ctypes

    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)      # one size for all screens: Tk 8.6 cannot change it later
    except (AttributeError, OSError):
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except (AttributeError, OSError):
            pass


def measure(root) -> float:
    """How large the screen of this window shows things."""
    global S
    size = float(root.tk.call("tk", "scaling")) / (96 / 72)
    S = 1.0 if size < 1.06 else min(4.0, round(size, 2))
    return S


def px(value):
    """A distance at 100 % in pixels of this screen. A hairline stays one pixel up to 200 %."""
    if isinstance(value, (tuple, list)):
        return tuple(px(v) for v in value)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return value
    return int(value * S) if -1 <= value <= 1 else round(value * S)


def _fix(options, box: bool = False):
    if S == 1 or not isinstance(options, dict):
        return options
    return {k: px(v) if k in DISTANCES or (box and k in ("width", "height")) else v for k, v in options.items()}


def _size(window, w: float, h: float) -> tuple[int, int]:
    """Not larger than the screen, less its taskbar and the title bar."""
    return (min(round(w * S), window.winfo_screenwidth()),
            min(round(h * S), window.winfo_screenheight() - round(80 * S)))


def geometry(window, text: str) -> str:
    """'880x600' of 100 % for this screen; a place ('+10+20') is in real pixels."""
    found = re.fullmatch(r"(\d+)x(\d+)(.*)", text)
    return "%dx%d%s" % (*_size(window, int(found[1]), int(found[2])), found[3]) if found and S != 1 else text


def install(root) -> None:
    """Enlarge the distances that are given to Tk from now on. Call it before anything is drawn."""
    global _installed
    if measure(root) == 1 or _installed:
        return
    _installed = True
    import tkinter as tk
    from tkinter import ttk

    def wrap(cls, name, also=()):
        old = getattr(cls, name)

        def new(self, cnf=None, **options):
            return old(self, _fix(cnf or {}), **_fix(options))
        for alias in (name, *also):
            setattr(cls, alias, new)

    wrap(tk.Pack, "pack_configure", ("pack", "configure", "config"))
    wrap(tk.Grid, "grid_configure", ("grid", "configure", "config"))

    def grid_line(name):
        old = getattr(tk.Misc, name)

        def new(self, index, cnf=None, **options):
            return old(self, index, _fix(cnf or {}), **_fix(options))
        return new

    tk.Misc.columnconfigure = tk.Misc.grid_columnconfigure = grid_line("grid_columnconfigure")
    tk.Misc.rowconfigure = tk.Misc.grid_rowconfigure = grid_line("grid_rowconfigure")

    make = tk.BaseWidget.__init__

    def init(self, master, widgetName, cnf=None, kw=None, extra=()):
        box = widgetName.split("::")[-1] in ("frame", "toplevel")
        return make(self, master, widgetName, _fix(cnf or {}, box), _fix(kw or {}, box), extra)

    tk.BaseWidget.__init__ = init
    change = tk.Misc._configure

    def configure(self, cmd, cnf, kw):
        if cmd == "configure" and isinstance(self, tk.Misc):
            box = self.winfo_class() in BOXES if S != 1 else False
            cnf, kw = _fix(cnf, box), _fix(kw, box)
        return change(self, cmd, cnf, kw)

    tk.Misc._configure = configure
    style, style_map = ttk.Style.configure, ttk.Style.map

    def style_configure(self, name, query_opt=None, **options):
        return style(self, name, query_opt, **_fix(options))

    def style_states(self, name, query_opt=None, **options):
        return style_map(self, name, query_opt, **{
            k: [(*v[:-1], px(v[-1])) for v in value] if k in DISTANCES else value for k, value in options.items()})

    ttk.Style.configure, ttk.Style.map = style_configure, style_states
    column = ttk.Treeview.column

    def tree_column(self, name, option=None, **options):
        return column(self, name, option, **{k: px(v) if k in ("width", "minwidth") else v
                                             for k, v in options.items()})

    ttk.Treeview.column = tree_column
    place, smallest = tk.Wm.wm_geometry, tk.Wm.wm_minsize

    def wm_geometry(self, newGeometry=None):    # noqa: N803 - tkinter's name
        return place(self, geometry(self, newGeometry) if newGeometry else newGeometry)

    def wm_minsize(self, width=None, height=None):
        return smallest(self, *(_size(self, width, height) if width and height else (width, height)))

    tk.Wm.wm_geometry = tk.Wm.geometry = wm_geometry
    tk.Wm.wm_minsize = tk.Wm.minsize = wm_minsize
