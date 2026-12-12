# KherveCAD — GPL-3.0-or-later
"""SolidWorks-style flyouts on the ribbon (2026-12-12, the user: too
many icons on the Features and Sketch tabs). Each family is one button
showing the variant used last; the OpenSCAD-only tools have a tab of
their own; a mouse script picks a variant through the arrow's menu."""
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
    return ex.execute("mouse_script",
                      {"speed": 0, "picture": False, "steps": steps})


def _shown(out):
    return [b["button"] for b in out["screen"]["buttons"]
            if "in_flyout" not in b]


def test_the_tabs_hold_far_fewer_buttons(setup):
    win, ex = setup
    features = _shown(_run(ex, [{"do": "tab", "name": "Features"}]))
    sketch = _shown(_run(ex, [{"do": "tab", "name": "Sketch"}]))
    assert len(features) <= 40 and len(sketch) <= 42
    for gone in ("for_loop", "hull", "multmatrix", "rect_center",
                 "con_parallel", "sphere"):
        assert gone not in features + sketch
    scad = _shown(_run(ex, [{"do": "tab", "name": "Primitives & code"}]))
    # one named flyout a family: Primitives, Mechanical, Loops & logic,
    # Operations, 2D shapes
    for here in ("cube", "hole", "for_loop", "resize", "star"):
        assert here in scad
    for gone in ("sphere", "while_loop", "hull", "honeycomb"):
        assert gone not in scad                   # inside the flyouts


def test_a_variant_is_picked_from_its_flyout_and_stays_shown(setup):
    win, ex = setup
    from khervecad import ribbon_flyout
    out = _run(ex, [
        {"do": "tab", "name": "Sketch"},
        {"do": "press", "button": "create_sketch"},
        {"do": "click", "in": "3d", "plane": "Top"},
        {"do": "press", "button": "rect_center"},
        {"do": "click", "in": "sketch", "at": [0, 0]},
        {"do": "click", "in": "sketch", "at": [20, 10]}])
    assert out["completed"], out.get("stopped")
    rects = [n for n in win.model.root.walk() if n.type == "rect"]
    assert len(rects) == 1
    assert abs(rects[0].params["width"] - 40) < 1e-6   # centred: 2 x 20
    head = [b for b in win.findChildren(ribbon_flyout.FlyoutButton)
            if b.head == "rect"]
    assert head and head[0].defaultAction().data() == "rect_center"


def _flyout(win, head):
    from khervecad import ribbon_flyout
    found = [b for b in win.findChildren(ribbon_flyout.FlyoutButton)
             if b.head == head and b.isVisible()]
    assert found, head
    return found[0]


def test_features_has_one_primitives_flyout(setup):
    win, ex = setup
    _run(ex, [{"do": "tab", "name": "Features"}])
    b = _flyout(win, "primitives")
    assert b.text().replace("\n", " ") == "Primitives"
    keys = [a.data() for a in b.members()]
    assert keys[:3] == ["cube", "sphere", "cylinder"]
    assert "loft" not in keys and "for_loop" not in keys
    # a variant from the arrow's menu makes the part
    out = _run(ex, [{"do": "press", "button": "sphere"}])
    assert out["completed"], out.get("stopped")
    assert any(n.type == "sphere" for n in win.model.root.walk())


def test_primitives_and_code_tab_names_every_family(setup):
    win, ex = setup
    _run(ex, [{"do": "tab", "name": "Primitives & code"}])
    rb = win.ribbon
    at = [t[0] for t in rb.order].index("openscad")
    assert rb.tabs.tabText(at) == "Primitives && code"   # no "_c"
    names = {h: _flyout(win, h).text().replace("\n", " ").replace("&&", "&")
             for h in ("primitives", "scad_features", "logic", "scad_ops",
                       "shapes2d")}
    assert names == {"primitives": "Primitives",
                     "scad_features": "Mechanical",
                     "logic": "Loops & logic", "scad_ops": "Operations",
                     "shapes2d": "2D shapes"}


def test_primitives_and_code_starts_hidden(app):
    from PyQt5.QtCore import QSettings
    from khervecad import ribbon_tabs
    s = QSettings("Kherve", "KherveCAD")
    old = s.value(ribbon_tabs.SETTING), s.value(ribbon_tabs._ADDED)
    try:
        s.remove(ribbon_tabs.SETTING)
        assert "openscad" in ribbon_tabs.hidden()          # new user
        # a user who had saved a list before gets it hidden once ...
        s.setValue(ribbon_tabs.SETTING, "form")
        s.remove(ribbon_tabs._ADDED)
        assert ribbon_tabs.hidden() == {"form", "openscad"}
        # ... and may show it again for good
        s.setValue(ribbon_tabs.SETTING, "form")
        assert ribbon_tabs.hidden() == {"form"}
    finally:
        for key, value in zip((ribbon_tabs.SETTING, ribbon_tabs._ADDED),
                              old):
            if value is None:
                s.remove(key)
            else:
                s.setValue(key, value)
