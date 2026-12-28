"""The look of the window: light grey frame, white pages, green accent, as in yingzi-downloader.

ttk's clam theme is used on Windows too: the native theme does not take colours.
"""

from __future__ import annotations

import sys

C = {
    "window": "#E2E5E8", "page": "#FFFFFF", "head": "#F6F7F8", "border": "#DDE1E5", "line": "#C9CED3",
    "text": "#1F2328", "label": "#4B5560", "muted": "#5B6570", "faint": "#A7ADB3",
    "accent": "#0F7A3C", "accent_hover": "#0A6431", "accent_soft": "#EAF5EE",
    "strip": "#F4F8F5", "strip_border": "#D3E6D9", "dark": "#1F2328", "dark_hover": "#3A4048",
    "select": "#D9EFE1", "disabled": "#F3F4F5", "trough": "#E3E6E9",
    "log": "#FAFBFB", "log_time": "#8A939C", "warn_bg": "#FFF4D6",
}
OK, WARN, BAD, HEAD = "#0F7A3C", "#9A5B00", "#B42318", "#1F6F8B"
LOG_COLORS = {"ok": OK, "empty": "#7A5D00", "fail": BAD, "alert": WARN, "warn": WARN, "bad": BAD, "head": HEAD,
              "info": C["text"], "step": C["label"], "prog": C["muted"], "time": C["log_time"]}
CHECKS = {  # checked, fill, border
    "off": (False, "#FFFFFF", "#A7ADB3"), "hover": (False, "#FFFFFF", OK), "on": (True, OK, OK),
    "off_disabled": (False, "#F3F4F5", "#D0D4D8"), "on_disabled": (True, "#A9CDB6", "#A9CDB6"),
}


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


def apply(root) -> tuple[tuple, tuple]:
    """Fonts, colours and styles for the window and its dialogs. Returns (base font, mono font)."""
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
    base, bold, title = (ui, size), (ui, size, "bold"), (ui, size + 1, "bold")

    style = ttk.Style(root)
    style.theme_use("clam")
    page, line, text, accent = C["page"], C["line"], C["text"], C["accent"]
    root.configure(bg=C["window"])
    for option, value in (("font", base), ("selectBackground", C["select"]), ("selectForeground", text)):
        root.option_add(f"*TCombobox*Listbox.{option}", value)
    style.configure(".", font=base, background=page, foreground=text, bordercolor=line, lightcolor=page,
                    darkcolor=page, troughcolor=C["trough"], focuscolor=accent, selectbackground=C["select"],
                    selectforeground=text, fieldbackground=page, insertcolor=text, arrowcolor=C["muted"])
    style.configure("Window.TFrame", background=C["window"])

    # buttons: white with a thin border; one dark main button on each page
    style.configure("TButton", padding=(10, 4), relief="solid")
    style.map("TButton", background=[("disabled", C["disabled"]), ("pressed", "#E9ECEE"), ("active", "#F3F5F6")],
              foreground=[("disabled", C["faint"])], bordercolor=[("focus", accent)])
    for name, color, hover in (("Accent.TButton", accent, C["accent_hover"]),
                               ("Main.TButton", C["dark"], C["dark_hover"])):
        style.configure(name, background=color, foreground="#FFFFFF", bordercolor=color, lightcolor=color,
                        darkcolor=color, font=bold, padding=(14, 5) if name == "Main.TButton" else (12, 4))
        states = [("disabled", "#B9C2BC"), ("pressed", hover), ("active", hover)]
        style.map(name, background=states, bordercolor=states, lightcolor=states, darkcolor=states,
                  foreground=[("disabled", "#FFFFFF")])
    style.configure("Small.TButton", padding=(8, 1), width=-4, bordercolor="#D6DADE")
    style.configure("SmallOn.TButton", padding=(8, 1), width=-4, foreground=accent, background=C["accent_soft"],
                    bordercolor=accent, lightcolor=C["accent_soft"], darkcolor=C["accent_soft"], font=bold)
    style.map("SmallOn.TButton", background=[("active", "#DDF0E4")])

    # check boxes, radio buttons, fields
    n = 15
    root.check_images = {key: tk.PhotoImage(master=root) for key in CHECKS}  # Tk does not keep them
    for key, (checked, fill, border) in CHECKS.items():
        draw_check(root.check_images[key], n, checked, fill, border, gap=5)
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
    style.configure("TRadiobutton", indicatorbackground=page, indicatorforeground=accent, upperbordercolor=line,
                    lowerbordercolor=line)
    for name in ("TCheckbutton", "TRadiobutton"):
        style.map(name, background=[("active", page)], foreground=[("disabled", C["faint"])])
    for name in ("TEntry", "TCombobox"):
        style.configure(name, padding=(6, 3))
        style.map(name, bordercolor=[("focus", accent)], lightcolor=[("focus", page)],
                  fieldbackground=[("disabled", C["disabled"]), ("readonly", page)],
                  foreground=[("disabled", C["faint"])])

    # tabs: the pages of the window (Main) and the tables inside 系统关注
    window, head, border = C["window"], C["head"], C["border"]
    style.configure("Main.TNotebook", background=window, bordercolor=window, lightcolor=window, darkcolor=window,
                    tabmargins=(8, 6, 8, 0))
    style.configure("Main.TNotebook.Tab", padding=(22, 7), font=title, background=window, foreground=C["label"],
                    bordercolor=window, lightcolor=window)
    style.map("Main.TNotebook.Tab", background=[("selected", page)], foreground=[("selected", text)],
              bordercolor=[("selected", page)], lightcolor=[("selected", page)], padding=[("selected", (22, 7))],
              expand=[("selected", (0, 0, 0, 0))])
    style.configure("TNotebook", background=head, bordercolor=border, darkcolor=border, tabmargins=(4, 4, 4, 0))
    style.configure("TNotebook.Tab", padding=(16, 6), background=head, foreground=C["label"], bordercolor=border,
                    lightcolor=head)
    style.map("TNotebook.Tab", background=[("selected", page)], foreground=[("selected", accent)],
              lightcolor=[("selected", page)], padding=[("selected", (16, 6))])

    style.configure("TLabelframe", bordercolor=border, relief="solid")
    style.configure("Treeview", rowheight=26, bordercolor=border)
    style.map("Treeview", background=[("selected", C["select"])], foreground=[("selected", text)])
    style.configure("Treeview.Heading", font=bold, background=head, foreground=C["label"], bordercolor=border,
                    lightcolor=head, darkcolor=border, relief="flat", padding=(6, 5))
    style.map("Treeview.Heading", background=[("active", "#EEF0F2")])
    grip = C["trough"]
    style.configure("TScrollbar", background=grip, troughcolor=head, bordercolor=head, lightcolor=grip,
                    darkcolor=grip, gripcount=0)
    style.map("TScrollbar", background=[("active", "#D3D8DC")])
    style.configure("Horizontal.TProgressbar", background=accent, bordercolor=grip, lightcolor=accent,
                    darkcolor=accent, thickness=8)

    # labels; Muted, Hint, Section and Alert are also used by the dialogs of tidypptsdd
    for name, options in {
        "Muted": dict(foreground=C["muted"]), "Hint": dict(foreground=accent), "Section": dict(font=title),
        "Strong": dict(foreground=accent, font=bold),
        "Alert": dict(foreground=WARN, background=C["warn_bg"], padding=(12, 7)),
        "Strip": dict(background=C["strip"]), "StripMuted": dict(background=C["strip"], foreground=C["muted"]),
        "StripOk": dict(background=C["strip"], foreground=accent),
        "StripLine": dict(background=C["strip"], foreground="#C3C9CF"),
        "StripLink": dict(background=C["strip"], foreground=accent, font=bold),
        "LogTitle": dict(background=C["log"], font=bold), "LogLink": dict(background=C["log"], foreground=C["muted"]),
        "LogLine": dict(background=C["log"], font=(mono, size)),
    }.items():
        style.configure(f"{name}.TLabel", **options)
    style.configure("Strip.TFrame", background=C["strip"])
    style.configure("Log.TFrame", background=C["log"])
    return base, (mono, size)


# ---------------------------------------------------------------- parts of a page

def align_headings(*trees) -> None:
    """The titles of tidypptsdd's tables above their values, which start at the left."""
    for tree in trees:
        for column in tree["columns"]:
            tree.heading(column, anchor="w")


def boxed(parent, style: str = "TFrame", color: str = "page", border: str = "border", padding=(12, 8)):
    """A frame with a one-pixel border. Returns (the border, to place; the inside, to fill)."""
    import tkinter as tk
    from tkinter import ttk

    outer = tk.Frame(parent, bg=C[color], highlightthickness=1, highlightbackground=C[border])
    inner = ttk.Frame(outer, style=style, padding=padding)
    inner.pack(fill="both", expand=True)
    return outer, inner


class Strip:
    """The green line at the top of a page: what is chosen, in short, and a link on the right."""

    def __init__(self, parent, link: str = "", command=None):
        from tkinter import ttk

        self.ttk = ttk
        self.outer, self.frame = boxed(parent, "Strip.TFrame", "strip", "strip_border", (12, 6))
        self.outer.pack(fill="x")
        if link:  # first, so that a long folder never pushes it out of the window
            label = ttk.Label(self.frame, text=link, style="StripLink.TLabel", cursor="hand2")
            label.pack(side="right", padx=(12, 0))
            label.bind("<Button-1>", lambda e: command())

    def add(self, widget, gap: int = 8):
        widget.pack(side="left", padx=(gap, 0) if self.frame.pack_slaves() else 0)
        return widget

    def label(self, text, style: str = "Strip", gap: int = 8):
        """text: a string, or a variable that is followed."""
        option = {"text": text} if isinstance(text, str) else {"textvariable": text}
        return self.add(self.ttk.Label(self.frame, style=f"{style}.TLabel", **option), gap)

    def line(self):
        self.label("|", "StripLine", 10)


class LogBar:
    """运行日志: one line with the newest entry; a click shows all of it in `box`."""

    def __init__(self, parent, mono, open_file):
        import tkinter as tk
        from tkinter import ttk

        self.outer, inside = boxed(parent, "Log.TFrame", "log", padding=(10, 5))
        head = ttk.Frame(inside, style="Log.TFrame")
        head.pack(fill="x")
        self.title = ttk.Label(head, text="运行日志 ▸", style="LogTitle.TLabel", cursor="hand2")
        self.title.pack(side="left")
        link = ttk.Label(head, text="打开日志文件", style="LogLink.TLabel", cursor="hand2")
        link.pack(side="right", padx=(12, 0))
        link.bind("<Button-1>", lambda e: open_file())
        self.last = ttk.Label(head, style="LogLine.TLabel", cursor="hand2")
        self.last.pack(side="left", padx=(12, 0), fill="x", expand=True)
        for widget in (self.title, self.last):
            widget.bind("<Button-1>", lambda e: self.toggle())
        self.body = ttk.Frame(inside, style="Log.TFrame")
        self.box = log_text(self.body, mono, 9)
        self.shown = False

    def toggle(self):
        self.shown = not self.shown
        self.title.configure(text="运行日志 ▾" if self.shown else "运行日志 ▸")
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
        self.last.configure(text=text, foreground=LOG_COLORS[tags[-1]] if tags else C["text"])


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
        box.tag_configure(tag, foreground=color)
    return box
