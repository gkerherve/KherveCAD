# KherveCAD — GPL-3.0-or-later
"""Compare with drawing: the model's edges over a drawing's view, with
what only one of them has marked (the globe's floor, the hole between
two pipes: seen at once when laid over, missed side by side)."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("KHERVECAD_DISABLE_ENGINE", "1")

from PyQt5.QtCore import QLineF, Qt
from PyQt5.QtGui import QColor, QImage, QPainter, QPen
from PyQt5.QtWidgets import QApplication

PLATE = """$fn = 64;
difference() {
  cube([100, 60, 20]); // Plate
  translate([30, 30, %s]) cylinder(r = 12, h = 30); // Hole
}
"""
SCALE, OX, OY = 3.0, 220, 330            # px per mm, where (0, 0) lands


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def setup(app):
    from khervecad.mainwindow import MainWindow
    from khervecad.mcp_tools import McpToolExecutor
    win = MainWindow()
    ex = McpToolExecutor(win)
    yield win, ex
    win._dirty = False
    win.close()


def _build(ex, code):
    ex.execute("apply_code", {"code": code, "mode": "replace"})
    QApplication.processEvents()


def _sheet(win, path, view="Top", cut=None):
    """A drawing of the model on screen: black part lines, plus the
    coloured clutter a real sheet has (a dimension, hatching)."""
    from khervecad import drawing, drawing_overlay
    tris = drawing_overlay.model_tris(win)
    if cut:
        tris = drawing_overlay.cut_mesh(tris, view, cut)
    lines = drawing.view_lines(tris, view, hidden_lines=False)
    img = QImage(800, 520, QImage.Format_RGB32)
    img.fill(QColor("white"))
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor(20, 20, 20), 2))
    for a, b in lines["visible"]:
        p.drawLine(QLineF(OX + a[0] * SCALE, OY - a[1] * SCALE,
                          OX + b[0] * SCALE, OY - b[1] * SCALE))
    p.setPen(QPen(QColor(30, 110, 230), 2))        # a dimension line
    p.drawLine(OX, OY + 40, OX + 300, OY + 40)
    p.drawLine(OX + 150, OY - 200, OX + 150, OY + 40)
    p.setPen(QPen(QColor(220, 40, 40), 1))         # hatching
    for i in range(0, 300, 12):
        p.drawLine(OX + i, OY, OX + i + 40, OY - 40)
    p.end()
    img.save(path)
    u0, v0, u1, v1 = lines["bounds"]
    return [OX + u0 * SCALE - 15, OY - v1 * SCALE - 12,
            OX + u1 * SCALE + 14, OY - v0 * SCALE + 16]


def test_the_same_part_matches(setup, tmp_path):
    win, ex = setup
    _build(ex, PLATE % -1)
    path = str(tmp_path / "sheet.png")
    box = _sheet(win, path)
    out = ex.execute("compare_drawing", {"drawing": path, "view": "Top",
                                         "box": box, "width": 100,
                                         "height": 60})
    assert out["match"], out
    assert out["model_only_percent"] < 3
    assert out["drawing_only_percent"] < 5        # blue and red ignored
    assert out["axes"] == {"u": "+x", "v": "+y"}
    assert out["width_check"]["ok"] and out["height_check"]["ok"]
    assert abs(out["px_per_unit"] - SCALE) < 0.05


def test_a_hole_the_model_lacks_is_found_where_it_is(setup, tmp_path):
    win, ex = setup
    _build(ex, PLATE % -1)
    path = str(tmp_path / "sheet.png")
    box = _sheet(win, path)
    _build(ex, "cube([100, 60, 20]); // Plate\n")
    out = ex.execute("compare_drawing", {"drawing": path, "view": "Top",
                                         "box": box})
    assert not out["match"]
    assert out["drawing_only_percent"] > 12
    worst = out["differences"][0]
    assert worst["what"].startswith("drawing has")
    assert abs(worst["at"][0] - 30) < 20 and abs(worst["at"][1] - 30) < 20


def test_a_feature_the_drawing_lacks_is_red(setup, tmp_path):
    win, ex = setup
    _build(ex, "cube([100, 60, 20]); // Plate\n")
    path = str(tmp_path / "sheet.png")
    box = _sheet(win, path)
    _build(ex, PLATE % -1)
    out = ex.execute("compare_drawing", {"drawing": path, "view": "Top",
                                         "box": box})
    assert not out["match"]
    assert out["model_only_percent"] > 10
    assert out["differences"][0]["what"].startswith("model has")


def test_a_section_shows_a_floor_the_drawing_does_not_have(setup, tmp_path):
    """The snow globe's miss: a through hole drawn, a blind one built."""
    win, ex = setup
    cut = {"axis": "y", "at": 30}
    _build(ex, PLATE % -1)                         # hole right through
    path = str(tmp_path / "section.png")
    box = _sheet(win, path, "Front", cut)
    same = ex.execute("compare_drawing", {"drawing": path, "view": "Front",
                                          "box": box, "cut": cut})
    assert same["match"], same
    _build(ex, PLATE % 6)                          # a 6 mm floor left in
    out = ex.execute("compare_drawing", {"drawing": path, "view": "Front",
                                         "box": box, "cut": cut})
    assert not out["match"]
    floor = [d for d in out["differences"]
             if d["what"].startswith("model has")]
    assert floor and abs(floor[0]["at"][0] - 30) < 20


def test_without_a_box_it_returns_the_gridded_sheet(setup, tmp_path):
    win, ex = setup
    _build(ex, PLATE % -1)
    path = str(tmp_path / "sheet.png")
    _sheet(win, path)
    out = ex.execute("compare_drawing", {"drawing": path})
    assert out["size"] == [800, 520] and "box" in out["next"]


def test_a_cut_seen_edge_on_is_refused(setup, tmp_path):
    win, ex = setup
    _build(ex, PLATE % -1)
    path = str(tmp_path / "sheet.png")
    box = _sheet(win, path)
    out = ex.execute("compare_drawing", {
        "drawing": path, "view": "Top", "box": box,
        "cut": {"axis": "y", "at": 30}})
    assert "edge-on" in out["error"]


def test_window_compares_a_dragged_box(setup, tmp_path):
    from khervecad import drawing_overlay_ui
    win, ex = setup
    _build(ex, PLATE % -1)
    path = str(tmp_path / "sheet.png")
    box = _sheet(win, path)
    dialog = drawing_overlay_ui.open_window(win, path)
    dialog.view_combo.setCurrentText("Top")
    dialog.sheet.set_box(box)
    dialog.compare()
    assert dialog.facts and dialog.facts["match"]
    assert "match" in dialog.summary.text().lower()
    dialog.close()
