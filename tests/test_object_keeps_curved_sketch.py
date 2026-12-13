# KherveCAD - easy CAD GUI on the OpenSCAD engine.
# Copyright (C) 2026 Gwilherm Kerherve. GPL-3.0-or-later; see LICENSE.
"""Moving a part's features into an Object keeps it the same: the
slot's sketch stands on a ROUND boss's top and was turned onto a facet
beside it (2026-12-13, the user's fork clevis)."""
import os

from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

HERE = os.path.dirname(__file__)


def test_make_object_keeps_the_fork_clevis():
    QApplication.instance() or QApplication([])
    from khervecad.mainwindow import MainWindow
    from khervecad.mcp_tools import McpToolExecutor
    win = MainWindow()
    win.resize(1400, 900)
    win.show()
    ex = McpToolExecutor(win)
    ex.execute("open_document",
               {"path": os.path.join(HERE, "data", "fork_clevis.kcad")})
    QTest.qWait(800)
    before = ex.execute("mass_properties", {})["volume_mm3"]
    ids = [n.id for n in win.model.root.children
           if n.name.startswith("Cut-Extrude")]
    out = ex.execute("make_object", {"ids": ids, "name": "Fork clevis"})
    assert "error" not in out, out
    QTest.qWait(1500)
    after = ex.execute("mass_properties", {})["volume_mm3"]
    assert abs(after - before) < 1.0, (before, after)
    slot = [n for n in win.model.root.walk()
            if n.name == "Cut sketch" and n.params.get("z") == 52.0]
    assert slot and slot[0].params.get("rx", 0) == 0
    win._dirty = False
    win.close()
