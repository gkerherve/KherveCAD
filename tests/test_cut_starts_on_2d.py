# KherveCAD — GPL-3.0-or-later
"""A Cut with a part selected starts on the 2D sketch, as without one
(2026-12-12, the hex quad plate by mouse: the saved 3D choice took over
when the Fillet was still selected, and the 3D flow made the cut at the
first circle)."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("KHERVECAD_DISABLE_ENGINE", "1")

from PyQt5.QtCore import QSettings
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
    monkeypatch.setattr(sketch_choice, "ask_hook", None)   # the app's way
    QSettings("Kherve", "KherveCAD").setValue("sketch/feature_where", "3d")
    win = MainWindow()
    win.resize(1600, 960)
    toolbar_style.apply(win, "SolidWorks", remember=False)
    win.show()
    QTest.qWait(200)
    ex = McpToolExecutor(win)
    ex.execute("apply_code", {"code": "cylinder(h = 35, r = 75, $fn = 64);"})
    yield win, ex
    QSettings("Kherve", "KherveCAD").setValue("sketch/feature_where", "2d")
    win._dirty = False
    win.close()


def _cuts(win):
    return [n for n in win.model.root.walk() if n.type == "difference"]


def test_a_cut_with_the_part_selected_starts_on_2d(setup):
    win, ex = setup
    cyl = next(n for n in win.model.root.walk() if n.type == "cylinder")
    win.builder.active_tree().select_nodes([cyl])
    out = ex.execute("mouse_script", {"speed": 0, "picture": False, "steps": [
        {"do": "tab", "name": "Features"}, {"do": "view", "name": "Isometric"},
        {"do": "press", "button": "extruded_cut"},
        {"do": "click", "in": "3d", "world": [-20, -20, 35]}]})
    assert out["completed"], out.get("stopped")
    assert out["screen"]["on_screen"]["sketch"], out["screen"]["on_screen"]
