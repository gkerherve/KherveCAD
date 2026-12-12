# KherveCAD — Copyright (C) 2026 Gwilherm Kerherve. GPL-3.0-or-later.
"""SolidWorks' Edit Feature on the tree's right-click (2026-12-12, the
user: the Round Spacer's cut needed its window again, and only the hard
to find Drag extrude button reopened it)."""

import pytest
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

from tests.test_mouse_script import BOSS


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_feature_of_finds_the_extrude_from_its_sketch_and_its_cut():
    from khervecad import edit_feature, scadparse
    root = scadparse.parse_scad(
        "difference() { cube(10); union() { linear_extrude(height = 5)"
        " circle(r = 2); } }")[0]
    diff = root.children[0]
    ext = next(n for n in root.walk() if n.type == "linear_extrude")
    circle = next(n for n in root.walk() if n.type == "circle")
    assert edit_feature.feature_of(diff) is ext
    assert edit_feature.feature_of(circle) is ext
    assert edit_feature.feature_of(diff.children[0]) is None


def test_right_click_edit_feature_reopens_the_extrude_window(app):
    """By mouse: a boss, then right-click its row ▸ Edit Feature opens
    the Extruded Boss window on it; a Draft typed there lands on it."""
    from khervecad import toolbar_style
    from khervecad.mainwindow import MainWindow
    from khervecad.mcp_tools import McpToolExecutor
    win = MainWindow()
    win.resize(1600, 960)
    toolbar_style.apply(win, "SolidWorks", remember=False)
    win.show()
    QTest.qWait(200)
    ex = McpToolExecutor(win)
    try:
        out = ex.execute("mouse_script", {"steps": BOSS, "speed": 0,
                                          "picture": False})
        assert out["completed"], out.get("stopped")
        ext = next(n for n in win.model.root.walk()
                   if n.type == "linear_extrude")
        # select something else: the extrude's window is gone
        out = ex.execute("mouse_script", {"steps": [
            {"do": "key", "key": "Escape", "in": "3d"},
            {"do": "menu", "item": "Edit Feature"},
            {"do": "tree", "node_id": ext.id, "right": True},
            {"do": "type", "field": "draft", "text": "5"},
            {"do": "ok"}], "speed": 0, "picture": False})
        assert out["completed"], (out.get("stopped"), out["steps"])
        assert any("chose Edit Feature" in n for row in out["steps"]
                   for n in row.get("notes", []))
        assert float(ext.params.get("draft") or 0) == 5.0
        # a right-click with nothing queued closes the menu, never hangs
        out = ex.execute("mouse_script", {"steps": [
            {"do": "tree", "node_id": ext.id, "right": True}],
            "speed": 0, "picture": False})
        notes = out["steps"][0].get("notes", [])
        assert any("Edit Feature" in n for n in notes), notes
    finally:
        win._dirty = False
        win.close()
