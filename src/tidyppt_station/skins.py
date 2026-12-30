"""The rounded cards, buttons, fields and tags of the window.

ttk's clam theme only draws square ones. Here each is a small picture, drawn by the program in
the colours in use, that ttk stretches in the middle and not at its corners. The corners are
transparent; behind them is the "background" of the style."""

from __future__ import annotations

import struct
import zlib

from .scale import px

SHADOW = 2          # under a card
PILLS = {"Ok": ("ok", "ok_bg"), "Info": ("info", "retry_bg"), "Warn": ("warn", "warn_bg"), "Bad": ("bad", "bad_bg"),
         "Muted": ("muted", "off_bg"), "Empty": ("empty", "empty_bg")}      # ink, ground: keys of theme.C
GROUNDS = {"": "page", "Ground": "window", "Select": "select", "Now": "now_bg"}      # what a tag or button lies on

# name: (radius, "round" for half the height of a line of text, fill, border), colours by their keys in theme.C
BOXES = {
    "button": (8, "page", "line"), "button_hover": (8, "hover", "line"), "button_down": (8, "pressed", "line"),
    "button_off": (8, "disabled", "border"), "button_focus": (8, "page", "accent"),
    "main": (8, "fill", ""), "main_hover": (8, "accent_hover", ""), "main_off": (8, "off_button", ""),
    "main_focus": (8, "fill", "text"),
    "chip": (6, "chip", ""), "chip_hover": (6, "pressed", ""), "chip_focus": (6, "chip", "accent"),
    "chip_off": (6, "disabled", ""), "chip_on": (6, "accent_soft", ""), "chip_on_hover": (6, "accent_soft_hover", ""),
    "pick": ("round", "page", "line"), "pick_hover": ("round", "hover", "line"), "pick_focus": ("round", "page", "accent"),
    "pick_on": ("round", "fill", ""), "pick_on_hover": ("round", "accent_hover", ""),
    "field": (7, "page", "line"), "field_focus": (7, "page", "accent"), "field_off": (7, "disabled", "border"),
    "track": (10, "track", ""), "page_on": (7, "page_on", "border"),
    "trough": (3, "trough", ""), "bar": (3, "fill", ""), "thumb": (3, "grip", ""), "thumb_hover": (3, "grip_hover", ""),
    **{f"tag_{name}": ("tag", ground, "") for name, (_, ground) in PILLS.items()},
}
LINES = {"row": ("", "", "border"), "head": ("head", "border", "border"), "tab": ("", "", ""),
         "tab_on": ("", "", "accent")}      # fill, line at the top, line at the bottom


def _png(w: int, h: int, pixel) -> bytes:
    """pixel(x, y) -> (r, g, b, a)"""
    def chunk(name, data):
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))

    rows = b"".join(b"\0" + bytes(v for x in range(w) for v in pixel(x, y)) for y in range(h))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows, 1)) + chunk(b"IEND", b""))


def _rgb(color: str) -> tuple[int, int, int]:
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def _over(top, a: float, under, b: float):
    """The colour `top` with opacity a on `under` with opacity b."""
    out = a + b * (1 - a)
    if not out:
        return 0, 0, 0, 0.0
    return *((t * a + u * b * (1 - a)) / out for t, u in zip(top, under)), out


def box(r: float, fill: str, line: str = "", width: float = 1, shadow: int = 0, top: bool = True) -> bytes:
    """A rounded box of the smallest size. top=False: the lower part of a card, with a line at its top."""
    n = 2 * int(r + 0.999) + 2
    h = n + shadow
    fill, line = _rgb(fill), _rgb(line or fill)

    def cover(x, y, inset=0.0, down=0.0):
        """How much of the pixel is in the box."""
        y -= down
        radius = max(0.0, r - inset)
        qx = abs(x + 0.5 - n / 2) - (n / 2 - inset - radius)
        qy = (y + 0.5 - n / 2) if not top else abs(y + 0.5 - n / 2)
        qy -= n / 2 - inset - radius
        d = (max(qx, 0) ** 2 + max(qy, 0) ** 2) ** 0.5 + min(max(qx, qy), 0) - radius
        return max(0.0, min(1.0, 0.5 - d))

    def pixel(x, y):
        color = (0, 0, 0, 0.0)
        for down in range(1, shadow + 1):       # soft: a few weak ones under each other
            color = _over((20, 40, 30), 0.03 * cover(x, y, down=down), color[:3], color[3])
        color = _over(line, cover(x, y), color[:3], color[3])
        inside = cover(x, y, width) if top or y >= width else 0.0
        color = _over(fill, inside, color[:3], color[3])
        return *(round(v) for v in color[:3]), round(255 * color[3])
    return _png(n, h, pixel)


def line(fill: str, above: str, below: str, thick: int = 1) -> bytes:
    n = 2 * thick + 4
    clear = (0, 0, 0, 0)
    inside = (*_rgb(fill), 255) if fill else clear

    def pixel(x, y):
        if above and y < thick:
            return *_rgb(above), 255
        return (*_rgb(below), 255) if below and y >= n - thick else inside
    return _png(n, n, pixel)


def draw(root, colors: dict, height: int) -> dict[str, int]:
    """Draw all of them in these colours. They are kept in root.skins, because Tk does not keep
    them. Returns the width of the corners, for element_create."""
    import tkinter as tk

    if not hasattr(root, "skins"):
        root.skins = {}
    corners = {}

    def put(name, data, corner):
        if name in root.skins:
            root.skins[name].configure(data=data)
        else:
            root.skins[name] = tk.PhotoImage(master=root, data=data)
        corners[name] = corner

    hair = max(1, px(1))
    for name, (r, fill, border) in BOXES.items():
        r = {"round": (height + 2 * px(4)) // 2, "tag": (height + 2 * px(2)) // 2}.get(r) or px(r)
        if name in ("thumb", "thumb_hover", "trough", "bar"):
            r = max(2, r)
        put(name, box(r, colors[fill], colors[border] if border else "", hair), int(r + 0.999))
    r, shadow = px(12), max(1, px(SHADOW))
    put("card", box(r, colors["page"], colors["border"], hair, shadow), (r, r, r, r + shadow))
    put("foot", box(r, colors["head"], colors["border"], hair, shadow, top=False), (r, hair + 1, r, r + shadow))
    for name, (fill, above, below) in LINES.items():
        thick = max(2, px(2)) if name.startswith("tab") else hair
        put(name, line(colors[fill] if fill else "", colors[above] if above else "", colors[below] if below else "", thick), (0, thick, 0, thick))
    return corners


def styles(root, style, colors: dict, height: int) -> None:
    """The ttk styles that are made of these pictures; again after the colours have changed."""
    corners, images, known = draw(root, colors, height), root.skins, style.element_names()

    def element(name, first, *states):
        if f"Skin.{name}" not in known:
            style.element_create(f"Skin.{name}", "image", images[first],
                                 *((*state, images[image]) for *state, image in states),
                                 border=corners[first], padding=0, sticky="nswe")

    element("button", "button", ("disabled", "button_off"), ("pressed", "button_down"), ("active", "button_hover"),
            ("focus", "button_focus"))
    element("main", "main", ("disabled", "main_off"), ("pressed", "main_hover"), ("active", "main_hover"),
            ("focus", "main_focus"))
    element("chip", "chip", ("disabled", "chip_off"), ("active", "chip_hover"), ("focus", "chip_focus"))
    element("chip_on", "chip_on", ("active", "chip_on_hover"), ("focus", "chip_focus"))
    element("pick", "pick", ("active", "pick_hover"), ("focus", "pick_focus"))
    element("pick_on", "pick_on", ("active", "pick_on_hover"))
    element("field", "field", ("disabled", "field_off"), ("focus", "field_focus"))
    element("thumb", "thumb", ("active", "thumb_hover"))
    element("tab", "tab", ("selected", "tab_on"))
    for name in ("card", "foot", "track", "page_on", "trough", "row", "head", *(f"tag_{p}" for p in PILLS)):
        element(name, name)

    element("pbar", "bar")

    def button(name, skin):
        style.layout(name, [(f"Skin.{skin}", {"sticky": "nswe", "children": [("Button.padding", {
            "sticky": "nswe", "children": [("Button.label", {"sticky": "nswe"})]})]})])

    def label(name, skin):
        style.layout(name, [(f"Skin.{skin}", {"sticky": "nswe", "children": [("Label.padding", {
            "sticky": "nswe", "children": [("Label.label", {"sticky": "nswe"})]})]})])

    for name, skin in (("TButton", "button"), ("Accent.TButton", "main"), ("Main.TButton", "main"),
                       ("Small.TButton", "chip"), ("SmallOn.TButton", "chip_on"), ("Pick.TButton", "pick"),
                       ("PickOn.TButton", "pick_on"), ("Drop.TButton", "button")):
        button(name, skin)
    style.layout("Link.TButton", [("Button.padding", {"sticky": "nswe", "children": [("Button.label", {"sticky": "nswe"})]})])
    for name in ("Card", "Foot", "Track"):
        style.layout(f"{name}.TFrame", [(f"Skin.{name.lower()}", {"sticky": "nswe"})])
        style.configure(f"{name}.TFrame", background=colors["page" if name == "Track" else "window"])
    label("NavOn.TLabel", "page_on")
    for name, (ink, _) in PILLS.items():
        label(f"{name}.Tag.TLabel", f"tag_{name}")
        for ground, key in GROUNDS.items():
            style.configure(f"{ground}.{name}.Tag.TLabel" if ground else f"{name}.Tag.TLabel", padding=(8, 2),
                            foreground=colors[ink], background=colors[key])
    style.layout("TEntry", [("Skin.field", {"sticky": "nswe", "children": [("Entry.padding", {
        "sticky": "nswe", "children": [("Entry.textarea", {"sticky": "nswe"})]})]})])
    style.layout("TCombobox", [("Skin.field", {"sticky": "nswe", "children": [
        ("Skin.arrow", {"side": "right", "sticky": ""}),
        ("Combobox.padding", {"expand": "1", "sticky": "nswe", "children": [("Combobox.textarea", {"sticky": "nswe"})]})]})])
    style.layout("TNotebook.Tab", [("Skin.tab", {"sticky": "nswe", "children": [("Notebook.padding", {
        "sticky": "nswe", "children": [("Notebook.label", {"sticky": ""})]})]})])
    style.layout("Treeview.Heading", [("Skin.head", {"sticky": "nswe"}), ("Treeheading.padding", {
        "sticky": "nswe", "children": [("Treeheading.image", {"side": "right", "sticky": ""}),
                                       ("Treeheading.text", {"sticky": "we"})]})])
    style.layout("Treeview.Row", [("Treeitem.row", {"sticky": "nswe"}), ("Skin.row", {"sticky": "nswe"})])
    style.layout("Horizontal.TProgressbar", [("Skin.trough", {"sticky": "we", "children": [
        ("Skin.pbar", {"side": "left", "sticky": "ns"})]})])
    for way, side in (("Vertical", "ns"), ("Horizontal", "ew")):
        style.layout(f"{way}.TScrollbar", [(f"{way}.Scrollbar.trough", {"sticky": side, "children": [
            ("Skin.thumb", {"expand": "1", "sticky": "nswe"})]})])


def draw_arrow(root, style, color: str) -> None:
    """The small arrow at the right of a list of choices, with the space around it."""
    import tkinter as tk

    n, w, h = px(22), px(8), px(4)
    x0, y0, ink = (n - w) / 2 - px(1), (n - h) / 2, _rgb(color)

    def pixel(x, y):
        hit = sum(0 <= y + b - y0 <= h and abs(x + a - x0 - w / 2) <= (h - (y + b - y0)) * w / 2 / h
                  for a in (1 / 6, 0.5, 5 / 6) for b in (1 / 6, 0.5, 5 / 6))
        return *ink, round(hit * 255 / 9)
    data = _png(n, n, pixel)
    if hasattr(root, "arrow_image"):
        root.arrow_image.configure(data=data)
    else:
        root.arrow_image = tk.PhotoImage(master=root, data=data)
    if "Skin.arrow" not in style.element_names():
        style.element_create("Skin.arrow", "image", root.arrow_image, border=0, sticky="")


class Tags:
    """Coloured rounded tags over the cells of a table; the cells keep their text, so that sorting
    and export do not know of them. Only the rows that are seen have one.

    columns: {name of the column: text of the cell -> a key of PILLS, or "" for plain text}"""

    def __init__(self, tree, columns: dict):
        self.tree, self.columns, self.labels, self.waiting = tree, columns, [], False
        for name in ("insert", "delete", "item", "set", "move", "selection_set", "see"):
            setattr(tree, name, self.after(getattr(tree, name)))
        for event in ("<Configure>", "<<TreeviewSelect>>", "<<ThemeChanged>>", "<B1-Motion>", "<ButtonRelease-1>", "<Map>"):
            tree.bind(event, lambda e: self.later(), add="+")

    def after(self, method):
        def call(*args, **options):
            self.later()
            return method(*args, **options)
        return call

    def scroll(self, bar):
        """The yscrollcommand of the table."""
        def moved(first, last):
            bar.set(first, last)
            self.later()
        return moved

    def later(self):
        if not self.waiting:
            self.waiting = True
            self.tree.after_idle(self.draw)

    def draw(self):
        if not self.tree.winfo_exists():
            return
        try:
            self.place()        # reading the table asks for later(), too: not while waiting
        finally:
            self.waiting = False

    def place(self):
        from tkinter import ttk

        tree, used = self.tree, 0
        chosen, height, y, seen = set(tree.selection()), tree.winfo_height(), 0, None
        while y < height:
            row = tree.identify_row(y)
            cell = tree.bbox(row) if row and row != seen else ""
            if not cell:
                y += 8
                continue
            seen = row
            y = cell[1] + cell[3]
            ground = "Select." if row in chosen else "Now." if "now" in tree.item(row, "tags") else ""
            for column, kind_of in self.columns.items():
                text = str(tree.set(row, column))
                kind, cell = kind_of(text) if text else "", tree.bbox(row, column)
                if not kind or not cell:
                    continue
                if used == len(self.labels):
                    self.labels.append(self.make(ttk.Label(tree)))
                label = self.labels[used]
                used += 1
                label.configure(text=text, style=f"{ground}{kind}.Tag.TLabel")
                x, top, w, h = cell
                tall = min(label.winfo_reqheight(), h - 2)
                label.place(x=x + px(2), y=top + (h - tall) // 2, height=tall,
                            width=min(label.winfo_reqwidth(), max(1, w - px(4))))
        for label in self.labels[used:]:
            label.place_forget()

    def make(self, label):
        """A click on a tag is one on the table."""
        def click(event, kind):
            x, y = label.winfo_x() + event.x, label.winfo_y() + event.y
            self.tree.event_generate(kind, x=x, y=y, time=event.time, state=event.state)
        label.bind("<Button-1>", lambda e: click(e, "<Button-1>"))
        label.bind("<ButtonRelease-1>", lambda e: click(e, "<ButtonRelease-1>"))
        label.bind("<MouseWheel>", lambda e: self.tree.event_generate("<MouseWheel>", delta=e.delta))
        for button in (4, 5):
            label.bind(f"<Button-{button}>", lambda e, b=button: self.tree.event_generate(f"<Button-{b}>"))
        return label
