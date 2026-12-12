# KherveCAD — GPL-3.0-or-later
"""Extruded Cut by mouse (2026-12-12, the Light Mount by mouse):
Cancel must put the tree back exactly as it was, and ONE selected circle
inside another cuts its own disk, not the ring between them."""
import json
import math
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("KHERVECAD_DISABLE_ENGINE", "1")

from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

from tests.test_mouse_script import BOSS

CIRCLES = [
    {"do": "tab", "name": "Sketch"},
    {"do": "press", "button": "create_sketch"},
    {"do": "click", "in": "3d", "plane": "Top"},
    {"do": "press", "button": "circle"},
    {"do": "click", "in": "sketch", "at": [0, 0]},
    {"do": "click", "in": "sketch", "at": [6, 0]},
    {"do": "click", "in": "sketch", "at": [0, 0]},
    {"do": "click", "in": "sketch", "at": [0, 11]},
    {"do": "key", "key": "Escape", "in": "sketch"},
    {"do": "tab", "name": "Features"},
]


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
    out = ex.execute("mouse_script", {"steps": BOSS + CIRCLES, "speed": 0})
    assert out["completed"], out.get("stopped")
    yield win, ex
    win._dirty = False
    win.close()


def _tree(win):
    from khervecad.document import node_to_dict
    d = node_to_dict(win.model.root)

    def strip(n):            # ids and names may be renumbered, not shapes
        n.pop("id", None)
        for c in n.get("children", []):
            strip(c)
        return n
    return json.dumps(strip(d), sort_keys=True)


def _circles(win):
    return {n.name: n for n in win.model.root.walk() if n.type == "circle"
            and n.params.get("radius", 0) > 1}


def test_cancel_puts_the_tree_back(setup):
    win, ex = setup
    QApplication.processEvents()
    before = _tree(win)
    names = sorted(_circles(win))
    out = ex.execute("mouse_script", {"speed": 0, "steps": [
        {"do": "tree", "name": names[0]},
        {"do": "tree", "name": names[1], "ctrl": True},
        {"do": "press", "button": "extruded_cut"},
        {"do": "cancel"}]})
    assert out["completed"], out.get("stopped")
    QTest.qWait(50)
    assert _tree(win) == before
    vol = ex.execute("mass_properties", {})["volume_mm3"]
    assert vol == pytest.approx(88 * 50 * 18, rel=1e-6)


def test_one_circle_inside_another_cuts_its_own_disk(setup):
    win, ex = setup
    small = min(_circles(win).values(), key=lambda n: n.params["radius"])
    out = ex.execute("mouse_script", {"speed": 0, "steps": [
        {"do": "tree", "name": small.name},
        {"do": "press", "button": "extruded_cut"},
        {"do": "choose", "field": "direction", "text": "One side"},
        {"do": "choose", "field": "extent", "text": "Through All"},
        {"do": "ok"}]})
    assert out["completed"], out.get("stopped")
    vol = ex.execute("mass_properties", {})["volume_mm3"]
    r = small.params["radius"]
    assert vol == pytest.approx(88 * 50 * 18 - math.pi * r * r * 18,
                                rel=2e-3)


def test_a_sketch_pattern_copy_is_no_sketch_of_its_own(app, monkeypatch):
    """A circle and a tooth copied by a Circular Sketch Pattern: the
    regions offered are the face sketch's, never the copy holder inside
    the pattern ("Turn copy i") — taken as a sketch, a click there took
    the whole face and the cut landed inside the loop, three times over
    (the Round Spacer, 2026-12-12)."""
    from khervecad import cut_feature, sketch_choice, toolbar_style
    from khervecad.mainwindow import MainWindow
    from khervecad.mcp_tools import McpToolExecutor
    # the live app's way in: no question, the toggles over the 3D view
    monkeypatch.setattr(sketch_choice, "ask_hook", None)
    monkeypatch.setattr(cut_feature, "IN_3D", True)
    win = MainWindow()
    win.resize(1600, 960)
    toolbar_style.apply(win, "SolidWorks", remember=False)
    win.show()
    QTest.qWait(200)
    ex = McpToolExecutor(win)
    steps = BOSS + [
        {"do": "tab", "name": "Sketch"},
        {"do": "press", "button": "create_sketch"},
        {"do": "click", "in": "3d", "world": [10, -10, 18]},
        {"do": "frame", "rect": [-30, -25, 60, 50]},
        {"do": "press", "button": "circle"},
        {"do": "click", "in": "sketch", "at": [0, 0]},
        {"do": "click", "in": "sketch", "at": [20, 0]},
        {"do": "key", "key": "Escape", "in": "sketch"},
        {"do": "press", "button": "rect_center"},
        {"do": "click", "in": "sketch", "at": [0, 20.5]},
        {"do": "click", "in": "sketch", "at": [4, 24.5]},
        {"do": "key", "key": "Escape", "in": "sketch"},
        {"do": "press", "button": "sk_cpattern"},
        {"do": "type", "field": "count", "text": "3"},
        {"do": "ok"},
        {"do": "key", "key": "Escape", "in": "sketch"},
    ]
    try:
        out = ex.execute("mouse_script", {"steps": steps, "speed": 0})
        assert out["completed"], out.get("stopped")
        from khervecad import sketch_regions
        sketches = sketch_regions.all_sketches(win)
        names = [n.name for n in sketches]
        def in_loop(n):
            while n is not None:
                if n.type == "for_loop":
                    return True
                n = n.parent
            return False
        assert not [n for n in sketches if in_loop(n)], names
        assert any(n.type == "union" and n.name.startswith("Sketch on")
                   for n in sketches), names
    finally:
        win._dirty = False
        win.close()
