"""The rounded parts of the window, and that they stay fast to draw."""

import time

import pytest

tk = pytest.importorskip("tkinter")


def has_window():
    try:
        tk.Tk().destroy()
        return True
    except tk.TclError:
        return False


needs_window = pytest.mark.skipif(not has_window(), reason="no display")


@pytest.fixture
def root():
    from tidyppt_station import theme

    root = tk.Tk()
    theme.use("light")
    theme.apply(root)
    yield root
    root.destroy()


def table(root, rows):
    from tkinter import ttk

    from tidyppt_station.skins import Tags

    tree = ttk.Treeview(root, columns=("a", "state"), show="headings", height=8)
    tree.pack()
    tags = Tags(tree, {"state": {"good": "Ok", "poor": "Bad"}.get})
    tree.configure(yscrollcommand=tags.scroll(ttk.Scrollbar(root)))
    for i in range(rows):
        tree.insert("", "end", iid=str(i), values=(i, ("good", "poor", "plain")[i % 3]))
    root.update()
    return tree, tags


def shown(tags):
    return [str(label.cget("text")) for label in sorted(tags.labels, key=lambda w: w.winfo_y()) if label.winfo_ismapped()]


@needs_window
def test_no_picture_is_half_transparent(root):
    """Tk reads the screen back for each piece of such a picture: a page then takes seconds."""
    from tidyppt_station import scale, skins, theme

    for name, image in root.skins[scale.S].items():
        assert image.width() >= 40, name        # few pieces for a card
    made = []
    old, skins._png = skins._png, lambda rows, kind=2: made.append((rows, kind)) or old(rows, kind)
    try:
        skins.box.cache_clear()
        skins.draw(root, theme.C, 18)
    finally:
        skins._png = old
    assert len(made) == len(root.skins[scale.S])
    assert all(kind == 2 or set(row[3::4]) <= {0, 255} for rows, kind in made for row in rows)


@needs_window
def test_tags_are_only_on_the_rows_that_are_seen(root):
    tree, tags = table(root, 500)
    assert 4 <= len(shown(tags)) <= 8 and len(tags.labels) <= 8
    assert shown(tags)[:3] == ["good", "poor", "good"]
    tree.yview_moveto(1)
    root.update()
    assert 4 <= len(shown(tags)) <= 8 and len(tags.labels) <= 9
    tree.delete(*tree.get_children())
    root.update()
    assert shown(tags) == []


@needs_window
def test_tags_follow_the_table(root):
    tree, tags = table(root, 3)
    assert shown(tags) == ["good", "poor"]
    tree.set("2", "state", "poor")
    root.update()
    assert shown(tags) == ["good", "poor", "poor"]
    tree.move("0", "", 2)
    root.update()
    assert shown(tags) == ["poor", "poor", "good"]
    label = next(w for w in tags.labels if w.cget("text") == "good")
    label.event_generate("<Button-1>", x=3, y=3)        # a click on a tag chooses its row
    root.update()
    assert tree.selection() == ("0",)
    assert [w.cget("text") for w in tags.labels if str(w.cget("style")).startswith("Select.")] == ["good"]


@needs_window
def test_what_the_program_is_doing(appdata):
    from tidyppt_station import gui

    out = []

    def ready(app):
        out.append(app.doing.cget("text"))
        app.start_button.configure(state="disabled")
        app.total = 4
        app.progress.configure(maximum=4, value=1)
        app.monitor.busy = True
        app.show_doing()
        out.append(app.doing.cget("text"))

    gui.run_gui(autoclose_ms=100, on_ready=ready)
    assert out == ["● 空闲", "◐ 下载中 25%，监控中"]


@needs_window
def test_the_window_is_quick(appdata):
    """Far above what is measured (packaging/speed.py), but far below what half transparent pictures took."""
    from tidyppt_station import gui

    taken = {}

    def ready(app):
        app.root.update()
        app.table.start([("2026-12-01", str(i)) for i in range(1000)])
        for i in range(5):
            at = time.perf_counter()
            app.tabs.select(i)
            app.root.update()
            taken[i] = time.perf_counter() - at
        at = time.perf_counter()
        app.toggle_look()
        app.root.update()
        taken["look"] = time.perf_counter() - at

    gui.run_gui(autoclose_ms=100, on_ready=ready)
    assert max(taken.values()) < 2, taken
