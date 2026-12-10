# KherveCAD — GPL-3.0-or-later
"""toby_check: no competition mass until the ledger, the materials and a
hand estimate are in, and the estimate agrees (the 26-WF-01 globe)."""
import math
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("KHERVECAD_DISABLE_ENGINE", "1")

from PyQt5.QtGui import QColor, QImage
from PyQt5.QtWidgets import QApplication


GLOBE = """$fn = 96;
difference() { sphere(r = 55); sphere(r = 52); } // Globe
"""
SHELL = 4 / 3 * math.pi * (55 ** 3 - 52 ** 3)


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def setup(app, tmp_path):
    from khervecad.mainwindow import MainWindow
    from khervecad.mcp_tools import McpToolExecutor
    win = MainWindow()
    ex = McpToolExecutor(win)
    ex.execute("apply_code", {"code": GLOBE, "mode": "replace"})
    node = [n for n in ex.execute("list_tree", {"depth": 3})["nodes"]
            if n["type"] == "difference"]
    nid = node[0]["id"] if node else None
    if nid is None:
        tree = ex.execute("list_tree", {"depth": 4})["nodes"][0]["nodes"]
        nid = [n for n in tree if n["type"] == "difference"][0]["id"]
    sheet = QImage(200, 120, QImage.Format_ARGB32)
    sheet.fill(QColor("white"))
    path = str(tmp_path / "sheet.png")
    sheet.save(path)
    yield ex, nid, path
    win._dirty = False
    win.close()


def _call(ex, nid, path, hand, used="sphere radius"):
    return ex.execute("toby_check", {
        "drawing": path,
        "ledger": [{"text": "Ø110", "used_as": "outside"},
                   {"text": "3", "used_as": used}],
        "bodies": [{"node_id": nid, "name": "Globe", "material": "ABS",
                    "density_kg_m3": 1020, "hand_volume_mm3": hand}]})


def test_refuses_an_unused_ledger_row(setup):
    ex, nid, path = setup
    assert "Not placed" in _call(ex, nid, path, SHELL, used="")["error"]


def test_refuses_a_missing_material(setup):
    ex, nid, path = setup
    out = ex.execute("toby_check", {
            "drawing": path, "ledger": [{"text": "3", "used_as": "wall"}],
            "bodies": [{"node_id": nid, "density_kg_m3": 1020,
                        "hand_volume_mm3": SHELL}]})
    assert "material" in out["error"]


def test_a_hand_estimate_that_disagrees_gets_no_mass(setup):
    ex, nid, path = setup
    out = _call(ex, nid, path, SHELL * 1.06)
    assert out["passed"] is False and "total_mass_g" not in out


def test_agreeing_gives_the_mass_and_a_picture(setup):
    ex, nid, path = setup
    out = _call(ex, nid, path, SHELL)
    assert out["passed"] is True
    assert out["total_mass_g"] == pytest.approx(SHELL * 1.02e-3, rel=0.01)
    from khervecad.mcp_server import IMAGE_KEY
    assert out[IMAGE_KEY]
