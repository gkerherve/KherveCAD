# KherveCAD — GPL-3.0-or-later
"""Mass by feature: what each boss, cut and hole adds or removes, found
by leaving it out — and the document is left exactly as it was."""
import math
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("KHERVECAD_DISABLE_ENGINE", "1")

from PyQt5.QtWidgets import QApplication

PART = """$fn = 96;
difference() {
  union() {
    cube([100, 60, 10]); // Plate
    translate([50, 30, 10]) cylinder(r = 15, h = 20); // Boss
  }
  translate([50, 30, -1]) cylinder(r = 5, h = 40); // Bore
  for (x = [10, 90]) translate([x, 10, -1]) cylinder(r = 3, h = 12); // Bolt holes
}
"""


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def setup(app):
    from khervecad.mainwindow import MainWindow
    from khervecad.mcp_tools import McpToolExecutor
    win = MainWindow()
    ex = McpToolExecutor(win)
    ex.execute("apply_code", {"code": PART, "mode": "replace"})
    yield win, ex
    win._dirty = False
    win.close()


def _row(out, name):
    return [f for f in out["features"] if f["feature"] == name][0]


def test_each_feature_gets_its_own_grams(setup):
    _win, ex = setup
    out = ex.execute("mass_by_feature", {"density_kg_m3": 2700})
    plate, boss = _row(out, "Plate"), _row(out, "Boss")
    bore, bolts = _row(out, "Bore"), _row(out, "Bolt holes")
    assert plate["effect"] == boss["effect"] == "adds"
    assert bore["effect"] == bolts["effect"] == "removes"
    # the bore runs through plate and boss: 30 long, r 5
    assert bore["volume_mm3"] == pytest.approx(-math.pi * 25 * 30, rel=0.01)
    assert bolts["volume_mm3"] == pytest.approx(-2 * math.pi * 9 * 10,
                                                rel=0.01)
    assert bore["mass_g"] == pytest.approx(bore["volume_mm3"] * 2.7e-3,
                                           abs=0.01)
    # largest effect first, and no row for the part as a whole
    sizes = [abs(f["volume_mm3"]) for f in out["features"]]
    assert sizes == sorted(sizes, reverse=True)
    assert all(abs(f["percent"]) < 99 for f in out["features"])


def test_rows_above_the_tolerance_are_named(setup):
    _win, ex = setup
    out = ex.execute("mass_by_feature", {"density_kg_m3": 2700,
                                         "tolerance_g": 2})
    assert "Bore" in out["check_first"]          # 6.4 g
    assert "Bolt holes" not in out["check_first"]  # 1.5 g
    assert _row(out, "Bore")["times_tolerance"] > 3


def test_the_document_is_left_as_it_was(setup):
    win, ex = setup
    QApplication.processEvents()             # apply_code's own undo step
    before = win.model.to_scad()
    steps = win.model.undo_stack.count()
    win._dirty = False
    ex.execute("mass_by_feature", {})
    QApplication.processEvents()
    assert win.model.to_scad() == before
    assert win.model.undo_stack.count() == steps
    assert not win._dirty
    assert all(n.visible for n in win.model.root.walk()
               if n.type in ("cube", "cylinder", "for_loop"))


def test_a_fillet_row_is_what_the_rounding_took(app):
    from khervecad import feature_mass
    from khervecad.mainwindow import MainWindow
    from khervecad.mcp_tools import McpToolExecutor
    win = MainWindow()
    ex = McpToolExecutor(win)
    ex.execute("apply_code", {"code": "cube([40, 40, 10]); // Block\n",
                              "mode": "replace"})
    cube = [n for n in win.model.root.walk() if n.type == "cube"][0]
    ex.execute("fillet_edges", {"node_id": cube.id, "radius": 4,
                                "chains": [0]})
    QApplication.processEvents()
    rows = feature_mass.report(win)["features"]
    fillet = [r for r in rows if r["type"] == "fillet"]
    assert fillet and fillet[0]["effect"] == "removes"
    assert 0 < -fillet[0]["volume_mm3"] < 400
    win._dirty = False
    win.close()


def test_window_lists_the_rows_and_selects_the_feature(setup):
    from khervecad import feature_mass_ui
    win, _ex = setup
    dialog = feature_mass_ui.open_window(win)
    names = [dialog.table.item(r, 0).text().strip()
             for r in range(dialog.table.rowCount())]
    assert {"Plate", "Boss", "Bore", "Bolt holes"} <= set(names)
    dialog.table.selectRow(names.index("Bore"))
    QApplication.processEvents()
    picked = win.builder.active_tree().selected_nodes()
    assert picked and picked[0].type in ("cylinder", "translate")
    dialog.close()
