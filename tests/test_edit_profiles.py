"""Edit Feature: the Extrude window's Profiles box picks the regions of
an extrude that is already made (2026-12-12, the user's EL bracket by
mouse: the tab's extrude left out the corner where the bend met the
flat, and the box showed "2 region(s)" but took no click).

Copyright (C) 2026 Gwilherm Kerherve

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.
"""

import pytest
from PyQt5.QtCore import Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

from test_lever_by_mouse import win  # noqa: F401
from test_rib import _volume
from test_selected_contours import _sketch, _click_world


def test_profiles_box_adds_a_region_to_a_made_extrude(win):
    from khervecad.mcp_tools import McpToolExecutor
    from khervecad import drag_feature, extrude_panel
    ex = McpToolExecutor(win)
    group = _sketch(win)
    out = ex.execute("sketch_feature", {"node_id": group.id, "depth": 10,
                                        "region": [30, 10]})
    assert "error" not in out, out
    QTest.qWait(50)
    assert _volume(win) == pytest.approx(60 * 20 * 10, rel=0.02)
    ext = next(n for n in win.model.root.walk()
               if n.type == "linear_extrude")
    win.builder.active_tree().select_nodes([ext])
    drag_feature.start(win, ext, quiet=True, panel=True)
    panel = extrude_panel._panel(win)
    assert panel is not None
    box = panel.boxes["profiles"]
    QTest.mouseClick(box, Qt.LeftButton)            # Profiles: pick again
    QApplication.processEvents()
    assert win.view3d._pick_cb is not None, "the box took no click"
    win.view3d.set_view("Top") if hasattr(win.view3d, "set_view") else None
    QApplication.processEvents()
    _click_world(win, (30, 30, 0))                 # the other region
    QTest.qWait(50)
    assert _volume(win) == pytest.approx(60 * 40 * 10, rel=0.02)
    assert "2 region" in box.body.text()
    QTest.keyClick(win.view3d, Qt.Key_Escape)       # ends the pick
    QApplication.processEvents()
    assert extrude_panel._panel(win) is not None    # the window stays
