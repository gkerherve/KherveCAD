"""An extrude's Reverse direction is no feature of its own (2026-12-12,
the user's bracket video: History read "Boss-Extrude 2, Mirror 1" after
Reverse was ticked — the tree was rebuilt by the wrap, before the mirror
was marked as the extrude's setting, and not rebuilt after).

Copyright (C) 2026 Gwilherm Kerherve

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.
"""

from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QTreeWidgetItemIterator

from test_lever_by_mouse import win  # noqa: F401


def _rows(win):
    tree = win.builder.active_tree()
    it, out = QTreeWidgetItemIterator(tree), []
    while it.value() is not None:
        out.append(it.value().text(0))
        it += 1
    return out


def test_reverse_adds_no_mirror_row_to_history(win):
    from khervecad import drag_feature
    from khervecad.mcp_tools import McpToolExecutor
    McpToolExecutor(win).execute("apply_code", {
        "code": "linear_extrude(height = 10) square([20, 10]);"})
    win.builder.set_history(True)
    QTest.qWait(100)
    ext = next(n for n in win.model.root.walk()
               if n.type == "linear_extrude")
    drag_feature.set_direction(win.model, ext, True)
    QTest.qWait(100)
    rows = _rows(win)
    assert not any(r.startswith("Mirror") for r in rows), rows
    mir = drag_feature.reversed_of(ext)
    assert mir is not None and "feature_order" not in mir.params
