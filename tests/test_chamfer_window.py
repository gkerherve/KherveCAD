# KherveCAD — GPL-3.0-or-later
"""The Fillet / Chamfer window by mouse: an uneven chamfer (distance-
distance, angle-distance) picked on an edge and sized in the window,
never in Properties (2026-12-12, the wheel's spoke chamfers)."""
import math
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("KHERVECAD_DISABLE_ENGINE", "1")

from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

CUBE = "cube([40, 30, 20]);"


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def setup(app):
    from khervecad import toolbar_style
    from khervecad.mainwindow import MainWindow
    from khervecad.mcp_tools import McpToolExecutor
    win = MainWindow()
    win.resize(1600, 960)
    toolbar_style.apply(win, "SolidWorks", remember=False)
    win.show()
    QTest.qWait(200)
    ex = McpToolExecutor(win)
    ex.execute("apply_code", {"code": CUBE})
    yield win, ex
    win._dirty = False
    win.close()


def _volume(ex):
    return ex.execute("mass_properties", {})["volume"]


@pytest.mark.parametrize("steps, removed", [
    ([{"do": "choose", "field": "ctype", "text": "Distance-distance"},
      {"do": "type", "field": "radius", "text": "4"},
      {"do": "type", "field": "distance2", "text": "2"}], 0.5 * 4 * 2),
    ([{"do": "choose", "field": "ctype", "text": "Angle-distance"},
      {"do": "type", "field": "radius", "text": "4"},
      {"do": "type", "field": "angle", "text": "30"}],
     0.5 * 4 * 4 * math.tan(math.radians(30))),
])
def test_an_uneven_chamfer_by_mouse(setup, steps, removed):
    win, ex = setup
    script = [{"do": "tab", "name": "Features"},
              {"do": "press", "button": "bevel"},
              {"do": "view", "name": "Isometric"},
              {"do": "click", "in": "3d", "world": [20, 0, 20]}] + steps + \
             [{"do": "ok"}]
    out = ex.execute("mouse_script", {"steps": script, "speed": 0})
    assert out["completed"], out.get("stopped")
    f = next(n for n in win.model.root.walk() if n.type == "fillet")
    assert f.params["kind"] == "chamfer"
    assert len(f.params["edges"]) == 1
    assert _volume(ex) == pytest.approx(40 * 30 * 20 - removed * 40,
                                        rel=2e-3)
    assert getattr(win, "_fillet_panel", None) is None


def test_fillet_edges_takes_an_uneven_chamfer(setup):
    win, ex = setup
    cube = next(n for n in win.model.root.walk() if n.type == "cube")
    out = ex.execute("fillet_edges", {
        "node_id": cube.id, "kind": "chamfer", "radius": 4,
        "distance2": 2, "edges": [[0, 0, 20, 40, 0, 20]]})
    assert "error" not in out
    assert _volume(ex) == pytest.approx(40 * 30 * 20 - 4 * 40, rel=2e-3)
