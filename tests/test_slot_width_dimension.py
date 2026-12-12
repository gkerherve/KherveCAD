# KherveCAD — GPL-3.0-or-later
"""Smart Dimension on a slot's two straight sides is its WIDTH (the Ø of
its round end), as in SolidWorks: the second side was the same centre
line, and an "80" typed for the width became a driven length
(2026-12-12, the slot mount 25-WC-01 by mouse)."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("KHERVECAD_DISABLE_ENGINE", "1")

from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def setup(app, monkeypatch):
    from khervecad import sketch_choice, toolbar_style
    from khervecad.mainwindow import MainWindow
    from khervecad.mcp_tools import McpToolExecutor
    monkeypatch.setattr(sketch_choice, "ask_hook", None)
    win = MainWindow()
    win.resize(1600, 960)
    toolbar_style.apply(win, "SolidWorks", remember=False)
    win.show()
    QTest.qWait(200)
    yield win, McpToolExecutor(win)
    win._dirty = False
    win.close()


def test_two_sides_of_a_slot_give_its_width(setup):
    win, ex = setup
    out = ex.execute("mouse_script", {"speed": 0, "picture": False,
                                      "steps": [
        {"do": "tab", "name": "Sketch"},
        {"do": "press", "button": "create_sketch"},
        {"do": "click", "in": "3d", "plane": "Top"},
        {"do": "frame", "rect": [-60, -60, 240, 120]},
        {"do": "press", "button": "slot"},
        {"do": "click", "in": "sketch", "at": [0, 0]},
        {"do": "click", "in": "sketch", "at": [120, 0]},
        {"do": "click", "in": "sketch", "at": [120, 30]},
        {"do": "key", "key": "Escape", "in": "sketch"},
        {"do": "values", "list": ["80"]},
        {"do": "press", "button": "con_dimension"},
        {"do": "click", "in": "sketch", "at": [60, 30]},
        {"do": "click", "in": "sketch", "at": [60, -30]}]})
    assert out["completed"], out.get("stopped")
    slot = next(n for n in win.model.root.walk() if n.type == "line")
    assert abs(float(slot.params["width"]) - 80) < 1e-6
    rows = slot.parent.params.get("constraints") or []
    assert any(r.get("kind") == "diameter" and not r.get("driven")
               for r in rows), rows
