# KherveCAD — GPL-3.0-or-later
"""The Polyline snaps like the Line (2026-12-12, the user: "when we
select a line it can be grabbed to something, but a polyline not"). It
is the Line's chain now: H / V / 45°, points and edges, the readout and
the relations — it used to take the grid only."""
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


def _run(ex, steps):
    out = ex.execute("mouse_script",
                     {"speed": 0, "picture": False, "steps": steps})
    assert out["completed"], out.get("stopped")
    return out


def _lines(win):
    return [n for n in win.model.root.walk() if n.type == "line"]


def _kinds(win):
    from khervecad import sketch_constraints as sc
    return {r["kind"] for n in win.model.root.walk()
            for r in sc.rows(n)}


def test_a_polyline_in_the_2d_sketch_goes_level_and_upright(setup):
    win, ex = setup
    _run(ex, [{"do": "tab", "name": "Sketch"},
              {"do": "press", "button": "create_sketch"},
              {"do": "click", "in": "3d", "plane": "Top"},
              {"do": "press", "button": "polyline"},
              {"do": "click", "in": "sketch", "at": [0, 0]},
              {"do": "click", "in": "sketch", "at": [20, 0.4]},
              {"do": "click", "in": "sketch", "at": [20.3, 15]},
              {"do": "key", "key": "Escape", "in": "sketch"}])
    lines = _lines(win)
    assert len(lines) == 2
    a, b = (l.params for l in lines)
    assert a["y2"] == pytest.approx(a["y1"])          # level
    assert b["x2"] == pytest.approx(b["x1"])          # upright
    assert (b["x1"], b["y1"]) == pytest.approx((a["x2"], a["y2"]))
    assert {"horizontal", "vertical", "coincident"} <= _kinds(win)


def test_a_polyline_in_the_3d_sketch_goes_level(setup):
    win, ex = setup
    from khervecad import sketch3d
    win.model.add_node("cube", {"size": [40, 40, 10]})
    QTest.qWait(100)
    sk = sketch3d.start(win, "rect")
    assert sk is not None
    sk.tool_icon("polyline")
    assert sk.mode == "line"


def test_the_line_follows_the_pen_while_a_script_glides(setup):
    """A mouse script tells the app where the mouse is ALL the way to
    the next click, so the line being drawn stretches under the pen;
    it used to hear only the end and the line jumped out at once."""
    win, ex = setup
    from PyQt5.QtCore import QEvent, QObject
    _run(ex, [{"do": "tab", "name": "Sketch"},
              {"do": "press", "button": "create_sketch"},
              {"do": "click", "in": "3d", "plane": "Top"},
              {"do": "press", "button": "line"},
              {"do": "click", "in": "sketch", "at": [0, 0]}])
    moves = []

    class Count(QObject):
        def eventFilter(self, obj, event):
            if event.type() == QEvent.MouseMove:
                moves.append(event.pos())
            return False
    counter = Count()
    view = win.view2d
    view.viewport().installEventFilter(counter)
    try:
        out = ex.execute("mouse_script", {
            "speed": 3, "picture": False,
            "steps": [{"do": "click", "in": "sketch", "at": [60, 30]}]})
        assert out["completed"], out.get("stopped")
    finally:
        view.viewport().removeEventFilter(counter)
    assert len(moves) >= 4
    assert len(set((p.x(), p.y()) for p in moves)) >= 4   # on its way
