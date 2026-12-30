"""采食头数 and 采食量汇总 under 监控结果: for each day of the monitor how many pigs ate at each
station, and the feed of each house and of the whole farm.

numbers() takes them from what the monitor found; Heads and Feed draw them."""

from __future__ import annotations

from . import theme
from .statspage import DayCells

LOW, HIGH = 12, 15          # so many pigs at a station are right
NOT_IN_TEST = -1            # as the number of pigs: the station was not in test on that day
STATES = {"ok": ("day_empty", f"正常 {LOW}~{HIGH} 头"), "low": ("day_part", f"偏少 <{LOW} 头"),
          "high": ("day_late", f"偏多 >{HIGH} 头"), "zero": ("day_fail", "没有猪采食"), "miss": ("day_none", "缺数据")}
INK = {"ok": "text", "low": "#1F2321", "high": "#FFFFFF", "zero": "#FFFFFF", "miss": "muted"}
WORDS = {"ok": "正常", "low": "偏少", "high": "偏多", "zero": "没有猪采食", "miss": "缺数据"}
ABOUT = "采食头数 = 当天读到耳标的猪数，同一头猪只算一次。日均采食量 = 读到耳标的采食 ÷ 采食头数（每头每天）。总量含没读到耳标的采食。"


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
    when the file of the day is missing: not_downloaded(station, day), as for run_zh()."""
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
         "stations": [{"name": name, "days": cells[name]} for name in members]} for house, members in houses.items()]}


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
            self.found, self.count = found, count
            self.canvas.yview_moveto(0)
            self.canvas.xview_moveto(0)
            self.draw()

    def draw(self):
        canvas = self.canvas
        if not canvas.winfo_ismapped() or canvas.winfo_width() < 2:
            return          # <Configure> or <Map> comes when it is shown
        canvas.delete("all")
        width = canvas.winfo_width() / self.scale
        wide, tall = self.paint(width) if self.found else (width, 0)
        canvas.configure(scrollregion=(0, 0, max(wide, width) * self.scale, tall * self.scale),
                         yscrollincrement=round(11 * self.scale))

    def paint(self, width: float) -> tuple[float, float]:
        """Draw all; how wide and high it is."""
        raise NotImplementedError

    def box(self, x0, y0, x1, y1, color: str, **options):
        self.canvas.create_rectangle(*(round(n * self.scale) for n in (x0, y0, x1, y1)), fill=theme.C[color], width=0, **options)

    def rule(self, x0, y0, x1, y1, color: str = "border", **options):
        self.canvas.create_line(*(round(n * self.scale) for n in (x0, y0, x1, y1)), fill=theme.C[color],
                                width=max(1, round(self.scale)), **options)


class Heads(Board):
    """采食头数: a block for each house, with a column for each station and a row for each day."""

    ACROSS, LEFT, ROW = 24, 52, 21         # stations side by side; a house with more has two blocks

    def __init__(self, parent, on_pick):
        super().__init__(parent, on_pick)
        self.chosen: tuple[str, str] | None = None           # station, day
        self.blocks: list[tuple[float, list[dict]]] = []     # where the cells begin, and their stations
        self.step_x = 1.0
        self.canvas.bind("<Map>", lambda e: self.draw())
        self.canvas.configure(cursor="hand2")

    def show(self, found, count):
        if found != self.found:
            self.chosen = None
        super().show(found, count)

    def paint(self, width):
        y, days = 4.0, self.days
        self.blocks = []
        self.step_x = step = (width - self.LEFT - 4) / self.ACROSS
        for house in self.found["houses"]:
            stations = house["stations"]
            now = [state(s["days"][0][0]) for s in stations]
            heading = self.text(0, y + 11, house_name(house["name"]), "title")
            self.text(max(self.LEFT, self.canvas.bbox(heading)[2] / self.scale + 12), y + 11,
                      f"{len(stations)} 台　{days[0][5:]}：" + ("，".join(
                          f"{word} {now.count(key)} 台" for key, word in WORDS.items() if now.count(key)) or "不在测定期"),
                      color="muted")
            y += 24
            for first in range(0, len(stations), self.ACROSS):
                part = stations[first:first + self.ACROSS]
                for i, station in enumerate(part):
                    name = station["name"]
                    self.text(self.LEFT + (i + 0.5) * step, y + 8, name if len(name) < 7 else "…" + name[-5:],
                              "small", "muted", "center")
                y += 18
                self.blocks.append((y, part))
                for j, day in enumerate(days):
                    self.text(0, y + self.ROW / 2, day[5:], "text" if j else "bold", "label" if j else "text")
                    for i, station in enumerate(part):
                        self.cell(station, j, day, self.LEFT + i * step, y, step)
                    y += self.ROW
                y += 12
        return width, y

    def cell(self, station: dict, j: int, day: str, x: float, y: float, step: float):
        pigs = station["days"][j][0]
        kind = state(pigs)
        if not kind:
            return
        if self.chosen == (station["name"], day):
            self.pill(x - 0.5, y - 1, x + step + 0.5, y + self.ROW + 1, "text", 5)
        self.pill(x + 1, y + 1, x + step - 1, y + self.ROW - 1, STATES[kind][0], 3)
        self.canvas.create_text((x + step / 2) * self.scale, (y + self.ROW / 2) * self.scale,
                                text="缺" if pigs is None else pigs, fill=theme.C.get(INK[kind], INK[kind]),
                                font=self.fonts["text" if kind in ("ok", "miss") else "bold"])

    def cell_at(self, event):
        """The station and the number of the day under the mouse."""
        x, y = event.x / self.scale - self.LEFT, self.canvas.canvasy(event.y) / self.scale
        for top, part in self.blocks:
            i, j = int(x // self.step_x), int((y - top) // self.ROW)
            if 0 <= j < len(self.days) and 0 <= i < len(part):
                return (part[i], j) if state(part[i]["days"][j][0]) else None
        return None

    def click(self, event):
        cell = self.cell_at(event)
        chosen = (cell[0]["name"], self.days[cell[1]]) if cell else None
        self.chosen = None if chosen == self.chosen else chosen
        self.draw()
        self.on_pick()

    def words(self) -> str:
        """The chosen cell in words."""
        if not self.chosen or not self.found:
            return ""
        name, day = self.chosen
        station = next(s for house in self.found["houses"] for s in house["stations"] if s["name"] == name)
        pigs, kg, each = station["days"][self.found["days"].index(day)]
        who, kind = f"测定站 {name}，{day[5:]}：", state(pigs)
        if kind == "miss":
            return who + "这一天的数据没有下载到。"
        if kind == "zero":
            return who + "没有猪采食" + (f"；没读到耳标的采食 {kg:.1f} kg。" if kg else "。")
        usual = "" if kind == "ok" else f"（正常 {LOW}~{HIGH} 头）"
        return f"{who}{pigs} 头采食，{WORDS[kind]}{usual}；采食总量 {kg:.1f} kg，日均采食量 {each:.2f} kg/头。"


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
        right = lambda x, i: x + (i + 1) * one - 9  # noqa: E731
        self.box(left, 2, left + 4 * one, bottom, "head")
        for j in range(len(days)):
            self.rule(0, head + self.ROW * j, wide - 4, head + self.ROW * j)
        starts, x = [], left
        for name, rows, farm in groups:
            starts.append(x)
            for j, row in enumerate(rows[:len(days)]):
                y, font = head + self.ROW * (j + 0.5), "text" if j else "bold"
                if row is None:
                    continue
                have, due, pigs, kg, each = row
                values = [f"{kg:,.1f}", f"{pigs:,}", "–" if each is None else f"{each:.2f}"] if have else ["–"] * 3
                if farm:
                    self.text(right(x, 0), y, f"{have}/{due}", font if have == due else "bold",
                              "text" if have == due else "warn", "e")
                for i, value in enumerate(values, farm):
                    self.text(right(x, i), y, value, font, anchor="e")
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
                self.text(right(x, i), 38, title, "small", "label", "e", tags="head")
                self.text(right(x, i), 52, unit, "small", "muted", "e", tags="head")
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
    """The buttons 警报 / 采食头数 / 采食量汇总 under 监控结果, and the last two pages.
    detail: the line below, which says what is chosen."""

    PAGES = ("警报", "采食头数", "采食量汇总")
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
        self.heads, self.feed = Heads(self._frame(), self.explain), Feed(self._frame())
        for board in (self.heads, self.feed):
            frame = board.canvas.master
            down = ttk.Scrollbar(frame, command=board.canvas.yview)
            down.pack(side="right", fill="y", padx=(0, 3), pady=2)
            board.canvas.pack(fill="both", expand=True, padx=(16, 4))
            if board is self.heads:
                board.canvas.configure(yscrollcommand=down.set)
            else:
                board.scroll(ttk.Scrollbar(frame, orient="horizontal"), down)
        self.frames = {self.PAGES[0]: alerts, self.PAGES[1]: self.heads.canvas.master, self.PAGES[2]: self.feed.canvas.master}
        self.none = ttk.Label(place, style="Muted.TLabel", text="再运行一次监控，这里就会显示每天的采食头数和采食量。")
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
        """summary: as results.of_run() made it; one of before 0.3.20 has no daily numbers."""
        self.found = summary.get("daily") if summary else None
        self.buttons["警报"].configure(text=f"警报 {len(summary['rows'])}" if summary else "警报")
        self.none.configure(text="再运行一次监控，这里就会显示每天的采食头数和采食量。" if summary else
                            "运行监控后，这里显示每天的采食头数和采食量。")
        self.draw()

    def draw(self, again: bool = False) -> None:
        """again: also when nothing changed, for another look or zoom."""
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
        if not self.found or not self.found["days"]:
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
        board = self.heads if self.page == self.PAGES[1] else self.feed
        board.show(self.found, now or total)
        if again:
            board.draw()
        if board is self.heads:
            self.draw_legend()
            self.legend.pack(side="right")

    def draw_legend(self) -> None:
        canvas, board = self.legend, self.heads
        canvas.delete("all")
        size, x = board.scale, 0.0
        canvas.images = []          # Tk does not keep them
        for color, text in STATES.values():
            n = round(self.LEGEND * size)
            canvas.images.append(theme.rounded(canvas, n, n, 3 * size, theme.C[color], theme.C["page"]))
            canvas.create_image(round(x), round(11 * size), image=canvas.images[-1], anchor="w")
            item = canvas.create_text(x + 15 * size, 11 * size, text=text, anchor="w", font=board.fonts["small"],
                                      fill=theme.C["label"])
            x = canvas.bbox(item)[2] + 12 * size
        canvas.configure(width=round(x - 10 * size), height=round(22 * size))

    def resize(self) -> None:
        """After a zoom."""
        for board in (self.heads, self.feed):
            board.resize()
        self.place.update_idletasks()
        self.draw(again=True)

    def words(self) -> str | None:
        """The line below; None: the page 警报 has its own."""
        if self.page == self.PAGES[0]:
            return None
        if not self.found:
            return ""
        return ABOUT if self.page == self.PAGES[2] else self.heads.words() or "点一格，看这台测定站当天的采食总量和日均采食量。"
