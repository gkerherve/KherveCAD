"""The EL bracket 24-WC-46 made with the SHEET METAL windows (2026-12-12,
the user): Contour Flange from selected Front-plane sketch lines
(Mid-plane), then Edge Flange on the slope's two sides placed Bend
Outside with Detail A's sketch as the Flange profile, then the tabs.

Copyright (C) 2026 Gwilherm Kerherve

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.
"""

import math

import pytest
from PyQt5.QtWidgets import QApplication

from test_lever_by_mouse import win  # noqa: F401
from test_sheet_flange_profile import CONTOUR

S55, C55 = math.sin(math.radians(55)), math.cos(math.radians(55))
N = (S55, C55)                       # the slope's upward normal (X, Z)
C1 = (25.0, 16.0)
A2 = (35.03, 1.6756)                 # the wall's bend end, far side
V1 = (C1[0] + 6 * N[0], C1[1] + 6 * N[1])   # where the slope's flat
V2 = (A2[0] + 6 * N[0], A2[1] + 6 * N[1])   # starts / ends, underside
Z2 = A2[1] - (A2[0] - 26) / S55 * C55
X1 = 25 - (16 - 14) / C55 * S55
DETAIL_A = [(0, -23), (26, -23), (26, Z2), V2, V1, (X1, 14), (0, 14)]


def _front_lines(win, pts, closed):
    from khervecad import refgeom_ui
    group = refgeom_ui.sketch_on(win, origin=(0, 0, 0), normal=(0, -1, 0),
                                 label="Front", open_2d=False)
    m = win.model
    pairs = list(zip(pts, pts[1:] + (pts[:1] if closed else [])))
    for (x1, z1), (x2, z2) in pairs:
        m.add_node("line", dict(x1=x1, y1=z1, x2=x2, y2=z2, width=0.2),
                   parent=group)
    QApplication.processEvents()
    return group


def _bounds(win, node):
    from khervecad import mesh
    tris = mesh.selected_world_tris(win.model.root, {node.id},
                                    fn=win.model.effective_fn())
    return [(round(min(p[k] for t in tris for p in t), 2),
             round(max(p[k] for t in tris for p in t), 2))
            for k in range(3)]


def test_contour_and_profiled_flanges_by_their_windows(win):
    from khervecad import sheet_metal_ui as ui, sheet_flange_ui as sf
    strip = _front_lines(win, [tuple(p) for p in CONTOUR], False)
    win.builder.active_tree().select_nodes([strip])
    tool = ui.run(win, "sm_contour")
    assert isinstance(tool, sf.ContourTool), "no Contour Flange window"
    f = tool.panel.fields
    f["thickness"].setValue(6)
    f["radius"].setValue(6)
    f["width"].setValue(60)
    f["direction"].setCurrentIndex(f["direction"].findData("mid"))
    body = tool.body
    tool.panel.ok.click()
    QApplication.processEvents()
    assert _bounds(win, body) == [(0, 168.23), (-30, 30), (0, 42)]
    detail = _front_lines(win, DETAIL_A, True)
    for edge in (1, 3):
        flange = sf.edge_flange(win, body, (1, edge))
        flange.panel.fields["angle"].setValue(-90)
        flange.panel.fields["position"].setCurrentIndex(1)  # Bend Outside
        flange.panel.boxes["profile"].mousePressEvent(_Click())
        win.builder.active_tree().select_nodes([])
        win.builder.active_tree().select_nodes([detail])  # the tree click
        QApplication.processEvents()
        assert flange.opts["profile"], "the sketch was not taken"
        flange.panel.ok.click()
        QApplication.processEvents()
    for wall in (5, 6):
        tab = sf.edge_flange(win, body, (wall, 1))
        tab.panel.fields["height"].setValue(39)
        tab.panel.ok.click()
    from khervecad import sheet_metal_ops as ops
    built = ops.built(win.model, body)
    assert not built.errors, built.errors
    box = _bounds(win, body)
    assert box == [(0, 168.23), (-75, 75), (-23, 42)], box


class _Click:
    def accept(self):
        pass


def test_mcp_flange_takes_position_and_profile(win):
    from khervecad.mcp_tools import McpToolExecutor
    from test_sheet_flange_profile import PROFILE
    ex = McpToolExecutor(win)
    out = ex.execute("sheet_metal", {"action": "create", "contour": CONTOUR,
                                     "width": 60, "thickness": 6,
                                     "bend_radius": 6})
    assert "error" not in out, out
    body = next(n for n in win.model.root.walk() if n.type == "sheet_body")
    prof = [PROFILE[i:i + 2] for i in range(0, len(PROFILE), 2)]
    out = ex.execute("sheet_metal", {"action": "flange", "node_id": body.id,
                                     "panel": 1, "edge": 1, "height": 1,
                                     "angle": -90, "position": "outside",
                                     "profile": prof})
    assert "error" not in out, out
    assert _bounds(win, body)[1] == (-12, 60)
