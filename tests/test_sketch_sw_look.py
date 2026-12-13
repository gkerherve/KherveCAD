# KherveCAD - easy CAD GUI on the OpenSCAD engine.
# Copyright (C) 2026 Gwilherm Kerherve. GPL-3.0-or-later; see LICENSE.
"""Sketch mode drawn like SolidWorks (2026-12-13): a light part behind
the sketch, unfilled shapes, black dimensions, a white page and the
"Under Defined · Editing Sketch" status text."""
from PyQt5.QtGui import QColor
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QApplication
import pytest


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_part_behind_the_sketch_is_light(app):
    from khervecad import sketch_backdrop as sb
    out = sb.light_colours([None, ("#203040", 1.0, "Metal"),
                            ([0.1, 0.2, 0.3], 0.5)], 3)
    assert out[0][0] == sb.SW_PART
    dark = QColor(out[1][0])
    assert dark.lightness() > QColor("#203040").lightness() + 80
    assert out[1][1:] == (1.0, "Metal")
    assert QColor(out[2][0]).lightness() > 140 and out[2][1] == 0.5
    assert len(sb.light_colours(None, 4)) == 4


def test_sketch_shapes_are_not_filled(app):
    from khervecad.model import CadNode
    from khervecad.view2d import _shape_fill
    n = CadNode("rect", "R", dict(x=0, y=0, width=5, height=5))
    assert _shape_fill(n).style() == Qt.NoBrush


def test_dimensions_are_black(app):
    from khervecad import sketch_constrain_ui as scu
    assert QColor(scu.SW_DIM_INK).lightness() < 40


def test_status_words():
    from khervecad import sketch_status as ss
    assert ss.definedness({}) == "free"
    assert ss.definedness({1: "defined", 2: "free"}) == "free"
    assert ss.definedness({1: "defined"}) == "defined"
    assert ss.definedness({1: "defined", 2: "over"}) == "over"


def test_white_page_and_no_grid_while_sketching(app, monkeypatch):
    from khervecad import view2d
    from khervecad.mainwindow import MainWindow
    win = MainWindow()
    try:
        win.resize(1200, 800)
        win.show()
        monkeypatch.setattr(view2d, "_sw_sketching", lambda v: True)
        from khervecad import sketch_mode
        sketch_mode.enter(win)            # the 2D sketch on show
        from PyQt5.QtTest import QTest
        QTest.qWait(100)
        img = win.view2d.viewport().grab().toImage()
        c = QColor(img.pixel(img.width() // 3, img.height() // 3))
        assert (c.red(), c.green(), c.blue()) == (255, 255, 255)
    finally:
        win._dirty = False
        win.close()


def test_part_picture_is_paled(app):
    from PyQt5.QtGui import QImage
    from khervecad import sketch_backdrop as sb
    img = QImage(4, 4, QImage.Format_ARGB32)
    img.fill(QColor(60, 60, 60))
    img.setPixelColor(0, 0, QColor(0, 0, 0, 0))
    out = sb._pale(img).convertToFormat(QImage.Format_ARGB32)
    assert QColor(out.pixel(2, 2)).lightness() > 140
    assert QColor.fromRgba(out.pixel(0, 0)).alpha() == 0


def test_red_cross_discards_the_sketch_and_tick_keeps_it(app):
    from PyQt5.QtTest import QTest
    from khervecad import sketch_confirm
    from khervecad.mainwindow import MainWindow
    win = MainWindow()
    try:
        win.show()
        QTest.qWait(50)
        from khervecad import sketch_mode
        sketch_mode.enter(win)            # the 2D sketch on show
        QTest.qWait(50)
        c = sketch_confirm.corner(win)
        assert c.isVisible()
        win.model.add_node("circle", dict(x=0, y=0, radius=5))
        QTest.qWait(50)
        assert any(n.type == "circle" for n in win.model.root.walk())
        QTest.mouseClick(c.cancel, Qt.LeftButton)
        QTest.qWait(50)
        assert not any(n.type == "circle" for n in win.model.root.walk())
        sketch_confirm.begin(win)
        win.model.add_node("circle", dict(x=0, y=0, radius=5))
        QTest.qWait(50)
        QTest.mouseClick(c.ok, Qt.LeftButton)
        QTest.qWait(50)
        assert any(n.type == "circle" for n in win.model.root.walk())
    finally:
        win._dirty = False
        win.close()


def test_properties_list_and_add_relations_like_solidworks(app):
    from PyQt5.QtTest import QTest
    from PyQt5.QtWidgets import QGroupBox, QPushButton
    from khervecad import sketch_constraints as sc
    from khervecad.mainwindow import MainWindow
    win = MainWindow()
    try:
        m = win.model
        g = m.add_node("union", {})
        ln = m.add_node("line", dict(x1=0, y1=0, x2=10, y2=1), parent=g)
        win.properties.set_node(ln)
        boxes = {b.title(): b for b in win.properties.findChildren(QGroupBox)}
        assert "Existing Relations" in boxes and "Add Relations" in boxes
        horiz = [b for b in boxes["Add Relations"].findChildren(QPushButton)
                 if b.text() == "Horizontal"][0]
        QTest.mouseClick(horiz, Qt.LeftButton)
        assert [r["kind"] for r in sc.rows(g)] == ["horizontal"]
        assert abs(ln.params["y2"] - ln.params["y1"]) < 1e-6
    finally:
        win._dirty = False
        win.close()
