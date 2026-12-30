"""－ 100% ＋: the whole window larger or smaller, while it is open and the next time."""

import os
import sys

import pytest

needs_window = pytest.mark.skipif(not sys.platform.startswith("win") and not os.environ.get("DISPLAY"),
                                  reason="needs a screen")


def looks(widget, found):
    """Where everything is and the distances it was given."""
    if widget.winfo_manager() in ("pack", "grid"):
        found[str(widget)] = str(widget.tk.call(widget.winfo_manager(), "info", str(widget))), widget.winfo_reqwidth()
    for child in list(widget.children.values()):
        looks(child, found)
    return found


@needs_window
def test_larger_smaller_and_back(appdata):
    from tidyppt_station import gui, scale, settings

    seen = {}

    def ready(app):
        def go():
            try:
                root, button = app.root, app.start_button
                root.update()
                first, wide = looks(root, {}), button.winfo_reqwidth()
                app.v["locations"].set("101")           # what was typed stays
                for _ in range(2):
                    app.nav_zoom.more.invoke()
                root.update()
                seen["larger"] = button.winfo_reqwidth() / wide, scale.ZOOM, str(app.nav_zoom.now.cget("text"))
                seen["saved"] = settings.load()["zoom"]
                for zoom in (0.8, 1.5, 0.9):            # Tk hung when a picture was smaller than its corners
                    app.set_zoom(zoom)
                    root.update()
                seen["smaller"] = button.winfo_reqwidth() / wide
                app.step_zoom(0)
                root.update()
                last = looks(root, {})
                seen["moved"] = [(name, first[name], last.get(name)) for name in first if last.get(name) != first[name] and "label" not in name]
                seen["typed"] = app.v["locations"].get()
            finally:
                app.root.destroy()
        app.root.after(600, go)

    gui.run_gui(on_ready=ready)
    assert 1.1 < seen["larger"][0] < 1.4 and seen["larger"][1:] == (1.25, "125%")
    assert seen["saved"] == 1.25 and seen["smaller"] < 1
    assert seen["moved"] == [] and seen["typed"] == "101"


@needs_window
def test_the_next_time(appdata):
    from tidyppt_station import gui, scale, settings

    settings.save({**settings.load(), "zoom": 1.25})
    seen = {}

    def ready(app):
        def go():
            seen.update(zoom=scale.ZOOM, text=str(app.nav_zoom.now.cget("text")), size=app.root.minsize()[0],
                        least=min(1200, app.root.winfo_screenwidth()))      # not wider than the screen
            app.root.destroy()
        app.root.after(100, go)

    try:
        gui.run_gui(on_ready=ready)
        assert seen["zoom"] == 1.25 and seen["text"] == "125%" and seen["size"] == seen["least"]
        settings.save({**settings.load(), "zoom": "large"})     # not one of the sizes
        gui.run_gui(on_ready=ready)
        assert seen["zoom"] == 1.0
    finally:
        scale.S = scale.ZOOM = 1.0
