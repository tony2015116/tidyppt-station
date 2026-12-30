"""The window on a screen that Windows shows at 125 %, 150 % or more.

A program that does not say it knows about this is drawn small and then enlarged by Windows,
which blurs the text. aware() says so; then Tk makes the fonts larger by itself, but not the
distances in pixels. install() enlarges these, here and in the windows of tidypptsdd and
tidypptsdm, which are written for 100 %.

The rule: a number is a distance at 100 % and is enlarged; a string ("240") is what it says.
At 100 % nothing is changed.

On top of that comes the zoom that is chosen in the window (－ 100% ＋): S is both together.
zoom() changes it while the window is open; at 100 % it costs nothing when the program starts.
"""

from __future__ import annotations

import re
import sys

S = 1.0         # 1.5 on a screen at 150 %, or with a zoom of 150 %
ZOOMS = (0.8, 0.9, 1.0, 1.1, 1.25, 1.5, 1.75, 2.0)
ZOOM = 1.0      # what is chosen in the window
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


def measure(root, chosen: float = 1.0) -> float:
    """How large this window shows things: the size of the screen, times what is chosen."""
    global S, ZOOM
    ZOOM = chosen if chosen in ZOOMS else 1.0
    now = float(root.tk.call("tk", "scaling"))
    if not hasattr(root, "own_scaling"):
        root.own_scaling = now
    size = root.own_scaling / (96 / 72)
    S = round((1.0 if size < 1.06 else min(4.0, size)) * ZOOM, 2)
    if abs(now - root.own_scaling * ZOOM) > 0.001:
        root.tk.call("tk", "scaling", root.own_scaling * ZOOM)      # the fonts
    return S


def px(value):
    """A distance at 100 % in pixels of this screen. A hairline stays one pixel up to 200 %."""
    if isinstance(value, (tuple, list)):
        return tuple(px(v) for v in value)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return value
    return _px_at(value, S)


def _px_at(value, size: float) -> int:
    return int(value * max(1, size)) if -1 <= value <= 1 else round(value * size)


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


def install(root, chosen: float = 1.0) -> None:
    """Enlarge the distances that are given to Tk from now on. Call it before anything is drawn."""
    if measure(root, chosen) != 1 and not _installed:
        _wrap()


def _wrap() -> None:
    global _installed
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


# ---------------------------------------------------------------- the zoom, while the window is open

def zoom(root, chosen: float) -> None:
    """Another zoom for the windows that are open: the distances that their widgets were given.
    The styles, fonts and pictures are for theme.apply()."""
    before = S
    measure(root, chosen)
    if not _installed:
        _wrap()
    if S != before:
        _refit(root, before)


def _design(shown: float, size: float):
    """The distance at 100 % that is shown so in this size."""
    guess = round(shown / size)
    return next((d for d in (guess, guess - 1, guess + 1) if _px_at(d, size) == shown), shown / size)


def _refit(widget, before: float) -> None:
    import tkinter as tk

    call, path, split = widget.tk.call, str(widget), widget.tk.splitlist
    known = widget.__dict__.setdefault("_at_100", {})      # each distance at 100 %, so that nothing drifts

    def again(key, value):
        """This distance (or several, as in a padding) in the size in use now; None: as it is."""
        value = tuple(str(v) for v in (split(value) if isinstance(value, (str, tuple)) else (value,)))
        if not value:
            return None
        design, shown = known.get(key, (None, None))
        if shown != value:              # given since the last zoom, in the size of then
            try:
                design = tuple(_design(float(v), before) for v in value)
            except ValueError:          # "2c"
                return None
        now = tuple(px(v) for v in design)
        known[key] = design, tuple(str(v) for v in now)
        return now if known[key][1] != value else None

    try:
        how = widget.winfo_manager()
        if how in ("pack", "grid"):
            info = split(call(how, "info", path))
            for name, value in zip(info[::2], info[1::2]):
                if str(name)[1:] in DISTANCES and (new := again((how, str(name)), value)):
                    call(how, "configure", path, name, new)
        kind = widget.winfo_class()
        for way, count in zip(("columnconfigure", "rowconfigure"), split(call("grid", "size", path))):
            for i in range(int(count)):
                for name in ("-minsize", "-pad"):
                    if new := again((way, i, name), call("grid", way, path, i, name)):
                        call("grid", way, path, i, name, new[0])
        names = DISTANCES | ({"width", "height"} if kind in BOXES or kind == "Canvas" else set())
        for option in split(call(path, "configure")):
            option = split(option)
            if len(option) == 5 and str(option[0])[1:] in names and (new := again(str(option[0]), option[4])):
                call(path, "configure", option[0], new)
        if kind == "Treeview":
            for column in ("#0", *split(call(path, "cget", "-columns"))):
                for name in ("-minwidth", "-width"):
                    if new := again((str(column), name), call(path, "column", column, name)):
                        call(path, "column", column, name, new[0])
    except tk.TclError:         # the widget is being closed
        return
    for child in list(widget.children.values()):
        _refit(child, before)
