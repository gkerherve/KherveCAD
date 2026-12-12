# KherveCAD — GPL-3.0-or-later
"""A mouse script's {shape, entity: 'l'} clicks THE LINE, not its
middle (2026-12-12, the Light Mount's base): the middle fifth of a line
is its midpoint for Smart Dimension, so two lines meant for a 60° angle
became 'distance between midpoints = 60' and turned the trapezoid
inside out."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("KHERVECAD_DISABLE_ENGINE", "1")

from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication


@pytest.fixture
def win():
    QApplication.instance() or QApplication([])
    from khervecad import toolbar_style
    from khervecad.mainwindow import MainWindow
    w = MainWindow()
    w.resize(1600, 960)
    toolbar_style.apply(w, "SolidWorks", remember=False)
    w.show()
    QTest.qWait(200)
    yield w
    w._dirty = False
    w.close()


def test_two_lines_make_an_angle(win):
    from khervecad.mcp_tools import McpToolExecutor
    ex = McpToolExecutor(win)
    out = ex.execute("mouse_script", {"speed": 0, "picture": False,
                                      "steps": [
        {"do": "tab", "name": "Sketch"},
        {"do": "press", "button": "create_sketch"},
        {"do": "click", "in": "3d", "plane": "Front"},
        {"do": "press", "button": "line"},
        {"do": "click", "in": "sketch", "at": [0, 0]},
        {"do": "click", "in": "sketch", "at": [50, 0]},
        {"do": "click", "in": "sketch", "at": [34, 30]},
        {"do": "key", "key": "Escape"},
        {"do": "values", "list": ["60"]},
        {"do": "press", "button": "con_dimension"},
        {"do": "click", "in": "sketch", "on": {"shape": "Line 1",
                                               "entity": "l"}},
        {"do": "click", "in": "sketch", "on": {"shape": "Line 2",
                                               "entity": "l"}},
        {"do": "click", "in": "sketch", "at": [38, 6]}]})
    assert out["completed"], out.get("stopped")
    from khervecad import sketch_constraints as sc
    cont = next(n for n in win.model.root.walk()
                if any(r.get("value") == 60.0 for r in sc.rows(n)))
    row = next(r for r in sc.rows(cont) if r.get("value") == 60.0)
    assert row["kind"] == "angle"
