"""SolidWorks' Rib window (2026-12-12, the user's bracket video: the rib
is 12 thick on ONE side of the sketch plane, flush with the back face).
The Rib button opens a window: Thickness and Side (both / first /
second), applied live; OK keeps, Cancel removes the rib.

Copyright (C) 2026 Gwilherm Kerherve

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.
"""

import pytest
from PyQt5.QtCore import Qt
from PyQt5.QtTest import QTest

from test_lever_by_mouse import win  # noqa: F401
from test_rib import _volume
from test_rib_by_mouse import _rib_button
from test_rib_extends import CODE


def _rib_sketch(win):
    from khervecad import face_sketch, refgeom_ui
    from khervecad.mcp_tools import McpToolExecutor
    ex = McpToolExecutor(win)
    ex.execute("apply_code", {"code": CODE})
    QTest.qWait(50)
    group = refgeom_ui.sketch_on(win, origin=(0, 20, 0), normal=(0, 1, 0),
                                 label="Rib plane", open_2d=False)
    a = face_sketch.to_local(group, (30, 20, 48))
    b = face_sketch.to_local(group, (30, 20, 10))
    win.model.add_node("line", dict(x1=a[0], y1=a[1], x2=b[0], y2=b[1],
                                    width=0.2), parent=group)
    win.builder.active_tree().select_nodes([group])
    QTest.qWait(50)
    return ex


def _press_rib(win):
    button, act = _rib_button(win)
    if button is not None:
        QTest.mouseClick(button, Qt.LeftButton)
    else:
        act.trigger()
    QTest.qWait(150)
    from khervecad.tool_panel import ToolPanel
    panels = [p for p in win.findChildren(ToolPanel) if p.isVisible()]
    assert panels, "the Rib button opened no window"
    return panels[-1]


def _rib(win):
    return next((n for n in win.model.root.walk()
                 if n.type == "linear_extrude" and n.name.startswith("Rib")),
                None)


def test_rib_window_sets_thickness_and_side(win):
    ex = _rib_sketch(win)
    before = _volume(win)
    panel = _press_rib(win)
    assert "thickness" in panel.fields and "side" in panel.fields
    panel.fields["thickness"].setValue(12)
    side = panel.fields["side"]
    side.setCurrentIndex(side.findData("second"))
    QTest.qWait(50)
    QTest.mouseClick(panel.ok, Qt.LeftButton)
    QTest.qWait(150)
    rib = _rib(win)
    assert rib is not None
    assert _volume(win) - before == pytest.approx(20 * 40 * 12, rel=0.03)
    box = ex.execute("get_node_bounds", {"node_ids": [rib.id]})["nodes"][0]
    lo, hi = box["min"][1], box["max"][1]
    # ONE side of the plane y = 20, 12 deep — not 6 either side
    assert (lo, hi) in (pytest.approx((8, 20), abs=0.05),
                        pytest.approx((20, 32), abs=0.05)), (lo, hi)


def test_rib_window_cancel_removes_the_rib(win):
    _rib_sketch(win)
    before = _volume(win)
    panel = _press_rib(win)
    QTest.mouseClick(panel.cancel, Qt.LeftButton)
    QTest.qWait(150)
    assert _rib(win) is None
    assert _volume(win) == pytest.approx(before, rel=1e-6)


def test_history_calls_a_rib_rib(win):
    from PyQt5.QtWidgets import QTreeWidgetItemIterator
    _rib_sketch(win)
    win.builder.set_history(True)
    panel = _press_rib(win)
    QTest.mouseClick(panel.ok, Qt.LeftButton)
    QTest.qWait(150)
    tree = win.builder.active_tree()
    it, rows = QTreeWidgetItemIterator(tree), []
    while it.value() is not None:
        rows.append(it.value().text(0))
        it += 1
    assert "Rib 1" in rows, rows
    assert not any(r.startswith("Boss-Extrude") for r in rows), rows


def test_rib_button_on_a_rib_edits_it(win):
    _rib_sketch(win)
    panel = _press_rib(win)
    QTest.mouseClick(panel.ok, Qt.LeftButton)
    QTest.qWait(100)
    rib = _rib(win)
    win.builder.active_tree().select_nodes([rib])
    QTest.qWait(50)
    panel = _press_rib(win)               # SolidWorks' Edit Feature
    panel.fields["thickness"].setValue(4)
    QTest.qWait(50)
    assert rib.params["height"] == 4
    QTest.mouseClick(panel.cancel, Qt.LeftButton)     # back as it was
    QTest.qWait(100)
    assert _rib(win) is rib and rib.params["height"] == 10
    panel = _press_rib(win)
    panel.fields["thickness"].setValue(12)
    QTest.mouseClick(panel.ok, Qt.LeftButton)
    QTest.qWait(100)
    assert _rib(win) is rib and rib.params["height"] == 12


def test_rib_button_with_the_sketch_line_selected(win):
    """History lists a one-line sketch as its LINE ("Sketch 9 (Line 6)");
    clicking that row and Rib must take the line's sketch — a Front Plane
    sketch too, whose group is a turned "Front sketch" (exercise 14)."""
    from khervecad.mcp_tools import McpToolExecutor
    McpToolExecutor(win).execute("apply_code", {"code": CODE})
    QTest.qWait(50)
    sk = win.model.add_node("rotate", dict(x=90.0, y=0.0, z=0.0),
                            name="Front sketch")
    line = win.model.add_node("line", dict(x1=30, y1=48, x2=30, y2=10,
                                           width=0.2), parent=sk)
    win.builder.active_tree().select_nodes([line])
    QTest.qWait(50)
    panel = _press_rib(win)
    assert "thickness" in panel.fields and _rib(win) is not None
