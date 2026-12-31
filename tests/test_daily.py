"""采食头数 and 采食量汇总: the pigs and the feed of each day."""

from types import SimpleNamespace

import pytest

from conftest import has_display

needs_window = pytest.mark.skipif(not has_display(), reason="no display")


def monitor(tests=None):
    """Three stations in two houses on two days. On the 2nd pig a eats at 101 and at 102, one visit
    has no tag, and 201 has no visit."""
    import pandas as pd
    from tidypptsdm._monitor import run_monitor

    rows = [("101", "a", 1), ("101", "b", 1), ("102", "c", 1), ("201", "d", 1),
            ("101", "a", 2), ("102", "a", 2), ("102", "c", 2), ("102", None, 2)]
    start = pd.to_datetime([f"2026-01-0{day} 08:{i:02d}" for i, (_, _, day) in enumerate(rows)])
    raw = pd.DataFrame({"location": [r[0] for r in rows], "responder": [r[1] for r in rows], "date": start.normalize(),
                        "identified": [r[1] is not None for r in rows], "feed_intake": 1000.0, "weight": 50000.0,
                        "duration": 60.0, "entry_time": start, "exit_time": start + pd.Timedelta(minutes=1)})
    from tidypptsdm import _monitor

    win = _monitor.Window(pd.Timestamp("2026-01-01"), pd.Timestamp("2026-01-02"), 2)
    if tests:
        _monitor._set_periods(win, _monitor._periods(tests, None))
    return SimpleNamespace(stations=_monitor._station_table(raw, win, 1.5), visits=_monitor._window_visits(raw, win),
                           houses=_monitor._house_table(raw, win, None, 2),
                           settings={"house_width": None, "station_width": 2, "iqr_k": 1.5, "end_date": win.end})


def test_the_numbers_of_stations_houses_and_the_farm():
    from tidyppt_station import daily

    mon = monitor()
    found = daily.numbers(mon)
    assert found["days"] == ["2026-01-02", "2026-01-01"]        # the latest first
    one, two = found["houses"]
    assert (one["name"], [s["name"] for s in one["stations"]], two["name"]) == ("1", ["101", "102"], "2")
    assert one["stations"][1]["days"][0] == [2, 3.0, 1.0]       # the visit without a tag is in the total only
    # a ate at two stations and is one pig; 4 kg in all, of which 3 kg by 2 pigs
    assert one["days"][0] == [2, 2, 2, 4.0, 1.5]
    assert found["farm"][0] == [3, 3, 2, 4.0, 1.5] and found["farm"][1] == [3, 3, 4, 4.0, 1.0]
    assert two["days"][0] == [1, 1, 0, 0.0, None]
    # as in the report and the tables of the monitor
    for house in found["houses"]:
        table = mon.houses[mon.houses["house"] == house["name"]].sort_values("date", ascending=False)
        assert [d[2] for d in house["days"]] == list(table["n_pigs"])
        assert [d[3] for d in house["days"]] == pytest.approx(list(table["feed_kg"]))
        assert [d[4] or 0 for d in house["days"]] == pytest.approx(list(table["feed_per_pig_kg"].fillna(0)))


def test_a_missing_file_is_not_a_station_without_pigs():
    from tidyppt_station import daily

    found = daily.numbers(monitor(), lambda station, day: True)
    assert found["houses"][1]["stations"][0]["days"] == [[None, None, None], [1, 1.0, 1.0]]
    assert found["houses"][1]["days"][0][:2] == [0, 1] and found["farm"][0][:2] == [2, 3]


def test_days_outside_the_test_are_blank():
    from tidyppt_station import daily

    found = daily.numbers(monitor({"201": ("2026-01-02", None)}))
    assert found["houses"][1]["stations"][0]["days"][1][0] == daily.NOT_IN_TEST
    assert found["houses"][1]["days"][1] is None and found["farm"][1][:3] == [2, 2, 3]


def test_twelve_to_fifteen_pigs_are_right():
    from tidyppt_station.daily import NOT_IN_TEST, state

    assert [state(n) for n in (None, NOT_IN_TEST, 0, 1, 11, 12, 15, 16)] == \
        ["miss", "", "zero", "low", "low", "ok", "ok", "high"]


def test_a_monitor_keeps_them(appdata):
    from test_easier import example, one_farm

    from tidyppt_station import cli, results

    one_farm(appdata)
    example(appdata)
    assert cli.main(["monitor", "--farm", "一场", "--log", "t"]) == 0
    found = results.load("一场")
    day = found["daily"]["farm"][found["daily"]["days"].index(found["day"])]
    assert (found["pigs"], found["feed"]) == (day[2], day[4]) and day[0] == day[1] == found["stations"]


def summary(houses=3, stations=24, days=75):
    names = [[f"{h}{i:02d}" for i in range(1, stations + 1)] for h in range(1, houses + 1)]
    kept = [f"2026-{12 - n // 28:02d}-{28 - n % 28:02d}" for n in range(days)]
    pigs = lambda i, n: None if (i, n) == (5, 0) else (0, 11, 12, 15, 16)[(i + n) % 5]  # noqa: E731
    total = [[len(sum(names, [])) - 1, len(sum(names, [])), 950, 2200.5, 2.31]] * days
    return {"at": "2026-12-30T01:25:00", "day": kept[0], "rows": [["严重", "新", "114", "1", "没有访问", "x"]], "stations": 72,
            "pigs": 950, "feed": 2.31, "report": "x", "folder": "x", "daily": {"days": kept, "farm": total, "houses": [
                {"name": str(h + 1), "days": total, "stations": [
                    {"name": name, "days": [[p, None if p is None else 2.4 * p, 2.3 if p else None]
                                            for p in (pigs(i, n) for n in range(days))],
                     "weights": [None if (i, n) == (5, 0) else [None if (i, n) == (6, 0) else 100.0 + i - n, 14, 150, 9, n % 2 or 8 * ((i, n) == (6, 0))]
                                 for n in range(days)]}
                    for i, name in enumerate(group)]} for h, group in enumerate(names)]}}


def words(board, tag="all"):
    canvas = board.canvas
    return [canvas.itemcget(i, "text") for i in canvas.find_withtag(tag) if canvas.type(i) == "text"]


@needs_window
def test_the_pages(appdata):
    from test_easier import one_farm, pages

    from tidyppt_station import gui, scale, theme

    one_farm(appdata)
    out = {}

    def look(app):
        try:
            app.tabs.select(gui.MONITOR)
            if app.monitor.settings_open:       # room for the results, also on a screen of 1024 x 768
                app.monitor.toggle_settings()
            view = app.monitor.results
            days, heads, feed = view.days, view.days.heads, view.days.feed
            old = summary()
            del old["daily"]
            view.show(old)          # of a version before
            days.choose("采食头数")
            pages(app)
            out["old"] = days.none.winfo_ismapped(), heads.canvas.winfo_ismapped()
            view.show(summary())
            pages(app)
            out["button"] = days.buttons["警报"].cget("text")
            out["ranges"] = [b.cget("text") for b in days.range_buttons.values() if b.winfo_ismapped()]
            out["heads"] = words(heads)
            # a click on 102 of the latest day: 11 pigs
            top = heads.blocks[0][0]
            at = lambda i: SimpleNamespace(x=(heads.LEFT + (i + 0.5) * heads.step_x) * heads.scale,  # noqa: E731
                                           y=(top + 5) * heads.scale)
            heads.click(at(1))
            out["low"] = str(view.detail.cget("text"))
            heads.click(at(5))
            out["miss"] = str(view.detail.cget("text"))
            days.set_days(14)
            days.choose("体重中位数")
            pages(app)
            heavy = days.weights
            out["about"] = str(view.detail.cget("text"))
            out["weights"], out["legend"] = words(heavy), [days.legend.itemcget(i, "text") for i in days.legend.find_all()
                                                           if days.legend.type(i) == "text"]
            for i, name in ((1, "w102"), (5, "w106"), (6, "w107")):
                heavy.click(at(i))
                out[name] = str(view.detail.cget("text"))
            days.choose("采食头数")
            days.set_days(0)
            app.set_zoom(1.25)
            app.look.set("dark")
            app.set_look()
            pages(app)
            out["all"] = len(heads.days)
            days.choose("采食量汇总")
            pages(app)
            out["feed"] = words(feed)
            title = next(i for i in feed.canvas.find_withtag("head") if feed.canvas.type(i) == "text")
            before = feed.canvas.coords(title)[1]
            feed.canvas.yview_moveto(0.5)
            pages(app)
            out["stays"] = before, feed.canvas.coords(title)[1] - feed.canvas.canvasy(0), feed.canvas.canvasy(0)
            app.set_zoom(1.0)
            pages(app)
            boxes = [(feed.canvas.itemcget(i, "text"), feed.canvas.bbox(i)) for i in feed.canvas.find_all()
                     if feed.canvas.type(i) == "text"]
            out["column"] = [[box for text, box in boxes if text in some][:n] for some, n in (
                (("采食总量",), 1), (("kg",), 1), ([f"{d[3]:,.1f}" for d in summary()["daily"]["farm"]], 75))]
            out["across"] = feed.bars[0].winfo_ismapped()
            view.show(summary(houses=9, days=5))
            pages(app)
            out["many"] = feed.bars[0].winfo_ismapped(), days.ranges.winfo_ismapped()
            days.choose("警报")
            pages(app)
            out["alerts"] = view.tree.winfo_ismapped(), str(view.detail.cget("text"))
        finally:
            app.set_zoom(1.0)       # Tk keeps the size of its fonts for the next window
            app.root.after(50, app.root.destroy)

    try:
        gui.run_gui(on_ready=look)
    finally:            # the next tests begin at 100 % and light
        scale.S = scale.ZOOM = 1.0
        theme.use("light")
    assert out["old"] == (1, 0) and out["button"] == "警报 1"
    assert out["ranges"] == ["近7天", "近14天", "全部 75 天"]
    assert out["heads"].count("1 栋") == 1 and "324" in out["heads"] and "缺" in out["heads"]
    assert "24 台　12-28：正常 10 台，偏少 5 台，偏多 4 台，没有猪采食 4 台，缺数据 1 台" in out["heads"]
    assert out["low"] == "测定站 102，12-28：11 头采食，偏少（正常 12~15 头）；采食总量 26.4 kg，日均采食量 2.30 kg/头。"
    assert out["miss"] == "测定站 106，12-28：这一天的数据没有下载到。"
    assert "已处理" in out["about"] and out["legend"] == ["轻 87.0", "123.0 kg 重"]
    assert "24 台　12-28：各站 100.0~123.0 kg" in out["weights"] and {"101.0", "缺", "异常"} <= set(out["weights"])
    assert out["w102"] == "测定站 102，12-28：体重中位数 101.0 kg（14 头猪）；称重 150 次，剔除异常 9 次。"
    assert out["w106"].endswith("没有下载到。") and "请检查体重秤" in out["w107"]
    assert out["all"] == 75
    assert {"全场", "3 栋", "71/72", "2,200.5", "950", "2.31"} <= set(out["feed"])
    (title,), (unit,), numbers = out["column"]     # one below the other; the numbers end at the same place
    middle = lambda box: (box[0] + box[2]) / 2  # noqa: E731
    assert middle(unit) == pytest.approx(middle(title), abs=2) and len({box[2] for box in numbers}) <= 2
    assert (min(b[0] for b in numbers) + numbers[0][2]) / 2 == pytest.approx(middle(title), abs=2)
    first, now, scrolled = out["stays"]
    assert scrolled > 100 and now == pytest.approx(first, abs=2)
    assert not out["across"] and out["many"] == (1, 0)
    assert out["alerts"][0] and "点一行" in out["alerts"][1]


@needs_window
def test_only_the_rows_in_sight_are_drawn(appdata):
    """With 72 stations and 75 days there are 5400 cells: a click must not draw them all."""
    from test_easier import one_farm, pages

    from tidyppt_station import gui

    one_farm(appdata)
    out = {}

    def look(app):
        try:
            app.tabs.select(gui.MONITOR)
            if app.monitor.settings_open:
                app.monitor.toggle_settings()
            pages(app)
            view = app.monitor.results
            heads = view.days.heads
            view.show(summary())
            view.days.set_days(0)
            view.days.choose("采食头数")
            pages(app)
            out["first"], out["blocks"] = set(heads.ready), len(heads.blocks)
            rows, old = [], heads.row
            heads.row = lambda *at: rows.append(at) or old(*at)
            y = (heads.blocks[0][0] + 5 + 2 * heads.ROW) * heads.scale
            heads.click(SimpleNamespace(x=(heads.LEFT + 0.5 * heads.step_x) * heads.scale, y=y))
            heads.click(SimpleNamespace(x=(heads.LEFT + 1.5 * heads.step_x) * heads.scale, y=y - heads.ROW * heads.scale))
            out["clicks"] = list(rows)
            rows.clear()
            app.tabs.select(gui.DOWNLOAD)
            pages(app)
            app.tabs.select(gui.MONITOR)
            pages(app)
            out["back"] = list(rows)
            heads.canvas.yview_moveto(1.0)
            pages(app)
            out["end"] = max(rows)
            out["text"] = words(heads)
            app.root.geometry("1010x700")
            pages(app)
            out["narrower"] = len(heads.ready), max(heads.ready)
        finally:
            app.root.after(50, app.root.destroy)

    gui.run_gui(on_ready=look)
    assert (0, 0) in out["first"] and len(out["first"]) < 50 and out["blocks"] == 3
    assert out["clicks"] == [(0, 2), (0, 1), (0, 2)] and out["back"] == []
    assert out["end"] == (2, 74) and summary()["daily"]["days"][-1][5:] in out["text"]
    assert out["narrower"][0] < 50 and out["narrower"][1] == (2, 74)
