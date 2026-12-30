"""The rounded cards, buttons, fields and tags of the window.

ttk's clam theme only draws square ones. Here each is a small picture, drawn by the program in
the colours in use, that ttk repeats in the middle and not at its corners.

Two things keep this fast. No picture has half transparent pixels, because Tk then reads back
what is on the screen for each piece that it draws; so the colour behind a box is part of its
picture, and "button.Ground" is the button on the grey page. And the middle is large, so that
a card is a few pieces and not thousands."""

from __future__ import annotations

import functools
import struct
import zlib

from . import scale
from .scale import px

SHADOW = 2          # under a card
PILLS = {"Ok": ("ok", "ok_bg"), "Info": ("info", "retry_bg"), "Warn": ("warn", "warn_bg"), "Bad": ("bad", "bad_bg"),
         "Muted": ("muted", "off_bg"), "Empty": ("empty", "empty_bg")}      # ink, ground: keys of theme.C
GROUNDS = {"": "page", "Ground": "window", "Select": "select", "Now": "now_bg", "Foot": "head"}    # what a box lies on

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
    "trough": (3, "trough", ""), "thumb": (3, "grip", ""), "thumb_hover": (3, "grip_hover", ""),
    **{f"tag_{name}": ("tag", ground, "") for name, (_, ground) in PILLS.items()},
}
# elements: {name: (picture, (state, picture) ...)}
STATES = {
    "button": ("button", ("disabled", "button_off"), ("pressed", "button_down"), ("active", "button_hover"),
               ("focus", "button_focus")),
    "main": ("main", ("disabled", "main_off"), ("pressed", "main_hover"), ("active", "main_hover"),
             ("focus", "main_focus")),
    "chip": ("chip", ("disabled", "chip_off"), ("active", "chip_hover"), ("focus", "chip_focus")),
    "chip_on": ("chip_on", ("active", "chip_on_hover"), ("focus", "chip_focus")),
    "pick": ("pick", ("active", "pick_hover"), ("focus", "pick_focus")),
    "pick_on": ("pick_on", ("active", "pick_on_hover")),
    "field": ("field", ("disabled", "field_off"), ("focus", "field_focus")),
    "thumb": ("thumb", ("active", "thumb_hover")),
}
WIDE = ("field", "field_focus", "field_off", "track", "trough")
ON = {"button": ("", "Ground", "Foot"), "main": ("", "Ground"), "trough": ("Ground",), "page_on": ("Track",),
      **{f"tag_{name}": ("", "Select", "Now") for name in PILLS}}       # the grounds of a box, when not only the page


def _png(rows: list[bytes], kind: int = 2) -> bytes:
    """A picture of rows of pixels: r g b, or with kind 6 r g b a."""
    def chunk(name, data):
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))

    size = struct.pack(">IIBBBBB", len(rows[0]) // (3 if kind == 2 else 4), len(rows), 8, kind, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", size)
            + chunk(b"IDAT", zlib.compress(b"\0" + b"\0".join(rows), 1)) + chunk(b"IEND", b""))


def _rgb(color: str) -> bytes:
    return bytes.fromhex(color[1:])


@functools.lru_cache(maxsize=None)
def _cover(r: float, inset: float, tall: bool = False) -> list[list[float]]:
    """How much of each pixel is in a box with round corners: its left part, up to the middle.
    inset: the box without its border. tall: without the upper corners."""
    n = 2 * int(r + 0.999) + 2
    radius = max(0.0, r - inset)
    straight = n / 2 - inset - radius
    rows = []
    for y in range(n):
        qy = (y + 0.5 - n / 2 if tall else abs(y + 0.5 - n / 2)) - straight
        row = []
        for x in range(n // 2):
            qx = n / 2 - x - 0.5 - straight
            d = (max(qx, 0) ** 2 + max(qy, 0) ** 2) ** 0.5 + min(max(qx, qy), 0) - radius
            row.append(max(0.0, min(1.0, 0.5 - d)))
        rows.append(row)
    return rows


@functools.lru_cache(maxsize=None)      # the look may be changed back
def box(r: float, fill: str, line: str, ground: str, middle: tuple[int, int], width: float = 1, shadow: int = 0,
        top: bool = True) -> bytes:
    """A rounded box: its corners, and `middle` (width, height) between them. top=False: the lower
    part of a card, with a line at its top."""
    corner = int(r + 0.999)
    n = 2 * corner + 2
    fill, line, ground = _rgb(fill), _rgb(line or fill), _rgb(ground)
    outer, inner = _cover(r, 0, not top), _cover(r, width, not top)
    known: dict[tuple, bytes] = {}

    def pixel(x, y):
        shade = tuple(outer[y - down][x] if 0 <= y - down < n else 0.0 for down in range(1, shadow + 1))
        a, b = (outer[y][x], inner[y][x] if top or y >= width else 0.0) if y < n else (0.0, 0.0)
        key = (a, b) if a >= 1 else (a, b, shade)
        if key not in known:
            color = ground
            for part in shade:       # soft: a few weak ones under each other
                color = [t * 0.03 * part + u * (1 - 0.03 * part) for t, u in zip((20, 40, 30), color)]
            for ink, part in ((line, a), (fill, b)):
                color = [t * part + u * (1 - part) for t, u in zip(ink, color)]
            known[key] = bytes(round(v) for v in color)
        return known[key]

    rows = []
    for y in range(n + shadow):
        if top and not shadow and y > corner:       # the lower half is the upper one
            rows.append(rows[n - 1 - y])
            continue
        left = [pixel(x, y) for x in range(corner + 1)]
        row = b"".join(left) + left[-1] * middle[0] + b"".join(reversed(left))
        rows += [row] * (middle[1] + 1 if y == corner else 1)
    return _png(rows)


def bar(r: int, fill: str) -> bytes:
    """The done part of a progress bar: its corners show the bar under it, so they are not smooth."""
    ink, clear, n = _rgb(fill) + b"\xff", bytes(4), 2 * r + 2

    def inside(x, y):
        dx, dy = max(r - x - 0.5, x + 0.5 - n + r, 0), max(r - y - 0.5, y + 0.5 - n + r, 0)
        return dx * dx + dy * dy <= r * r
    rows = []
    for y in range(n):
        row = [ink if inside(x, y) else clear for x in range(n)]
        rows.append(b"".join(row[:r + 1] + [row[r]] * 100 + row[r + 1:]))
    return _png(rows, 6)


def draw(root, colors: dict, height: int) -> dict[str, tuple]:
    """Draw all of them in these colours. They are kept in root.skins, because Tk does not keep
    them; one set for each size, because Tk hangs when a picture is smaller than the corners of an
    element that still shows it. Returns the corners of each, for element_create."""
    import tkinter as tk

    if not hasattr(root, "skins"):
        root.skins = {}
    corners, pictures = {}, root.skins.setdefault(scale.S, {})

    def put(name, data, corner):
        if name in pictures:
            pictures[name].configure(data=data)
        else:
            pictures[name] = tk.PhotoImage(master=root, data=data)
        corners[name] = corner

    hair = max(1, px(1))
    of_state = {picture: name for name, (first, *more) in STATES.items() for picture in (first, *(p for _, p in more))}
    for name, (r, fill, border) in BOXES.items():
        r = {"round": (height + 2 * px(4)) // 2, "tag": (height + 2 * px(2)) // 2}.get(r) or max(2, px(r))
        middle = px((60, 6) if name.startswith("tag") else (300, 16) if name in WIDE else (110, 16))
        for on in ON.get(of_state.get(name, name), ("",)):
            ground = "track" if on == "Track" else GROUNDS[on]
            put(f"{name}.{on}", box(r, colors[fill], colors[border] if border else "", colors[ground], middle, hair),
                (int(r + 0.999),) * 4)
    r, shadow = px(12), max(1, px(SHADOW))
    for name in ("card", "foot"):
        top = name == "card"
        put(f"{name}.", box(r, colors["page" if top else "head"], colors["border"], colors["window"], px((600, 120)), hair,
                            shadow, top), (r, r if top else hair + 1, r, r + shadow))
    r = max(2, px(3))
    put("bar.", bar(r, colors["fill"]), (r,) * 4)
    put("row.", _png([_rgb(colors["border"]) * px(1000)] * hair), (0,) * 4)
    edge, plain = _rgb(colors["border"]) * px(500), _rgb(colors["head"]) * px(500)
    put("head.", _png([edge] * hair + [plain] * px(30) + [edge] * hair), (0, hair, 0, hair))
    for name, color in (("tab", "page"), ("tab_on", "accent")):
        put(f"{name}.", _png([_rgb(colors[color]) * 200] * max(2, px(2))), (0,) * 4)
    return corners


def styles(root, style, colors: dict, height: int) -> None:
    """The ttk styles that are made of these pictures; again after the colours have changed."""
    corners, images, known = draw(root, colors, height), root.skins[scale.S], set(style.element_names())
    # Tk fixes the corners of an element when it is made: after a zoom there is another set of them
    number = list(root.skins).index(scale.S)
    size = f"Z{number}." if number else ""

    def layout(name, parts):
        def named(part):
            element, options = part
            if "children" in options:
                options = {**options, "children": [named(p) for p in options["children"]]}
            return size + element if "Skin." in element and element != "Skin.arrow" else element, options
        style.layout(name, [named(p) for p in parts])

    def element(name, on="", states=(), sticky="nswe", tall=None):
        """Skin.<name> on that ground; as small as its corners, not as its picture."""
        full = f"{size}{on}Skin.{name}"
        if full not in known:
            first, *more = states or (name,)
            left, top, right, below = corners[f"{first}.{on}"]
            style.element_create(full, "image", images[f"{first}.{on}"],
                                 *((state, images[f"{image}.{on}"]) for state, image in more),
                                 border=(left, top, right, below), padding=0, sticky=sticky,
                                 width=left + right + 2, height=tall or top + below + 2)

    for name, states in STATES.items():
        for on in ON.get(name, ("",)):
            element(name, on, states)
    for name in ("card", "foot", "track", "trough", "page_on", "bar", "head", *(f"tag_{p}" for p in PILLS)):
        for on in ON.get(name, ("",)):
            element(name, on)
    element("row", sticky="swe", tall=max(1, px(1)))
    element("tab", states=("tab", ("selected", "tab_on")), sticky="swe", tall=max(2, px(2)))
    # the parts that a widget looks for have these last names
    if f"{size}Skin.pbar" not in known:
        style.element_create(f"{size}Skin.pbar", "image", images["bar."], border=corners["bar."], padding=0, sticky="nswe",
                             width=2, height=2 * corners["bar."][0])

    def button(name, skin):
        layout(name, [(skin, {"sticky": "nswe", "children": [("Button.padding", {
            "sticky": "nswe", "children": [("Button.label", {"sticky": "nswe"})]})]})])

    def label(name, skin):
        layout(name, [(skin, {"sticky": "nswe", "children": [("Label.padding", {
            "sticky": "nswe", "children": [("Label.label", {"sticky": "nswe"})]})]})])

    for name, skin in (("TButton", "button"), ("Accent.TButton", "main"), ("Main.TButton", "main"),
                       ("Small.TButton", "chip"), ("Zoom.TButton", "button"), ("SmallOn.TButton", "chip_on"), ("Pick.TButton", "pick"),
                       ("PickOn.TButton", "pick_on"), ("Drop.TButton", "button")):
        button(name, f"Skin.{skin}")
    for name, skin in (("Ground.TButton", "button"), ("Ground.Stop.TButton", "button"), ("Ground.Main.TButton", "main")):
        button(name, f"GroundSkin.{skin}")
    button("Foot.TButton", "FootSkin.button")
    layout("Link.TButton", [("Button.padding", {"sticky": "nswe", "children": [("Button.label", {"sticky": "nswe"})]})])
    for name in ("Card", "Foot", "Track"):
        layout(f"{name}.TFrame", [(f"Skin.{name.lower()}", {"sticky": "nswe"})])
        style.configure(f"{name}.TFrame", background=colors["page" if name == "Track" else "window"])
    label("NavOn.TLabel", "TrackSkin.page_on")
    for name, (ink, _) in PILLS.items():
        for on in ON[f"tag_{name}"]:
            tag = f"{on}.{name}.Tag.TLabel" if on else f"{name}.Tag.TLabel"
            label(tag, f"{on}Skin.tag_{name}")
            style.configure(tag, padding=(8, 2), foreground=colors[ink], background=colors[GROUNDS[on]])
    layout("TEntry", [("Skin.field", {"sticky": "nswe", "children": [("Entry.padding", {
        "sticky": "nswe", "children": [("Entry.textarea", {"sticky": "nswe"})]})]})])
    layout("TCombobox", [("Skin.field", {"sticky": "nswe", "children": [
        ("Skin.arrow", {"side": "right", "sticky": ""}),
        ("Combobox.padding", {"expand": "1", "sticky": "nswe", "children": [("Combobox.textarea", {"sticky": "nswe"})]})]})])
    layout("TNotebook.Tab", [("Skin.tab", {"sticky": "swe"}), ("Notebook.padding", {
        "sticky": "nswe", "children": [("Notebook.label", {"sticky": ""})]})])
    layout("Treeview.Heading", [("Skin.head", {"sticky": "nswe"}), ("Treeheading.padding", {
        "sticky": "nswe", "children": [("Treeheading.image", {"side": "right", "sticky": ""}),
                                       ("Treeheading.text", {"sticky": "we"})]})])
    layout("Treeview.Row", [("Treeitem.row", {"sticky": "nswe"}), ("Skin.row", {"sticky": "swe"})])
    layout("Horizontal.TProgressbar", [("GroundSkin.trough", {"sticky": "we", "children": [
        ("Skin.pbar", {"side": "left", "sticky": "ns"})]})])
    for way, side in (("Vertical", "ns"), ("Horizontal", "ew")):
        layout(f"{way}.TScrollbar", [(f"{way}.Scrollbar.trough", {"sticky": side, "children": [
            ("Skin.thumb", {"expand": "1", "sticky": "nswe"})]})])


def draw_arrow(root, style, color: str) -> None:
    """The small arrow at the right of a list of choices, with the space around it."""
    import tkinter as tk

    n, w, h = px(22), px(8), px(4)
    x0, y0, ink = (n - w) / 2 - px(1), (n - h) / 2, _rgb(color)

    def pixel(x, y):
        hit = sum(0 <= y + b - y0 <= h and abs(x + a - x0 - w / 2) <= (h - (y + b - y0)) * w / 2 / h
                  for a in (1 / 6, 0.5, 5 / 6) for b in (1 / 6, 0.5, 5 / 6))
        return ink + bytes([round(hit * 255 / 9)])
    data = _png([b"".join(pixel(x, y) for x in range(n)) for y in range(n)], 6)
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
        self.shown: dict = {}       # label -> what it shows and where
        for name in ("insert", "delete", "item", "set", "move", "selection_set", "see"):
            setattr(tree, name, self.after(getattr(tree, name)))
        tree.bind("<<ThemeChanged>>", lambda e: (self.shown.clear(), self.later()), add="+")
        for event in ("<Configure>", "<<TreeviewSelect>>", "<B1-Motion>", "<ButtonRelease-1>", "<Map>"):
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
                now = (text, f"{ground}{kind}.Tag.TLabel", cell)
                before = self.shown.get(label)
                if now == before:       # drawing it again takes time
                    continue
                self.shown[label] = now
                if before is None or now[:2] != before[:2]:
                    label.configure(text=text, style=now[1])
                x, top, w, h = cell
                tall = min(label.winfo_reqheight(), h - 2)
                label.place(x=x + px(2), y=top + (h - tall) // 2, height=tall,
                            width=min(label.winfo_reqwidth(), max(1, w - px(4))))
        for label in self.labels[used:]:
            if self.shown.pop(label, None):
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
