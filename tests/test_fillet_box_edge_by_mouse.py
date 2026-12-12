# KherveCAD — GPL-3.0-or-later
"""Fillet with nothing selected, then a click on a box's upright edge:
the edge is picked (it said "Cancelled." and nothing happened — the
Small hollow box by mouse, 2026-12-12)."""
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


def test_fillet_picks_a_box_upright_edge(setup):
    win, ex = setup
    run = lambda steps: ex.execute(          # noqa: E731
        "mouse_script", {"speed": 0, "picture": False, "steps": steps})
    out = run([
        {"do": "tab", "name": "Sketch"},
        {"do": "press", "button": "create_sketch"},
        {"do": "click", "in": "3d", "plane": "Top"},
        {"do": "frame", "rect": [-40, -25, 80, 50]},
        {"do": "press", "button": "rect_center"},
        {"do": "click", "in": "sketch", "at": [0, 0]},
        {"do": "click", "in": "sketch", "at": [25, 14]},
        {"do": "key", "key": "Escape", "in": "sketch"},
        {"do": "tab", "name": "Features"},
        {"do": "press", "button": "linear_extrude"},
        {"do": "type", "field": "height", "text": "7"}, {"do": "ok"},
        {"do": "view", "name": "Isometric"},
        {"do": "press", "button": "fillet"}])
    assert out["completed"], out.get("stopped")
    v = win.view3d
    # the upright edge on the part's outline, as the click lands: on its
    # pixel, a hair outside the part
    out = run([{"do": "click", "in": "3d", "world": [25, -14, 3.5]}])
    fil = [n for n in win.model.root.walk() if n.type == "fillet"]
    assert fil, win.statusBar().currentMessage()
    assert fil[0].params.get("edges")


def test_r8_on_a_7mm_upright_edge_rounds_it(setup):
    """R8 on the upright edges of a 7 mm plate: the edge is shorter than
    the round, but it runs corner to corner — it is rounded (it was left
    sharp as a tessellation nick)."""
    win, ex = setup
    run = lambda steps: ex.execute(          # noqa: E731
        "mouse_script", {"speed": 0, "picture": False, "steps": steps})
    out = run([
        {"do": "tab", "name": "Sketch"},
        {"do": "press", "button": "create_sketch"},
        {"do": "click", "in": "3d", "plane": "Top"},
        {"do": "frame", "rect": [-40, -25, 80, 50]},
        {"do": "press", "button": "rect_center"},
        {"do": "click", "in": "sketch", "at": [0, 0]},
        {"do": "click", "in": "sketch", "at": [25, 14]},
        {"do": "key", "key": "Escape", "in": "sketch"},
        {"do": "tab", "name": "Features"},
        {"do": "press", "button": "linear_extrude"},
        {"do": "type", "field": "height", "text": "7"}, {"do": "ok"},
        {"do": "view", "name": "Isometric"},
        {"do": "press", "button": "fillet"},
        {"do": "click", "in": "3d", "world": [25, -14, 3.5]},
        {"do": "type", "field": "radius", "text": "8"}, {"do": "ok"}])
    assert out["completed"], out.get("stopped")
    vol = ex.execute("mass_properties", {})["volume_mm3"]
    want = 50 * 28 * 7 - (1 - 3.14159265 / 4) * 64 * 7
    assert vol == pytest.approx(want, rel=2e-4)   # true circles
