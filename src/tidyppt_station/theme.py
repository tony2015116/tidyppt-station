"""The look of the window, light or dark: white rounded cards on a grey ground, green main button,
as in yingzi-downloader. The rounded parts are in skins.py.

ttk's clam theme is used on Windows too: the native theme does not take colours.
"""

from __future__ import annotations

import functools
import re
import sys

from . import scale, skins
from .scale import px

LIGHT = {
    "window": "#F2F4F3", "page": "#FFFFFF", "head": "#FAFBFA", "border": "#E4E7E5", "line": "#D5DAD7",
    "text": "#1F2321", "label": "#5C6561", "muted": "#66706B", "faint": "#A3ABA7",
    "accent": "#2F7038", "accent_hover": "#2C6136", "accent_soft": "#E6F3E9", "accent_soft_hover": "#DAECDE",
    "fill": "#397843", "off_button": "#B5C7B9", "on_off": "#FFFFFF", "chip": "#F1F3F2", "track": "#EDF0EE",
    "page_on": "#FFFFFF", "now_bg": "#FEFAF1", "strip_line": "#C3C9CF",
    "hover": "#F5F7F6", "pressed": "#E7EBE9",
    "select": "#DCEEE1", "disabled": "#F4F6F5", "trough": "#E1E6E3", "grip": "#CDD4D0", "grip_hover": "#B0BAB5",
    "log": "#FAFBFA", "log_time": "#87918C", "warn_bg": "#FCF1D0", "bad_bg": "#F9E9E7", "off_bg": "#F0F2F1",
    "ok_bg": "#EBF5ED", "empty": "#6F6216", "empty_bg": "#F4F2DF", "retry_bg": "#EAF2F5",
    "ok": "#2F7038", "warn": "#875300", "bad": "#A93226", "info": "#33687D",
    "check_off": "#D0D4D8", "check_on_off": "#A9CDB6",
    "day_ok": "#2FA765", "day_late": "#3B78D8", "day_fail": "#D64545", "day_off": "#C3CAD1", "day_none": "#F0F2F4", "day_part": "#EBA937", "day_empty": "#A9DBBD", "day_wait": "#8FB4EE",
}
DARK = {
    "window": "#15181A", "page": "#1E2225", "head": "#23282B", "border": "#30373B", "line": "#454E54",
    "text": "#E6E9EC", "label": "#B4BCC2", "muted": "#9AA4AD", "faint": "#69737C",
    "accent": "#6CCB82", "accent_hover": "#3D8F50", "accent_soft": "#223A2A", "accent_soft_hover": "#294733",
    "fill": "#327A42", "off_button": "#2E3A32", "on_off": "#7C868F", "chip": "#2A3034", "track": "#14181A",
    "page_on": "#2F363B", "now_bg": "#29271F", "strip_line": "#4A5650",
    "hover": "#282E32", "pressed": "#343B40",
    "select": "#274132", "disabled": "#24292C", "trough": "#30363C", "grip": "#48515A", "grip_hover": "#5E6872",
    "log": "#23282B", "log_time": "#7C868F", "warn_bg": "#40351A", "bad_bg": "#432A2A", "off_bg": "#2B3135",
    "ok_bg": "#213A29", "empty": "#D8CB7A", "empty_bg": "#38351F", "retry_bg": "#22353E",
    "ok": "#6CCB82", "warn": "#E5B65C", "bad": "#F28B82", "info": "#7DC3DE",
    "check_off": "#3A4148", "check_on_off": "#3E6650",
    "day_ok": "#3DB270", "day_late": "#5A93E8", "day_fail": "#E0605A", "day_off": "#59636D", "day_none": "#2A3035", "day_part": "#D99A2B", "day_empty": "#2C5E41", "day_wait": "#3F63A0",
}
LOOKS = {"light": LIGHT, "dark": DARK}
C = dict(LIGHT)         # the colours in use; use() changes them in place
LOG_COLORS = {"ok": "ok", "empty": "empty", "fail": "bad", "alert": "warn", "warn": "warn", "bad": "bad",
              "head": "info", "info": "text", "step": "label", "prog": "muted", "time": "log_time"}    # keys of C
CHECKS = {  # checked, fill, border: keys of C
    "off": (False, "page", "faint"), "hover": (False, "page", "ok"), "on": (True, "fill", "fill"),
    "off_disabled": (False, "disabled", "check_off"), "on_disabled": (True, "check_on_off", "check_on_off"),
}
# Colours written in the windows of tidypptsdd and tidypptsdm, and what they are here.
FOREIGN = {"#c42b1c": "bad", "#0f7b0f": "ok", "#8a8a8a": "muted", "#9a6700": "warn", "#1c1c1c": "text",
           "#666666": "muted", "#667085": "muted", "#005fb8": "accent", "#fafafa": "log", "#d9d9d9": "border",
           "#e5e5e5": "border", "#d0d0d0": "line"}
# Several keys can have one colour. A widget with that colour gets the first of these that fits.
FIRST = ("page", "text", "ok", "border", "head", "disabled", "log")


# ---------------------------------------------------------------- light and dark

def system_look() -> str:
    """The look that Windows asks programs to have."""
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            return "light" if winreg.QueryValueEx(key, "AppsUseLightTheme")[0] else "dark"
    except (ImportError, OSError):
        return "light"


def use(look: str) -> None:
    C.update(LOOKS[look])


def is_dark() -> bool:
    return C["page"] == DARK["page"]


def switch(root, look: str) -> None:
    """Change the look of the open windows."""
    use(look)
    apply(root)
    recolor(root)


def _known() -> dict[str, str]:
    """Every colour that a widget may have now -> its key in C."""
    known = dict(FOREIGN)
    for keys in (list(LIGHT), FIRST):
        for palette in LOOKS.values():
            for key in reversed(keys):
                known[palette[key].lower()] = key
    return known


def recolor(widget, known: dict | None = None) -> None:
    """Give a window and all that is in it the colours in use. ttk styles follow by themselves;
    this is for the rest: tk widgets, tags, and labels with a colour of their own."""
    import tkinter as tk

    known = known or _known()

    def now(value):
        key = known.get(str(value).lower())
        return C[key] if key else None

    def change(options, configure):
        new = {name: color for name, value in options if (color := now(value))}
        if new:
            configure(**new)

    kind = widget.winfo_class()
    try:
        if kind in ("Tk", "Toplevel"):
            widget.configure(bg=C["window" if kind == "Tk" else "page"])
            title_bar(widget)
        elif kind in ("Frame", "Canvas", "Text", "Listbox", "TLabel"):
            names = ("foreground",) if kind == "TLabel" else (
                "background", "foreground", "highlightbackground", "highlightcolor", "selectbackground",
                "selectforeground", "insertbackground")
            has = set(widget.keys())
            change([(n, widget.cget(n)) for n in names if n in has], widget.configure)
        if kind in ("Text", "Treeview"):
            tags = widget.tag_names() if kind == "Text" else widget.tk.splitlist(widget.tk.call(widget, "tag", "names"))
            query = widget.tag_cget if kind == "Text" else widget.tag_configure
            for tag in tags:
                change([(n, query(tag, n)) for n in ("foreground", "background")],
                       lambda tag=tag, **new: widget.tag_configure(tag, **new))
        elif kind == "TCombobox" and widget.tk.getboolean(widget.tk.call("winfo", "exists", f"{widget}.popdown")):
            widget.tk.call(f"{widget}.popdown.f.l", "configure", "-background", C["page"], "-foreground", C["text"],
                           "-selectbackground", C["select"], "-selectforeground", C["text"])
    except tk.TclError:     # the widget is being closed
        return
    for child in list(widget.children.values()):    # not winfo_children(): it fails on an opened Combobox
        recolor(child, known)


def title_bar(window) -> None:
    """The title bar of Windows 10 and 11 in the same look."""
    if not sys.platform.startswith("win"):
        return
    import ctypes

    try:
        window.update_idletasks()
        handle = ctypes.c_void_p(ctypes.windll.user32.GetParent(ctypes.c_void_p(window.winfo_id())))
        on = ctypes.c_int(is_dark())
        for attribute in (20, 19):      # 19 before Windows 10 20H1
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(handle, attribute, ctypes.byref(on), 4) == 0:
                break
    except (AttributeError, OSError):
        pass


@functools.lru_cache(maxsize=4096)
def _mix(a: str, b: str, part: float) -> str:
    x, y = ([int(c[i:i + 2], 16) for i in (1, 3, 5)] for c in (a, b))
    return "#%02x%02x%02x" % tuple(round(p + (q - p) * part) for p, q in zip(x, y))


def _distance(x, y, ax, ay, bx, by) -> float:
    """From a point to a line segment."""
    dx, dy = bx - ax, by - ay
    t = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)))
    return ((x - ax - t * dx) ** 2 + (y - ay - t * dy) ** 2) ** 0.5


def draw_check(image, n: int, checked: bool, fill: str, border: str, gap: int) -> None:
    """A rounded n x n check box with smooth edges and a white tick (clam's own shows a cross)."""
    def part(value):
        return max(0.0, min(1.0, value))

    radius, width = max(2.0, n * 0.2), max(1.0, n / 14)
    tick, thick = [(0.24 * n, 0.52 * n), (0.43 * n, 0.70 * n), (0.77 * n, 0.32 * n)], max(1.4, n * 0.13)
    rows = []
    for j in range(n):
        row = []
        for i in range(n):
            x, y = i + 0.5, j + 0.5
            qx, qy = abs(x - n / 2) - (n / 2 - radius), abs(y - n / 2) - (n / 2 - radius)
            out = (max(qx, 0) ** 2 + max(qy, 0) ** 2) ** 0.5 + min(max(qx, qy), 0) - radius
            color = _mix(fill, border, part(out + width + 0.5))
            if checked:
                d = min(_distance(x, y, *tick[0], *tick[1]), _distance(x, y, *tick[1], *tick[2]))
                color = _mix(color, "#FFFFFF", part(thick / 2 + 0.5 - d))
            row.append(_mix(C["page"], color, part(0.5 - out)))
        rows.append("{" + " ".join(row + [C["page"]] * gap) + "}")
    image.configure(width=n + gap, height=n)
    image.put(" ".join(rows), to=(0, 0))


def named_font(root, name: str, family: str, size: int, weight: str = "normal") -> str:
    """A font that Tk knows by its name: a zoom changes it in every widget that has it."""
    from tkinter import font as tkfont

    if not hasattr(root, "own_fonts"):
        root.own_fonts = {}             # kept: Tk forgets a font with its Python object
    font, seen = root.own_fonts.get(name, (None, None))
    if not font:
        font = tkfont.Font(root=root, name=f"Station{name}", family=family, size=size, weight=weight)
    elif seen != scale.S:       # Tk draws every widget again
        font.configure(family=family, size=size, weight=weight)
    root.own_fonts[name] = font, scale.S
    return f"Station{name}"


def zoom(root, chosen: float) -> None:
    """Show the open windows larger or smaller."""
    root.zoomed = True
    scale.zoom(root, chosen)
    apply(root)
    root.update_idletasks()
    _fields_again(root)


def _fields_again(widget) -> None:
    """Tk puts the text of a field in the middle of its old height, until it is configured again."""
    if widget.winfo_class() in ("TEntry", "TCombobox"):
        widget.configure(width=widget.cget("width"))
    for child in list(widget.children.values()):
        _fields_again(child)


def apply(root) -> tuple[str, str]:
    """Fonts, colours and styles for the window and its dialogs; again after use().
    Returns (base font, mono font)."""
    import tkinter as tk
    from tkinter import font as tkfont
    from tkinter import ttk

    families = set(tkfont.families(root))
    default = tkfont.nametofont("TkDefaultFont", root=root).actual()
    names = ("Microsoft YaHei UI",) if sys.platform.startswith("win") else (
        "PingFang SC", "Noto Sans CJK SC", "WenQuanYi Zen Hei")
    ui = next((f for f in names if f in families), default["family"])
    mono = next((f for f in ("Consolas", "Cascadia Mono", "WenQuanYi Zen Hei Mono") if f in families), "TkFixedFont")
    size = 9
    for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont"):
        tkfont.nametofont(name, root=root).configure(family=ui, size=size)
    base, bold, title, small, fixed = (named_font(root, *f) for f in (
        ("Base", ui, size), ("Bold", ui, size, "bold"), ("Title", ui, size + 1, "bold"), ("Small", ui, size - 1),
        ("Mono", mono, size)))
    named_font(root, "Badge", ui, 7, "bold")

    style = ttk.Style(root)
    style.theme_use("clam")
    page, line, text, accent = C["page"], C["line"], C["text"], C["accent"]
    root.configure(bg=C["window"])
    for option, value in (("font", base), ("background", page), ("foreground", text), ("selectBackground", C["select"]), ("selectForeground", text)):
        root.option_add(f"*TCombobox*Listbox.{option}", value)
    for kind, color in (("Toplevel", "page"), ("Text", "page"), ("Listbox", "page"), ("Canvas", "page")):
        root.option_add(f"*{kind}.background", C[color])
        if kind in ("Text", "Listbox"):
            root.option_add(f"*{kind}.foreground", text)
            root.option_add(f"*{kind}.selectBackground", C["select"])
            root.option_add(f"*{kind}.selectForeground", text)
    root.option_add("*Text.insertBackground", text)
    root.bind_class("Toplevel", "<Map>", lambda e: recolor(e.widget))      # the dialogs of tidypptsdd and tidypptsdm
    style.configure(".", font=base, background=page, foreground=text, bordercolor=line, lightcolor=page,
                    darkcolor=page, troughcolor=C["trough"], focuscolor=accent, selectbackground=C["select"],
                    selectforeground=text, fieldbackground=page, insertcolor=text, arrowcolor=C["muted"])
    style.map(".", background=[("disabled", "!disabled", page)])         # clam's own grey of what cannot be used
    height = tkfont.Font(root=root, font=base).metrics("linespace")
    skins.draw_arrow(root, style, C["muted"])
    skins.styles(root, style, C, height)
    style.configure("Ground.TFrame", background=C["window"])

    # buttons: white with a thin border; one green main button on each page
    style.configure("TButton", padding=(12, 5), anchor="center")
    style.map("TButton", foreground=[("disabled", C["faint"])], background=[("disabled", "!disabled", page)])
    for name, padding in (("Accent.TButton", (14, 5)), ("Main.TButton", (22, 7))):
        style.configure(name, foreground="#FFFFFF", font=bold, padding=padding)
        style.map(name, foreground=[("disabled", C["on_off"])])
    style.configure("Small.TButton", padding=(10, 3), width=-4)
    style.configure("SmallOn.TButton", padding=(10, 3), width=-4, foreground=accent, font=bold)
    style.configure("Pick.TButton", padding=(14, 4), width=-4)
    style.configure("PickOn.TButton", padding=(14, 4), width=-4, foreground="#FFFFFF")
    style.configure("Link.TButton", padding=(4, 2), width=-1, foreground=C["muted"])
    style.map("Link.TButton", foreground=[("disabled", C["faint"]), ("active", accent), ("focus", accent)])
    style.configure("Zoom.TButton", padding=(4, 3), width=-2)
    style.configure("Zoom.TLabel", padding=(0, 3))
    style.configure("Stop.TButton", foreground=C["bad"])
    for name in ("", "Main.", "Stop."):         # on the grey ground, between and under the cards
        style.configure(f"Ground.{name}TButton", background=C["window"])

    # check boxes, radio buttons, fields
    n = px(15)
    if not hasattr(root, "check_images"):       # kept: Tk does not, and the style goes on using them
        root.check_images = {key: tk.PhotoImage(master=root) for key in CHECKS}
    for key, (checked, fill, border) in CHECKS.items():
        draw_check(root.check_images[key], n, checked, C[fill], C[border], gap=px(5))
    img = root.check_images
    if "Station.indicator" not in style.element_names():
        style.element_create("Station.indicator", "image", img["off"],
                             ("disabled", "selected", img["on_disabled"]), ("disabled", img["off_disabled"]),
                             ("selected", img["on"]), ("active", img["hover"]), border=0, sticky="")
    style.layout("TCheckbutton", [("Checkbutton.padding", {"sticky": "nswe", "children": [
        ("Station.indicator", {"side": "left", "sticky": ""}),
        ("Checkbutton.focus", {"side": "left", "sticky": "w", "children": [
            ("Checkbutton.label", {"sticky": "nswe"})]})]})])
    style.configure("TCheckbutton", padding=(0, 2, 4, 2))
    style.configure("TRadiobutton", indicatorbackground=page, indicatorforeground=accent, upperbordercolor=C["faint"],
                    lowerbordercolor=C["faint"])
    for name in ("TCheckbutton", "TRadiobutton"):
        style.map(name, background=[("active", page)], foreground=[("disabled", C["faint"])])
    for name in ("TEntry", "TCombobox"):
        style.configure(name, padding=(9, 5) if name == "TEntry" else (9, 5, 0, 5))
        style.map(name, foreground=[("disabled", C["faint"])])
    # Tk selects the text of a list after a choice: grey, as if it could not be used. Where
    # nothing can be typed, the selected text looks like the rest.
    style.map("TCombobox", selectbackground=[("readonly", page)],
              selectforeground=[("readonly", "disabled", C["faint"]), ("readonly", text)])

    if scale.S != 1 or hasattr(root, "zoomed"):      # what clam draws in pixels of its own
        style.configure("TRadiobutton", indicatorsize=10)
    style.configure("Drop.TButton", padding=(5, 5), width=2, foreground=C["muted"])

    # tabs: the pages of the window (Main) and the tables inside 系统关注
    window, border = C["window"], C["border"]
    style.configure("Main.TNotebook", background=window, bordercolor=window, lightcolor=window, darkcolor=window,
                    tabmargins=0, borderwidth=0, padding=0)
    style.layout("Main.TNotebook.Tab", [])      # the pages are chosen in the bar at the top (NavBar)
    style.layout("Main.TNotebook", [("Notebook.client", {"sticky": "nswe"})])
    style.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
    for name, options in (("Nav", dict(background=C["track"], foreground=C["label"])),
                          ("NavOn", dict(background=C["track"], foreground=text, font=bold))):
        style.configure(f"{name}.TLabel", padding=(14, 6), **options)
    style.configure("NavLink.TLabel", foreground=C["muted"], padding=(8, 5))
    style.layout("TNotebook", [("Notebook.client", {"sticky": "nswe"})])
    style.configure("TNotebook", background=page, bordercolor=page, lightcolor=page, darkcolor=page, borderwidth=0,
                    padding=0, tabmargins=(12, 0, 12, 0))
    style.configure("TNotebook.Tab", padding=(14, 6), background=page, foreground=C["label"])
    style.map("TNotebook.Tab", background=[("selected", page)], foreground=[("selected", accent), ("active", text)],
              padding=[("selected", (14, 6))])

    style.configure("TLabelframe", bordercolor=border, relief="solid")
    style.configure("Treeview", rowheight=28, background=page, fieldbackground=page, foreground=text, borderwidth=0)
    for name in ("Cell", "Treeview.Cell"):
        style.configure(name, padding=(10, 0))
    style.map("Treeview", background=[("selected", C["select"])], foreground=[("selected", text)])
    style.configure("Treeview.Heading", background=C["head"], foreground=C["muted"], font=base, padding=(10, 6))
    style.map("Treeview.Heading", foreground=[("active", text)])
    style.configure("Horizontal.TProgressbar", background=C["window"], thickness=8)
    style.configure("TScrollbar", troughcolor=page, bordercolor=page, background=page)

    # labels; Muted, Hint, Section and Alert are also used by the dialogs of tidypptsdd
    for name, options in {
        "Muted": dict(foreground=C["muted"]), "Hint": dict(foreground=accent), "Section": dict(font=title),
        "Strong": dict(foreground=accent, font=bold), "Number": dict(font=named_font(root, "Number", ui, 15, "bold")),
        "Alert": dict(foreground=C["warn"], background=C["warn_bg"], padding=(12, 7)),
        "Strip": {}, "StripMuted": dict(foreground=C["muted"]), "StripOk": dict(foreground=accent),
        "StripLine": dict(foreground=C["strip_line"]), "StripLink": dict(foreground=accent, font=bold),
        "Ground": dict(background=C["window"]), "Ground.Muted": dict(background=C["window"]),
        "AppName": dict(font=named_font(root, "AppName", ui, size + 2, "bold")), "AppLine": dict(foreground=C["muted"], font=small),
        "LogTitle": dict(background=C["log"], font=bold), "LogLink": dict(background=C["log"], foreground=C["muted"]),
        "LogLine": dict(background=C["log"], font=fixed),
    }.items():
        style.configure(f"{name}.TLabel", **options)
    style.configure("Log.TFrame", background=C["log"])
    style.configure("Foot.TButton", background=C["log"])
    style.configure("Foot.TCheckbutton", background=C["log"])
    style.map("Foot.TCheckbutton", background=[("active", C["log"])])
    return base, fixed


# ---------------------------------------------------------------- parts of a page

def align_headings(*trees) -> None:
    """The titles of tidypptsdd's tables above their values, which start at the left."""
    for tree in trees:
        for column in tree["columns"]:
            tree.heading(column, anchor="w")


def boxed(parent, padding=(12, 8)):
    """A square frame with a one-pixel border, for a small window without a title bar.
    Returns (the border, to place; the inside, to fill)."""
    import tkinter as tk
    from tkinter import ttk

    outer = tk.Frame(parent, bg=C["page"], highlightthickness=1, highlightbackground=C["line"])
    inner = ttk.Frame(outer, padding=padding)
    inner.pack(fill="both", expand=True)
    return outer, inner


class Card:
    """A white rounded card on the grey page. Its parts from the top: line(), wide() and foot()."""

    SIDE = 16

    def __init__(self, parent, foot: bool = False):
        """foot: the card ends with a foot() in a slightly darker colour, which must be made first."""
        from tkinter import ttk

        self.ttk = ttk
        self.outer = ttk.Frame(parent, style="Card.TFrame", padding=(0, 6, 0, 0 if foot else 8 + skins.SHADOW))

    def line(self, pady=(6, 6), **options):
        """A row with a margin at both sides."""
        frame = self.ttk.Frame(self.outer)
        frame.pack(**{"fill": "x", "padx": self.SIDE, "pady": pady, **options})
        return frame

    def wide(self, **options):
        """A part from one edge to the other, such as a table."""
        frame = self.ttk.Frame(self.outer)
        frame.pack(**{"fill": "both", "expand": True, "padx": 1, **options})
        return frame

    def foot(self, padding=(16, 8, 16, 9)):
        *sides, below = padding
        frame = self.ttk.Frame(self.outer, style="Foot.TFrame", padding=(*sides, below + skins.SHADOW))
        frame.pack(side="bottom", fill="x")
        inside = self.ttk.Frame(frame, style="Log.TFrame")
        inside.pack(fill="both", expand=True)
        return inside


class Sorter:
    """A click on the title of a column sorts the table by it, a second click the other way round.
    orders: {column: its values in their order}, where that is not the alphabet."""

    NUMBER = re.compile(r"-?\d[\d,]*(\.\d+)?(?=\s*(天|次|台|头|%|kg)?$)")

    def __init__(self, tree, orders: dict | None = None):
        self.tree, self.orders, self.by, self.down = tree, orders or {}, None, False
        for column in tree["columns"]:
            tree.heading(column, command=lambda c=column: self.click(c))

    def click(self, column: str) -> None:
        self.down = column == self.by and not self.down
        self.mark("")
        self.by = column
        self.mark(" ▼" if self.down else " ▲")
        self.again()

    def mark(self, sign: str) -> None:
        if self.by:
            self.tree.heading(self.by, text=self.tree.heading(self.by, "text").rstrip(" ▲▼") + sign)

    def clear(self) -> None:
        """New rows in their own order."""
        self.mark("")
        self.by = None

    def again(self) -> None:
        """Sort by the same column again, after the rows were filled in anew. Empty cells stay at the end."""
        if not self.by:
            return
        cells = [(str(self.tree.set(item, self.by)).strip(), item) for item in self.tree.get_children()]
        filled = [(text, item) for text, item in cells if text]
        filled.sort(key=self.key([text for text, _ in filled]), reverse=self.down)
        for i, (_, item) in enumerate(filled + [cell for cell in cells if not cell[0]]):
            self.tree.move(item, "", i)

    def key(self, texts: list[str]):
        order = self.orders.get(self.by)
        if order:
            return lambda cell: order.index(cell[0]) if cell[0] in order else len(order)
        plain = [text.replace("持续", "").strip() if text != "新" else "1" for text in texts]
        if all(self.NUMBER.match(text) for text in plain):
            numbers = {text: float(self.NUMBER.match(p)[0].replace(",", "")) for text, p in zip(texts, plain)}
            return lambda cell: numbers[cell[0]]
        return lambda cell: cell[0]


class NavBar:
    """The top of the window: the program, the pages of a notebook, and on the right what it is
    doing and some links."""

    def __init__(self, parent, tabs, name: str = "", icon=None):
        import tkinter as tk
        from tkinter import ttk

        self.ttk, self.tabs, self.items = ttk, tabs, []
        self.frame = ttk.Frame(parent)
        tk.Frame(self.frame, bg=C["border"], height=1).pack(side="bottom", fill="x")
        self.row = ttk.Frame(self.frame, padding=(14, 8, 14, 7))
        self.row.pack(fill="x")
        if icon:
            picture = ttk.Label(self.row, image=icon)
            picture.image = icon        # Tk does not keep it
            picture.pack(side="left", padx=(0, 10))
            self.picture = picture
        names = ttk.Frame(self.row)
        names.pack(side="left", padx=(0, 18))
        self.names = names
        self.row.bind("<Configure>", lambda e: self.fit())
        ttk.Label(names, text=name, style="AppName.TLabel").pack(anchor="w")
        self.line = ttk.Label(names, style="AppLine.TLabel")
        self.line.pack(anchor="w")
        track = ttk.Frame(self.row, style="Track.TFrame", padding=4)
        track.pack(side="left")
        self.track = track
        for i, tab in enumerate(tabs.tabs()):
            label = ttk.Label(track, text=tabs.tab(tab, "text"), style="Nav.TLabel", cursor="hand2", anchor="center")
            label.pack(side="left", padx=(2 if i else 0, 0))
            label.bind("<Button-1>", lambda e, i=i: tabs.select(i))
            self.items.append(label)
        self.badges: dict[int, tuple] = {}
        tabs.enable_traversal()     # Ctrl+Tab
        tabs.bind("<<NotebookTabChanged>>", lambda e: self.show(), add="+")

    def fit(self):
        """In a narrow window the name of the program makes room for the rest."""
        rest = sum(w.winfo_reqwidth() + px(10) for w in self.row.pack_slaves() if w is not self.names)
        room = rest + self.names.winfo_reqwidth() + px(28) <= self.row.winfo_width()
        if room and not self.names.winfo_manager():
            self.names.pack(side="left", padx=(0, 18), before=self.track)
        elif not room:
            self.names.pack_forget()

    def show(self):
        current = self.tabs.index("current")
        for i, label in enumerate(self.items):
            label.configure(style="NavOn.TLabel" if i == current else "Nav.TLabel")
        for i, (text, _) in list(self.badges.items()):
            self.badge(i, text)

    def badge(self, i: int, text: str = "") -> None:
        """A red dot with a short text at the upper right of a page's title; "" takes it away."""
        import tkinter as tk

        old = self.badges.pop(i, None)
        if old:
            old[1].destroy()
        if not text:
            return
        label, size = self.items[i], px(15)
        ground = C["page_on" if i == self.tabs.index("current") else "track"]
        image = rounded(self.row, size if len(text) < 2 else px(8 + 6 * len(text)), size, size / 2, C["day_fail"], ground)
        dot = tk.Label(label, image=image, text=text, compound="center", bd=0, padx=0, pady=0, bg=ground,
                       fg="#FFFFFF", font="StationBadge", cursor="hand2")
        dot.image = image       # Tk does not keep it
        dot.place(relx=1.0, x=-px(2), y=px(2), anchor="ne")
        dot.bind("<Button-1>", lambda e: self.tabs.select(i))
        self.badges[i] = (text, dot)

    def link(self, text: str, command, button: bool = False):
        if button:
            made = self.ttk.Button(self.row, text=text, command=command)
            made.pack(side="right", padx=(6, 0))
            return made
        label = self.ttk.Label(self.row, text=text, style="NavLink.TLabel", cursor="hand2")
        label.pack(side="right")
        label.bind("<Button-1>", lambda e: command())
        return label

    def zoomer(self, change):
        """－ 100% ＋; it calls change(-1), change(1), and change(0) for 100 %."""
        made = Zoomer(self.row, change)
        made.frame.pack(side="right", padx=(6, 8))
        return made

    def tag(self):
        """The coloured tag that says what the program is doing."""
        label = self.ttk.Label(self.row, style="Ok.Tag.TLabel")
        label.pack(side="right", padx=(0, 6))
        return label


class Zoomer:
    """The size of the window: smaller, how large it is now (a click: 100 %), larger. Signs that every
    font has: for others Windows reads all its fonts, 0.5 s when the program is opened first."""

    def __init__(self, parent, change):
        from tkinter import ttk

        self.frame = ttk.Frame(parent)
        self.less = ttk.Button(self.frame, text="–", style="Zoom.TButton", command=lambda: change(-1))
        self.now = ttk.Label(self.frame, style="Zoom.TLabel", cursor="hand2", anchor="center", width=5)
        self.more = ttk.Button(self.frame, text="+", style="Zoom.TButton", command=lambda: change(1))
        for widget in (self.less, self.now, self.more):
            widget.pack(side="left")
        self.now.bind("<Button-1>", lambda e: change(0))
        self.show()

    def show(self) -> None:
        self.now.configure(text=f"{scale.ZOOM:.0%}")
        self.less.state(["disabled" if scale.ZOOM == scale.ZOOMS[0] else "!disabled"])
        self.more.state(["disabled" if scale.ZOOM == scale.ZOOMS[-1] else "!disabled"])


def _paint(master, w: int, h: int, color_at):
    """An image from color_at(x, y) -> a colour; each pixel is the mean of 3 x 3 points."""
    import tkinter as tk

    points, cache = (1 / 6, 0.5, 5 / 6), {}
    rows = []
    for j in range(h):
        row = []
        for i in range(w):
            colors = [color_at(i + a, j + b) for b in points for a in points]
            key = tuple(colors)
            if key not in cache:
                parts = [[int(c[k:k + 2], 16) for c in colors] for k in (1, 3, 5)]
                cache[key] = "#%02x%02x%02x" % tuple(round(sum(p) / 9) for p in parts)
            row.append(cache[key])
        rows.append("{" + " ".join(row) + "}")
    image = tk.PhotoImage(master=master, width=w, height=h)
    image.put(" ".join(rows), to=(0, 0))
    return image


def rounded(master, w: int, h: int, r: float, fill: str, ground: str):
    """A filled rectangle with smooth round corners."""
    r = min(r, w / 2, h / 2)

    def color(x, y):
        dx, dy = max(r - x, x - (w - r), 0), max(r - y, y - (h - r), 0)
        return fill if dx * dx + dy * dy <= r * r else ground
    return _paint(master, w, h, color)


def ring(master, n: int, thick: float, parts: list[tuple[float, str]], rest: str, ground: str):
    """A ring of n pixels whose parts (value, colour) start at the top, with small gaps between them."""
    import math

    total = sum(v for v, _ in parts)
    shown = [(v, c) for v, c in parts if v]
    gap = 0.0 if len(shown) < 2 else 2.0 / (n / 2)

    def color(x, y):
        dx, dy = x - n / 2, y - n / 2
        d = math.hypot(dx, dy)
        if not n / 2 - thick <= d <= n / 2:
            return ground
        if not total:
            return rest
        at, end = math.atan2(dx, -dy) % (2 * math.pi), 0.0
        for v, c in shown:
            start, end = end, end + 2 * math.pi * v / total
            if at <= end:
                return c if at - start >= gap / 2 and end - at >= gap / 2 else ground
        return shown[-1][1]
    return _paint(master, n, n, color)


class Strip:
    """The first line of a card: what is chosen, in short, and a link on the right."""

    def __init__(self, parent, link: str = "", command=None):
        from tkinter import ttk

        self.ttk = ttk
        self.frame, self.started = parent, False
        if link:  # first, so that a long folder never pushes it out of the window
            label = ttk.Label(self.frame, text=link, style="StripLink.TLabel", cursor="hand2")
            label.pack(side="right", padx=(12, 0))
            label.bind("<Button-1>", lambda e: command())

    def add(self, widget, gap: int = 8):
        widget.pack(side="left", padx=(gap, 0) if self.started else 0)
        self.started = True
        return widget

    def label(self, text, style: str = "Strip", gap: int = 8):
        """text: a string, or a variable that is followed."""
        option = {"text": text} if isinstance(text, str) else {"textvariable": text}
        return self.add(self.ttk.Label(self.frame, style=f"{style}.TLabel", **option), gap)

    def line(self):
        self.label("|", "StripLine", 10)


class LogBar:
    """运行日志: one line at the foot of a card with the newest entry; a click shows all of it in `box`."""

    def __init__(self, card: Card, mono, open_file, name: str = "运行日志"):
        from tkinter import ttk

        inside = card.foot((16, 6, 16, 7))
        head = ttk.Frame(inside, style="Log.TFrame")
        head.pack(fill="x")
        self.name = name
        self.title = ttk.Label(head, text=f"{name} ▸", style="LogTitle.TLabel", cursor="hand2")
        self.title.pack(side="left")
        link = ttk.Label(head, text="打开日志文件", style="LogLink.TLabel", cursor="hand2")
        link.pack(side="right", padx=(12, 0))
        link.bind("<Button-1>", lambda e: open_file())
        self.last = ttk.Label(head, style="LogLine.TLabel", cursor="hand2")
        self.last.pack(side="left", padx=(12, 0), fill="x", expand=True)
        for widget in (self.title, self.last):
            widget.bind("<Button-1>", lambda e: self.toggle())
        self.body = ttk.Frame(inside, style="Log.TFrame")
        self.box = log_text(self.body, mono, 7)
        self.shown = False

    def toggle(self):
        self.shown = not self.shown
        self.title.configure(text=f"{self.name} {'▾' if self.shown else '▸'}")
        if self.shown:
            self.body.pack(fill="both", expand=True, pady=(6, 0))
            self.box.see("end")
        else:
            self.body.pack_forget()

    def newest(self):
        """Show the last line of the box in the bar, in its colour."""
        start = "end-1c linestart -1c linestart"
        text = self.box.get(start, "end-2c")
        tags = [t for t in self.box.tag_names("end-3c") if t in LOG_COLORS]
        self.last.configure(text=text, foreground=C[LOG_COLORS[tags[-1]]] if tags else C["text"])


def log_text(parent, mono, height: int):
    """A read-only text with the colours of the log, and its scroll bar."""
    import tkinter as tk
    from tkinter import ttk

    box = tk.Text(parent, height=height, wrap="word", state="disabled", relief="flat", borderwidth=0, padx=8, pady=6,
                  font=mono, background=C["log"], foreground=C["text"], highlightthickness=0, spacing1=1,
                  selectbackground=C["select"], selectforeground=C["text"])
    scroll = ttk.Scrollbar(parent, command=box.yview)
    box.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right", fill="y")
    box.pack(side="left", fill="both", expand=True)
    for tag, color in LOG_COLORS.items():
        box.tag_configure(tag, foreground=C[color])
    return box
