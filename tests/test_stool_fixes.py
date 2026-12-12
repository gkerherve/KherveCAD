"""Fixes found building Too Tall Toby's 25-WC-30 Special Stool by mouse.

Copyright (C) 2026 Gwilherm Kerherve

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.
"""
from khervecad import sketch_regions
from khervecad.model import DocumentModel


def _stool_sketch():
    m = DocumentModel()
    g = m.add_node("union")
    poly = m.add_node("polygon", dict(points=[
        [0, 0], [225, 0], [198.258875, 201.332839], [0, 175]]), parent=g)
    a = m.add_node("line", dict(x1=8, y1=0, x2=8, y2=167.99), parent=g)
    b = m.add_node("line", dict(x1=8, y1=167.99, x2=199.33, y2=193.27),
                   parent=g)
    return m, [poly, a, b]


def test_lines_splitting_an_outline_ask_which_area():
    """Selected outline + inner lines: the strip and the panel lie side
    by side, so Extruded Boss must ask (it took the whole outline)."""
    _m, shapes = _stool_sketch()
    faces = sketch_regions.faces(shapes)
    keep = sketch_regions.solid_faces(shapes, faces)
    assert len(keep) == 2
    assert sketch_regions._dividing_line(shapes, faces, keep)


def test_two_apart_rectangles_still_extrude_at_once():
    m = DocumentModel()
    g = m.add_node("union")
    r1 = m.add_node("rect", dict(x=0, y=0, width=10, height=10), parent=g)
    r2 = m.add_node("rect", dict(x=20, y=0, width=10, height=10), parent=g)
    faces = sketch_regions.faces([r1, r2])
    keep = sketch_regions.solid_faces([r1, r2], faces)
    assert not sketch_regions._dividing_line([r1, r2], faces, keep)


def test_a_face_sketch_cut_opens_its_window():
    """Leaving a Cut sketch cuts AND opens the Extruded Cut window, as
    a Boss does, so its end condition can be chosen (the stool's bite)."""
    from PyQt5.QtWidgets import QApplication
    from khervecad import cut_feature
    from khervecad.mainwindow import MainWindow
    app = QApplication.instance() or QApplication([])
    win = MainWindow()
    try:
        m = win.model
        part = m.add_node("cube", dict(width=40, depth=40, height=10),
                          parent=m.root)
        group = m.add_node("union", {}, parent=m.root, name="Sketch")
        group.params[cut_feature.KEY] = "extruded_cut"
        group.params.update(z=10.0)
        m.add_node("circle", dict(x=20, y=20, radius=5), parent=group)
        win._cut_parts = {id(group): part}
        app.processEvents()
        assert cut_feature.finish(win, group) is not None
        app.processEvents()
        panel = getattr(win, "_extrude_panel", None)
        assert panel is not None and panel.isVisible()
    finally:
        win._dirty = False
        win.close()


def test_a_slot_end_says_radius():
    from khervecad import sketch_constrain_ui as ui
    m = DocumentModel()
    slot = m.add_node("line", dict(x1=0, y1=0, x2=20, y2=0, width=15))
    circle = m.add_node("circle", dict(radius=5))
    assert ui._slot_end((slot, "a2", "circle"))
    assert not ui._slot_end((circle, "o", "circle"))
