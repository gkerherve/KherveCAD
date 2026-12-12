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
