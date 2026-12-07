"""Bugs met building the Too Tall Toby hex quad plate BY MOUSE
(2026-12-07, Human Slow mode).

Copyright (C) 2026 Gwilherm Kerherve

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.
"""

import pytest
from PyQt5.QtWidgets import QApplication

from khervecad import cut_feature
from khervecad.mainwindow import MainWindow


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def win(app):
    w = MainWindow()
    yield w
    w._dirty = False
    w.close()


def _extrudes(node):
    out = [node] if node.type == "linear_extrude" else []
    for c in node.children:
        out += _extrudes(c)
    return out


def _plane_sketch(win, kind="extruded_boss"):
    m = win.model
    group = m.add_node("union", {}, parent=m.root,
                       name="Sketch on Top Plane")
    group.params[cut_feature.KEY] = kind
    return group


def test_overlapping_circles_ask_for_the_region(win):
    """A Ø150 with four R90 circles over its edge makes nine regions:
    Finish must let the user pick one, not extrude all nine."""
    m = win.model
    group = _plane_sketch(win)
    m.add_node("circle", {"x": 0, "y": 0, "radius": 75}, parent=group)
    for sx, sy in ((1, 1), (-1, 1), (-1, -1), (1, -1)):
        m.add_node("circle", {"x": 112.409 * sx, "y": 112.409 * sy,
                              "radius": 90}, parent=group)
    QApplication.processEvents()
    cut_feature.finish(win, group)
    QApplication.processEvents()
    assert win.view3d._pick_cb is not None, "no region pick started"
    assert not _extrudes(m.root), "extruded every region at once"
    win.view3d.cancel_pick()


def test_nested_circles_still_extrude_at_once(win):
    """A washer (circle in a circle) is no question: the ring."""
    m = win.model
    group = _plane_sketch(win)
    m.add_node("circle", {"x": 0, "y": 0, "radius": 20}, parent=group)
    m.add_node("circle", {"x": 0, "y": 0, "radius": 10}, parent=group)
    QApplication.processEvents()
    cut_feature.finish(win, group)
    QApplication.processEvents()
    assert _extrudes(m.root)


def test_escape_in_a_text_box_keeps_the_tool(win):
    """Esc after typing a depth in Properties left the box AND cancelled
    the extrude, so the typed depth was lost."""
    from PyQt5.QtWidgets import QLineEdit
    from khervecad import stop_tool
    box = QLineEdit(win)
    win.show()
    box.setFocus()
    QApplication.processEvents()
    called = []
    win.view3d.edit_tool = type("T", (), {"auto": False})()
    real = stop_tool.stop
    stop_tool.stop = lambda w: called.append(1) or True
    try:
        stop_tool.escape(win)
    finally:
        stop_tool.stop = real
        win.view3d.edit_tool = None
    assert not called and not box.hasFocus()


def test_a_click_on_empty_space_unselects(win):
    from PyQt5.QtCore import QPoint, Qt
    from PyQt5.QtTest import QTest
    from khervecad.mcp_tools import McpToolExecutor
    McpToolExecutor(win).execute("apply_code",
                                 {"code": "cube([10, 10, 10]); // Box\n"})
    QApplication.processEvents()
    part = next(c for c in win.model.root.children if c.visible)
    tree = win.builder.active_tree()
    tree.select_nodes([part])
    win.view3d.resize(400, 300)
    win.show()
    QApplication.processEvents()
    assert tree.selected_nodes()
    QTest.mouseClick(win.view3d, Qt.LeftButton, pos=QPoint(3, 3))
    QApplication.processEvents()
    assert not tree.selected_nodes()


def test_a_typed_x_moves_a_fixed_circle(win):
    m = win.model
    g = m.add_node("union", {}, parent=m.root, name="Sketch")
    c = m.add_node("circle", {"x": 0.4229, "y": 0, "radius": 17.5},
                   parent=g)
    g.params["constraints"] = [
        {"kind": "radius", "refs": ["0.o"], "value": 17.5},
        {"kind": "fix", "refs": ["0.c"], "at": [0.4229, 0]}]
    QApplication.processEvents()
    m.set_param(c, "x", 0)
    QApplication.processEvents()
    assert abs(float(c.params["x"])) < 1e-6


def test_a_boss_on_a_face_in_main_joins_the_part(win):
    m = win.model
    part = m.add_node("component", {}, parent=m.root, name="Plate")
    m.add_node("cube", {"width": 40, "depth": 40, "height": 10},
               parent=part)
    group = m.add_node("union", {"z": 10}, parent=m.root,
                       name="Sketch on Plate")
    group.params[cut_feature.KEY] = "extruded_boss"
    m.add_node("circle", {"x": 20, "y": 20, "radius": 5}, parent=group)
    QApplication.processEvents()
    cut_feature.apply(m, group, part, "extruded_boss")
    assert group.parent is part


def test_a_cut_cuts_every_body_before_it(win):
    """Ash tray: a pocket from the bottom plane cut only the post."""
    from khervecad import analysis, mesh
    m = win.model
    base = m.add_node("cube", {"width": 40, "depth": 40, "height": 10,
                               "center": True}, parent=m.root, name="Base")
    post = m.add_node("cylinder", {"r1": 8, "r2": 8, "height": 20},
                      parent=m.root, name="Post")
    group = m.add_node("union", {"z": -5}, parent=m.root,
                       name="Sketch on plane")
    m.add_node("circle", {"x": 0, "y": 0, "radius": 4}, parent=group)
    cut_feature.apply(m, group, post, "extruded_cut")
    diff = group.parent
    assert diff.type == "difference"
    body = diff.children[0]
    assert base in list(body.walk()) and post in list(body.walk())


def test_a_pattern_of_a_plane_sketch_cut_copies_the_hole():
    from khervecad import feature_mcp
    from khervecad.model import CadNode
    diff = CadNode("difference", name="Extruded Cut")
    body = CadNode("union", name="Body")
    tool = CadNode("union", name="Sketch on plane")
    diff.add(body)
    diff.add(tool)
    assert feature_mcp._cut_tool(diff) is tool
