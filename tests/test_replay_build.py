# KherveCAD - easy CAD GUI on the OpenSCAD engine.
# Copyright (C) 2026 Gwilherm Kerherve. GPL-3.0-or-later; see LICENSE.
"""replay_build shows a fast-mode part piece by piece, then restores it."""
import pytest
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

from khervecad import replay
from khervecad.mcp_tools import McpToolExecutor

@pytest.fixture
def window():
    QApplication.instance() or QApplication([])
    from khervecad.mainwindow import MainWindow
    w = MainWindow()
    yield w
    w._dirty = False
    w.close()


CODE = """
difference() {
  cube([60, 40, 6]);           // Plate
  translate([15, 20, -1]) cylinder(d = 6.5, h = 8);   // Hole 1
  translate([45, 20, -1]) cylinder(d = 6.5, h = 8);   // Hole 2
}
translate([0, 0, 6]) cube([6, 40, 54]);   // Leg
"""


def test_replay_hides_then_shows_each_piece(window):
    ex = McpToolExecutor(window)
    ex.execute("apply_code", {"code": CODE, "mode": "replace"})
    out = ex.execute("replay_build", {"step_ms": 100})
    assert out["pieces"] >= 4
    parts = window._replay[1]["parts"]
    assert not any(p.visible for p in parts)
    QTest.qWait(250)
    assert 0 < sum(p.visible for p in parts) < len(parts)
    QTest.qWait(100 * len(parts) + 400)
    assert not replay.running(window)
    assert all(p.visible for p in parts)


def test_stop_shows_everything(window):
    ex = McpToolExecutor(window)
    ex.execute("apply_code", {"code": CODE, "mode": "replace"})
    ex.execute("replay_build", {"step_ms": 5000})
    parts = window._replay[1]["parts"]
    ex.execute("replay_build", {"stop": True})
    assert all(p.visible for p in parts)
