"""采食头数, 体重中位数 and 采食量汇总 under 监控结果: for each day of the monitor how many pigs ate at
each station and what they weigh, and the feed of each house and of the whole farm.

numbers() takes them from what the monitor found; Heads, Weights and Feed draw them."""

from __future__ import annotations

from . import theme, weights
from .statspage import DayCells

LOW, HIGH = 12, 15          # so many pigs at a station are right
NOT_IN_TEST = -1            # as the number of pigs: the station was not in test on that day
STATES = {"ok": ("day_empty", f"正常 {LOW}~{HIGH}"), "low": ("day_part", f"偏少 <{LOW}"),
          "high": ("day_late", f"偏多 >{HIGH}"), "zero": ("day_fail", "没有猪采食"), "miss": ("day_none", "缺数据")}
INK = {"ok": "text", "low": "#1F2321", "high": "#FFFFFF", "zero": "#FFFFFF", "miss": "muted"}
WORDS = {"ok": "正常", "low": "偏少", "high": "偏多", "zero": "没有猪采食", "miss": "缺数据"}
ABOUT = "采食头数 = 当天读到耳标的猪数，同一头猪只算一次。日均采食量 = 读到耳标的采食 ÷ 采食头数（每头每天）。总量含没读到耳标的采食。"


ABOUT_WEIGHTS = "每头猪先取当天的体重中位数，再取全站的中位数。异常体重已处理，没读到耳标的不算。点一格看详情。"
SHADES = 8                  # steps from light to heavy: colours that mean nothing elsewhere


def state(pigs: int | None) -> str:
    """The colour of a station's day; "" when it was not in test."""
    if pigs is None:
        return "miss"
    if pigs == NOT_IN_TEST:
        return ""
    return "zero" if pigs == 0 else "low" if pigs < LOW else "high" if pigs > HIGH else "ok"


def numbers(monitor, not_downloaded=None) -> dict:
    """{"days": the latest first, "houses": [{"name", "stations", "days"}], "farm": days}. The days
    of a station are [pigs, kg, kg per pig], those of a house and of the farm [stations with
    data, stations in test, pigs, kg, kg per pig], or None when no station was in test. pigs is None
    when the file of the day is missing: not_downloaded(station, day), as for run_zh().
    A station also has "weights": for each day None or a list of weights.medians()."""
    from tidypptsdm._monitor import _house_of

    stations, visits = monitor.stations, monitor.visits
    dates = sorted(stations["date"].unique(), reverse=True)
    days = [str(d)[:10] for d in dates]
    at = {day: i for i, day in enumerate(days)}
    house_of = lambda names: _house_of(names, monitor.settings["house_width"], monitor.settings["station_width"])  # noqa: E731

    cells: dict[str, list] = {}
    for name, day, n, seen, kg, each in stations[["location", "date", "n_pigs", "n_visits", "feed_kg",
                                                  "feed_per_pig_kg"]].itertuples(index=False):
        day = str(day)[:10]
        row = cells.setdefault(str(name), [[NOT_IN_TEST, 0, None] for _ in days])
        gone = not seen and not_downloaded is not None and not_downloaded(str(name), day)
        row[at[day]] = [None, None, None] if gone else [int(n), round(float(kg), 3), _number(each)]

    kilos = weights.medians(visits, monitor.settings["iqr_k"])
    names = stations["location"].drop_duplicates()
    houses: dict[str, list[str]] = {}
    for name, house in zip(names, house_of(names)):
        houses.setdefault(str(house), []).append(str(name))

    known = visits[visits["location"].isin(names)]
    known = known.assign(house=house_of(known["location"]), pig=known["responder"].where(known["identified"]),
                         read=known["feed_intake"].where(known["identified"], 0.0))

    def totals(group, members: list[str]) -> list:
        by = group.groupby("date")
        pigs, feed, read = by["pig"].nunique(), by["feed_intake"].sum() / 1000, by["read"].sum() / 1000
        out = []
        for i, day in enumerate(dates):
            there = [cells[name][i][0] for name in members if cells[name][i][0] != NOT_IN_TEST]
            n = int(pigs.get(day, 0))
            out.append([len(there) - there.count(None), len(there), n, round(float(feed.get(day, 0.0)), 3),
                        round(float(read.get(day, 0.0)) / n, 3) if n else None] if there else None)
        return out

    return {"days": days, "farm": totals(known, list(cells)), "houses": [
        {"name": house, "days": totals(known[known["house"] == house], members),
         "stations": [{"name": name, "days": cells[name], "weights": [
             None if cell[0] == NOT_IN_TEST else kilos.get((name, day)) for day, cell in zip(days, cells[name])]}
                      for name in members]} for house, members in houses.items()]}


def _number(value) -> float | None:
    return None if value is None or value != value else round(float(value), 3)


def house_name(name: str) -> str:
    return "没有栋号" if name == "-" else f"{name} 栋"


class Board(DayCells):
    """A drawing that is larger than its place: it scrolls, and is drawn only while it is shown."""

    HEIGHT = 60         # at least

    def __init__(self, parent, on_pick=None):
        self.found: dict | None = None
        self.count = 7                          # so many days
        self.drawn: tuple | None = None
        super().__init__(parent, on_pick)
        self.canvas.bind("<MouseWheel>", lambda e: self.wheel(-1 if e.delta > 0 else 1))
        self.canvas.bind("<Button-4>", lambda e: self.wheel(-1))
        self.canvas.bind("<Button-5>", lambda e: self.wheel(1))
        self.canvas.unbind("<Leave>")

    def resize(self):
        super().resize()
        self.drawn = None       # its pictures are gone

    def click(self, event): pass

    def move(self, event): pass

    def wheel(self, way: int):
        if self.canvas.yview() != (0.0, 1.0):
            self.canvas.yview_scroll(3 * way, "units")

    @property
    def days(self) -> list[str]:
        return self.found["days"][:self.count] if self.found else []

    def show(self, found: dict | None, count: int) -> None:
        if (found, count) != (self.found, self.count):
            self.found, self.count, self.drawn = found, count, None
            self.canvas.yview_moveto(0)
            self.canvas.xview_moveto(0)
            self.draw()

    def draw(self):
        canvas = self.canvas
        if not canvas.winfo_ismapped() or canvas.winfo_width() < 2:
            return          # <Configure> or <Map> comes when it is shown
        now = id(self.found), self.count, canvas.winfo_width(), self.scale, theme.is_dark()
        if now == self.drawn:       # the page is only shown again, or it became higher
            self.fill()
            return
        self.drawn = now
        canvas.delete("all")
        width = canvas.winfo_width() / self.scale
        wide, tall = self.paint(width) if self.found else (width, 0)
        canvas.configure(scrollregion=(0, 0, max(wide, width) * self.scale, tall * self.scale),
                         yscrollincrement=round(11 * self.scale))
        self.fill()

    def fill(self) -> None:
        """Draw what came into sight."""

    def paint(self, width: float) -> tuple[float, float]:
        """Draw all; how wide and high it is."""
        raise NotImplementedError

    def box(self, x0, y0, x1, y1, color: str, **options):
        self.canvas.create_rectangle(*(round(n * self.scale) for n in (x0, y0, x1, y1)), fill=theme.C[color], width=0, **options)

    def rule(self, x0, y0, x1, y1, color: str = "border", **options):
        self.canvas.create_line(*(round(n * self.scale) for n in (x0, y0, x1, y1)), fill=theme.C[color],
                                width=max(1, round(self.scale)), **options)


def mix(a: str, b: str, share: float) -> str:
    """The colour between a and b."""
    parts = ((int(a[i:i + 2], 16), int(b[i:i + 2], 16)) for i in (1, 3, 5))
    return "#" + "".join(f"{round(x + (y - x) * share):02X}" for x, y in parts)


class Heat(Board):
    """A block for each house, with a column for each station and a row for each day. With 75 days
    there are thousands of cells, so a row is drawn when it comes into sight."""

    ACROSS, LEFT, ROW = 24, 52, 21         # stations side by side; a house with more has two blocks

    def __init__(self, parent, on_pick):
        super().__init__(parent, on_pick)
        self.chosen: tuple[str, str] | None = None           # station, day
        self.blocks: list[tuple[float, list[dict]]] = []     # where the cells begin, and their stations
        self.ready: set[tuple[int, int]] = set()             # block and day of the rows that are drawn
        self.step_x = 1.0
        self.canvas.bind("<Map>", lambda e: self.draw())
        self.canvas.configure(cursor="hand2")

    def show(self, found, count):
        if found != self.found:
            self.chosen = None
        super().show(found, count)

    def paint(self, width):
        y, days = 4.0, self.days
        self.blocks, self.ready = [], set()
        self.step_x = step = (width - self.LEFT - 4) / self.ACROSS
        for house in self.found["houses"]:
            stations = house["stations"]
            heading = self.text(0, y + 11, house_name(house["name"]), "title")
            self.text(max(self.LEFT, self.canvas.bbox(heading)[2] / self.scale + 12), y + 11,
                      f"{len(stations)} 台　{days[0][5:]}：{self.heading(stations)}", color="muted")
            y += 24
            for first in range(0, len(stations), self.ACROSS):
                part = stations[first:first + self.ACROSS]
                for i, station in enumerate(part):
                    name = station["name"]
                    self.text(self.LEFT + (i + 0.5) * step, y + 8, name if len(name) < 7 else "…" + name[-5:],
                              "small", "muted", "center")
                y += 18
                self.blocks.append((y, part))
                y += self.ROW * len(days) + 12
        return width, y

    def scroll(self, bar) -> None:
        def moved(first, last):
            bar.set(first, last)
            self.fill()
        self.canvas.configure(yscrollcommand=moved)

    def fill(self):
        top = self.canvas.canvasy(0) / self.scale
        bottom = top + self.canvas.winfo_height() / self.scale
        for block, (start, _) in enumerate(self.blocks):
            first = max(0, int((top - start) // self.ROW))
            for j in range(first, min(len(self.days), int((bottom - start) // self.ROW) + 1)):
                if (block, j) not in self.ready:
                    self.row(block, j)

    def row(self, block: int, j: int) -> None:
        """Draw a row, again if it is there."""
        tag = f"row{block}-{j}"
        if (block, j) in self.ready:
            self.canvas.delete(tag)
        self.ready.add((block, j))
        (start, part), day = self.blocks[block], self.days[j]
        y = start + self.ROW * j
        self.text(0, y + self.ROW / 2, day[5:], "text" if j else "bold", "label" if j else "text", tags=tag)
        for i, station in enumerate(part):
            self.cell(station, j, day, self.LEFT + i * self.step_x, y, self.step_x, tag)

    def choose(self, chosen: tuple[str, str] | None) -> None:
        """Mark another cell; only the rows of the old and the new one are drawn again."""
        old, self.chosen = self.chosen, chosen
        for block, (_, part) in enumerate(self.blocks):
            names = {station["name"] for station in part}
            for j in {self.days.index(day) for name, day in filter(None, (old, chosen)) if name in names and day in self.days}:
                if (block, j) in self.ready:
                    self.row(block, j)

    def heading(self, stations: list[dict]) -> str:
        """The latest day of a house in words."""
        raise NotImplementedError

    def look(self, station: dict, j: int) -> tuple[str, str, str, str] | None:
        """The colour, text, colour of the text and font of a station's day; None: nothing there."""
        raise NotImplementedError

    def cell(self, station: dict, j: int, day: str, x: float, y: float, step: float, tag: str):
        look = self.look(station, j)
        if not look:
            return
        fill, text, ink, font = look
        if self.chosen == (station["name"], day):
            self.pill(x - 0.5, y - 1, x + step + 0.5, y + self.ROW + 1, "text", 5, tag)
        self.pill(x + 1, y + 1, x + step - 1, y + self.ROW - 1, fill, 3, tag)
        self.canvas.create_text((x + step / 2) * self.scale, (y + self.ROW / 2) * self.scale, text=text,
                                fill=theme.C.get(ink, ink), font=self.fonts[font], tags=tag)

    def pill(self, x0, y0, x1, y1, color: str, radius: float = 4, tag: str = ""):
        """As above, also in a colour that is not one of theme.C, and with a tag."""
        w, h = (max(1, round(b * self.scale) - round(a * self.scale)) for a, b in ((x0, x1), (y0, y1)))
        key = w, h, radius, theme.C.get(color, color), theme.C["page"]
        if key not in self.images:
            self.images[key] = theme.rounded(self.canvas, w, h, radius * self.scale, *key[3:])
        self.canvas.create_image(round(x0 * self.scale), round(y0 * self.scale), image=self.images[key], anchor="nw", tags=tag)

    def cell_at(self, event):
        """The station and the number of the day under the mouse."""
        x, y = event.x / self.scale - self.LEFT, self.canvas.canvasy(event.y) / self.scale
        for top, part in self.blocks:
            i, j = int(x // self.step_x), int((y - top) // self.ROW)
            if 0 <= j < len(self.days) and 0 <= i < len(part):
                return (part[i], j) if self.look(part[i], j) else None
        return None

    def click(self, event):
        cell = self.cell_at(event)
        chosen = (cell[0]["name"], self.days[cell[1]]) if cell else None
        self.choose(None if chosen == self.chosen else chosen)
        self.on_pick()

    def chosen_cell(self) -> tuple[str, dict, int] | None:
        """The chosen cell: how to call it, its station and the number of its day."""
        if not self.chosen or not self.found:
            return None
        name, day = self.chosen
        station = next(s for house in self.found["houses"] for s in house["stations"] if s["name"] == name)
        return f"测定站 {name}，{day[5:]}：", station, self.found["days"].index(day)


class Heads(Heat):
    """采食头数."""

    def heading(self, stations):
        now = [state(s["days"][0][0]) for s in stations]
        return "，".join(f"{word} {now.count(key)} 台" for key, word in WORDS.items() if now.count(key)) or "不在测定期"

    def look(self, station, j):
        pigs = station["days"][j][0]
        kind = state(pigs)
        return (STATES[kind][0], "缺" if pigs is None else str(pigs), INK[kind],
                "text" if kind in ("ok", "miss") else "bold") if kind else None

    def words(self) -> str:
        """The chosen cell in words."""
        if not (picked := self.chosen_cell()):
            return ""
        who, station, j = picked
        pigs, kg, each = station["days"][j]
        kind = state(pigs)
        if kind == "miss":
            return who + "这一天的数据没有下载到。"
        if kind == "zero":
            return who + "没有猪采食" + (f"；没读到耳标的采食 {kg:.1f} kg。" if kg else "。")
        usual = "" if kind == "ok" else f"（正常 {LOW}~{HIGH} 头）"
        return f"{who}{pigs} 头采食，{WORDS[kind]}{usual}；采食总量 {kg:.1f} kg，日均采食量 {each:.2f} kg/头。"


class Weights(Heat):
    """体重中位数: the darker (in the dark look: the brighter) the heavier, from the lightest to the
    heaviest of the days that are shown. It is no judgement, so it has no colour of an alert."""

    LIGHT, DARK = ("#F0EDF9", "#5A459F"), ("#2F2B45", "#B9ACF2")

    def range(self) -> tuple[float, float] | None:
        """The lightest and the heaviest median that is shown."""
        shown = [w[0] for house in (self.found or {"houses": []})["houses"] for s in house["stations"]
                 for w in s.get("weights", [])[:self.count] if w and w[0] is not None]
        return (min(shown), max(shown)) if shown else None

    def shade(self, step: int) -> str:
        return mix(*(self.DARK if theme.is_dark() else self.LIGHT), step / (SHADES - 1))

    def paint(self, width):
        self.ends = self.range()
        return super().paint(width)

    def heading(self, stations):
        now = [w[0] for s in stations if (w := s["weights"][0]) and w[0] is not None]
        return f"各站 {min(now):.1f}~{max(now):.1f} kg" if now else "没有体重"

    def look(self, station, j):
        pigs, found = station["days"][j][0], station["weights"][j]
        if pigs == NOT_IN_TEST:
            return None
        if not found or found[0] is None:
            return "day_none", "缺" if pigs is None else "异常" if found else "–", "muted", "small"
        low, high = self.ends
        share = (found[0] - low) / (high - low) if high > low else 0.5
        step = min(SHADES - 1, int(share * SHADES))
        dark = theme.is_dark()
        return self.shade(step), f"{found[0]:.1f}", ("#1F2321" if step < 4 else "#FFFFFF") if not dark else (
            "#E6E9EC" if step < 4 else "#15181A"), "text"

    def words(self) -> str:
        """The chosen cell in words."""
        if not (picked := self.chosen_cell()):
            return ""
        who, station, j = picked
        found = station["weights"][j]
        if not found:
            return who + ("这一天的数据没有下载到。" if station["days"][j][0] is None else "没有体重记录。")
        kg, pigs, weighed, wrong, replaced = found
        if kg is None:
            return f"{who}{pigs} 头猪中有 {replaced} 头的体重和前后几天差 15% 以上，不显示中位数。请检查体重秤。"
        return (f"{who}体重中位数 {kg:.1f} kg（{pigs} 头猪）；称重 {weighed} 次，剔除异常 {wrong} 次"
                + (f"，其中 {replaced} 头猪全天异常，用它前后几天的体重代替。" if replaced else "。"))


class Feed(Board):
    """采食量汇总: a row for each day; the farm and then each house side by side. The titles and
    the days stay in sight."""

    LEFT, HEAD, ROW, LEAST = 58, 62, 25, 63

    def __init__(self, parent):
        super().__init__(parent)
        self.canvas.bind("<Map>", lambda e: self.draw())
        self.moved = [0.0, 0.0]
        self.bars: tuple = ()

    def scroll(self, across, down) -> None:
        """The two scrollbars; the one across is only there when it is needed."""
        self.bars = across, down
        self.canvas.configure(xscrollcommand=lambda a, b: self.scrolled(across, a, b),
                              yscrollcommand=lambda a, b: self.scrolled(down, a, b))
        across.configure(command=self.canvas.xview)
        down.configure(command=self.canvas.yview)

    def scrolled(self, bar, first, last):
        bar.set(first, last)
        if bar is self.bars[0]:
            if float(first) <= 0 and float(last) >= 1:
                bar.pack_forget()
            elif not bar.winfo_manager():
                bar.pack(side="bottom", fill="x", before=self.canvas)
        self.hold()

    def hold(self):
        x, y = self.canvas.canvasx(0), self.canvas.canvasy(0)
        dx, dy = x - self.moved[0], y - self.moved[1]
        self.moved = [x, y]
        if dy:
            self.canvas.move("head", 0, dy)
        if dx:
            self.canvas.move("side", dx, 0)

    def paint(self, width):
        self.moved = [0.0, 0.0]
        canvas, days, left, head = self.canvas, self.days, self.LEFT, self.HEAD
        groups = [("全场", self.found["farm"], True), *((house_name(h["name"]), h["days"], False) for h in self.found["houses"])]
        one = max(self.LEAST, (width - left - 4) / (3 * len(groups) + 1))
        wide, bottom = left + one * (3 * len(groups) + 1) + 4, head + self.ROW * len(days)
        middle = lambda x, i: x + (i + 0.5) * one  # noqa: E731
        self.box(left, 2, left + 4 * one, bottom, "head")
        for j in range(len(days)):
            self.rule(0, head + self.ROW * j, wide - 4, head + self.ROW * j)
        starts, x = [], left
        for name, rows, farm in groups:
            starts.append(x)
            cells = [[] for _ in range(3 + farm)]
            for j, row in enumerate(rows[:len(days)]):
                font = "text" if j else "bold"
                if row is None:
                    continue
                have, due, pigs, kg, each = row
                values = [f"{kg:,.1f}", f"{pigs:,}", "–" if each is None else f"{each:.2f}"] if have else ["–"] * 3
                if farm:
                    cells[0].append((j, f"{have}/{due}", font if have == due else "bold", "text" if have == due else "warn"))
                for i, value in enumerate(values, farm):
                    cells[i].append((j, value, font, "text"))
            for i, column in enumerate(cells):
                # The widest number stands in the middle, below the title; the others end where it ends.
                most = max((int(canvas.tk.call("font", "measure", self.fonts[font], value)) for _, value, font, _ in column if value != "–"), default=0)
                for j, value, font, ink in column:
                    at, anchor = (middle(x, i), "center") if value == "–" else (middle(x, i) + most / 2 / self.scale, "e")
                    self.text(at, head + self.ROW * (j + 0.5), value, font, ink, anchor)
            x += one * (3 + farm)
        # what stays when it is scrolled, over the rest
        self.box(0, 0, wide, head, "page", tags="head")
        self.box(left, 2, left + 4 * one, head, "head", tags="head")
        titles = (("采食总量", "kg"), ("采食头数", "头"), ("日均采食量", "kg/头"))
        for (name, _, farm), x in zip(groups, starts):
            columns = (("测定站", "台"), *titles) if farm else titles
            self.text(x + one * len(columns) / 2, 14, name, "title", anchor="center", tags="head")
            self.rule(x + 8, 27, x + one * len(columns) - 8, 27, "line", tags="head")
            for i, (title, unit) in enumerate(columns):
                self.text(middle(x, i), 38, title, "small", "label", "center", tags="head")
                self.text(middle(x, i), 52, unit, "small", "muted", "center", tags="head")
            if x > left:
                self.rule(x, 4, x, bottom)
        self.rule(0, head, wide - 4, head, tags="head")
        self.box(0, head + 1, left - 2, bottom, "page", tags="side")
        for j, day in enumerate(days):
            self.rule(0, head + self.ROW * j, left - 2, head + self.ROW * j, tags="side")
            self.text(0, head + self.ROW * (j + 0.5), day[5:], "text" if j else "bold", tags="side")
        canvas.tag_raise("head")
        self.box(0, 0, left - 2, head, "page", tags=("head", "side"))
        canvas.after_idle(self.hold)
        return wide, bottom + 4


class Days:
    """The buttons 警报 / 采食头数 / 体重中位数 / 采食量汇总 under 监控结果, and the last three pages.
    detail: the line below, which says what is chosen."""

    PAGES = ("警报", "采食头数", "体重中位数", "采食量汇总")
    LEGEND = 11

    def __init__(self, app, bar, place, alerts, explain):
        """bar: the row of the buttons; place: the frame of the pages; alerts: the frame with the alerts."""
        tk, ttk = app.tk, app.ttk
        self.explain, self.page, self.count = explain, self.PAGES[0], 7
        self.found: dict | None = None
        self.buttons = {}
        for name in self.PAGES:
            self.buttons[name] = ttk.Button(bar, text=name, command=lambda n=name: self.choose(n))
            self.buttons[name].pack(side="left", padx=(0, 6))
        self.ranges = ttk.Frame(bar)
        self.range_line = tk.Frame(self.ranges, bg=theme.C["strip_line"], width=1)
        self.range_line.pack(side="left", fill="y", padx=8, pady=5)
        self.range_buttons = {}
        for days in (7, 14, 0):
            self.range_buttons[days] = ttk.Button(self.ranges, command=lambda d=days: self.set_days(d))
        self.place = ttk.Frame(place)
        self.heads, self.weights = Heads(self._frame(), self.explain), Weights(self._frame(), self.explain)
        self.feed = Feed(self._frame())
        self.boards = dict(zip(self.PAGES[1:], (self.heads, self.weights, self.feed)))
        for board in self.boards.values():
            frame = board.canvas.master
            down = ttk.Scrollbar(frame, command=board.canvas.yview)
            down.pack(side="right", fill="y", padx=(0, 3), pady=2)
            board.canvas.pack(fill="both", expand=True, padx=(16, 4))
            if board is not self.feed:
                board.scroll(down)
            else:
                board.scroll(ttk.Scrollbar(frame, orient="horizontal"), down)
        self.frames = {self.PAGES[0]: alerts, **{name: board.canvas.master for name, board in self.boards.items()}}
        self.none = ttk.Label(place, style="Muted.TLabel", text="")
        self.legend = tk.Canvas(bar, bg=theme.C["page"], highlightthickness=0, width=10, height=22)
        self.choose(self.page)

    def _frame(self):
        from tkinter import ttk

        return ttk.Frame(self.place)

    def choose(self, page: str) -> None:
        self.page = page
        self.draw()
        self.explain()

    def set_days(self, days: int) -> None:
        self.count = days
        self.draw()

    def show(self, summary: dict | None) -> None:
        """summary: as results.of_run() made it; one of before 0.3.20 has no daily numbers, one of
        before 0.3.22 no weights."""
        self.found = summary.get("daily") if summary else None
        self.buttons["警报"].configure(text=f"警报 {len(summary['rows'])}" if summary else "警报")
        self.none.configure(text="再运行一次监控，这里就会显示每天的数字。" if summary else "运行监控后，这里显示每天的数字。")
        self.draw()

    def has(self, page: str) -> bool:
        """Whether there is something to show."""
        if not self.found or not self.found["days"]:
            return False
        return page != "体重中位数" or all("weights" in s for house in self.found["houses"] for s in house["stations"])

    def draw(self) -> None:
        style = lambda on: "SmallOn.TButton" if on else "Small.TButton"  # noqa: E731
        for name, button in self.buttons.items():
            button.configure(style=style(name == self.page))
        alerts = self.page == self.PAGES[0]
        for frame in (*self.frames.values(), self.place, self.ranges, self.legend):
            frame.pack_forget()
        self.none.place_forget()
        if alerts:
            self.frames[self.page].pack(fill="both", expand=True)
            return
        self.place.pack(fill="both", expand=True)
        if not self.has(self.page):
            self.none.place(relx=0.5, rely=0.4, anchor="center")
            return
        total = len(self.found["days"])
        offered = [d for d in (7, 14) if d < total]
        now = self.count if self.count in offered else 0
        for days, button in self.range_buttons.items():
            button.pack_forget()
            if offered and days in (*offered, 0):
                button.configure(text=f"近{days}天" if days else f"全部 {total} 天", style=style(days == now))
                button.pack(side="left", padx=(0, 6))
        if offered:
            self.ranges.pack(side="left", fill="y")
        self.frames[self.page].pack(fill="both", expand=True)
        board = self.boards[self.page]
        board.show(self.found, now or total)
        board.draw()        # nothing to do, unless the look or the zoom changed
        if board is not self.feed:
            self.draw_legend()
            self.legend.pack(side="right")

    def draw_legend(self) -> None:
        canvas, size = self.legend, self.heads.scale
        canvas.delete("all")
        canvas.images = []          # Tk does not keep them
        x = (self.legend_weights if self.page == "体重中位数" else self.legend_heads)(size)
        canvas.configure(width=round(x), height=round(22 * size))

    def _word(self, x: float, size: float, text: str) -> float:
        item = self.legend.create_text(x, 11 * size, text=text, anchor="w", font=self.heads.fonts["small"], fill=theme.C["label"])
        return self.legend.bbox(item)[2]

    def legend_heads(self, size: float) -> float:
        canvas, x, n = self.legend, 0.0, round(self.LEGEND * size)
        for color, text in STATES.values():
            canvas.images.append(theme.rounded(canvas, n, n, 3 * size, theme.C[color], theme.C["page"]))
            canvas.create_image(round(x), round(11 * size), image=canvas.images[-1], anchor="w")
            x = self._word(x + 15 * size, size, text) + 12 * size
        return x - 10 * size

    def legend_weights(self, size: float) -> float:
        ends = self.weights.range()
        if not ends:
            return 1
        x = self._word(0, size, f"轻 {ends[0]:.1f}") + 8 * size
        for step in range(SHADES):
            self.legend.create_rectangle(round(x), round(5 * size), round(x + 14 * size), round(17 * size), width=0,
                                         fill=self.weights.shade(step))
            x += 14 * size
        return self._word(x + 8 * size, size, f"{ends[1]:.1f} kg 重") + 2 * size

    def resize(self) -> None:
        """After a zoom."""
        for board in self.boards.values():
            board.resize()
        self.place.update_idletasks()
        self.draw()

    def words(self) -> str | None:
        """The line below; None: the page 警报 has its own."""
        if self.page == self.PAGES[0]:
            return None
        if not self.has(self.page):
            return ""
        if self.page == "采食量汇总":
            return ABOUT
        return self.boards[self.page].words() or (
            ABOUT_WEIGHTS if self.page == "体重中位数" else "点一格，看这台测定站当天的采食总量和日均采食量。")

    def picked(self) -> bool:
        """Whether words() is about a cell."""
        board = self.boards.get(self.page)
        return isinstance(board, Heat) and bool(board.chosen)
