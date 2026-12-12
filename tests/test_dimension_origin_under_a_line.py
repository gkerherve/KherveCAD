# KherveCAD — GPL-3.0-or-later
"""The EL bracket's arm wall (TTT 24-WC-46, by mouse, 2026-12-12): its
left side ran up x = 0 through the origin, and a Smart Dimension click on
the origin picked that line (or its midpoint) instead — the 11 to the
bottom edge became a distance from the side's middle."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("KHERVECAD_DISABLE_ENGINE", "1")

from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication


@pytest.fixture
def setup():
    QApplication.instance() or QApplication([])
    from khervecad import toolbar_style
    from khervecad.mainwindow import MainWindow
    from khervecad.mcp_tools import McpToolExecutor
    win = MainWindow()
    win.resize(1600, 960)
    toolbar_style.apply(win, "SolidWorks", remember=False)
    win.show()
    QTest.qWait(200)
    yield win, McpToolExecutor(win)
    win._dirty = False
    win.close()


def test_the_origin_wins_over_a_line_running_through_it(setup):
    win, ex = setup
    out = ex.execute("mouse_script", {"speed": 0, "picture": False, "steps": [
        {"do": "tab", "name": "Sketch"},
        {"do": "press", "button": "create_sketch"},
        {"do": "click", "in": "3d", "plane": "Front"},
        {"do": "frame", "rect": [-10, -16, 40, 34]},
        {"do": "press", "button": "line"},
        {"do": "click", "in": "sketch", "at": [0, -11]},
        {"do": "click", "in": "sketch", "at": [26, -11]},
        {"do": "click", "in": "sketch", "at": [26, 12]},
        {"do": "click", "in": "sketch", "at": [0, 12]},
        {"do": "click", "in": "sketch", "at": [0, -11]},
        {"do": "key", "key": "Escape", "in": "sketch"},
        {"do": "values", "list": ["11", "14"]},
        {"do": "press", "button": "con_dimension"},
        {"do": "click", "in": "sketch", "at": [0, 0]},
        {"do": "click", "in": "sketch", "on": {"shape": "Line 1",
                                                "entity": "l"}},
        {"do": "key", "key": "Escape", "in": "sketch"},
        {"do": "press", "button": "con_dimension"},
        {"do": "click", "in": "sketch", "on": {"shape": "Line 3",
                                                "entity": "l"}},
        {"do": "click", "in": "sketch", "at": [0, 0]},
        {"do": "key", "key": "Escape", "in": "sketch"}]})
    assert all(r["ok"] for r in out["steps"]), out["steps"]
    line = next(n for n in win.model.root.walk() if n.name == "Line 1")
    cont = line.parent
    rows = [r for r in cont.params.get("constraints", [])
            if r["kind"] == "point_line"]
    assert len(rows) == 2, rows
    names = {i: c.name for i, c in enumerate(cont.children)}
    for r in rows:
        point = names[int(r["refs"][0].split(".")[0])]
        assert point == "Reference point", (r, names)
    assert abs(line.params["y1"] + 11) < 1e-3
    top = next(n for n in cont.children if n.name == "Line 3")
    assert abs(top.params["y1"] - 14) < 1e-3
