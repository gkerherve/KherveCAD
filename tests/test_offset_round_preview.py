# KherveCAD - parametric CAD GUI on the OpenSCAD engine.
# Copyright (C) 2026  KherveTools.  GPL-3.0-or-later; see LICENSE.
"""offset(r=...) rounds its corners in the preview, and a module used as
2D content keeps its own placement (26WC-033 spiral candlestick: a 5 x 5
bar with R1 edges, `module S() { offset(r = 1) square(3, center = true); }`
swept by rotate_extrude, weighed 1.9 % light)."""
import math

from khervecad import analysis, mesh, scadparse
from khervecad.model import CadNode


def _volume(src):
    root, _ = scadparse.parse_scad(src)
    return analysis.mass_properties(mesh.tessellate(root))["volume"]


ROUNDED = 25 - (4 - math.pi)        # 5 x 5 with R1 corners


def test_offset_r_rounds_the_corners():
    v = _volume("linear_extrude(10) offset(r = 1, $fn = 64) "
                "square(3, center = true);")
    assert abs(v - 10 * ROUNDED) < 0.1, v    # 64 segments


def test_offset_keeps_its_segments_through_code():
    root, _ = scadparse.parse_scad(
        "offset(r = 1, $fn = 64) square(3, center = true);")
    node = root.children[0]
    assert node.params.get("segments") == 64
    assert "$fn = 64" in node.to_scad() or "$fn=64" in node.to_scad()


def test_offset_delta_stays_sharp_and_stays_delta():
    src = "linear_extrude(10) offset(delta = 1) square(3, center = true);"
    assert abs(_volume(src) - 250) < 1e-6
    root, _ = scadparse.parse_scad(src)
    assert "delta" in root.children[0].children[0].to_scad()


def test_inward_offset_r_leaves_inner_corners_sharp():
    # r = -1 on a 5 x 5 square: a 3 x 3 square, corners sharp (OpenSCAD)
    v = _volume("linear_extrude(10) offset(r = -1) square(5, center = true);")
    assert abs(v - 90) < 1e-6, v


def test_a_module_placed_as_2d_content_keeps_its_placement():
    src = ("module S() { offset(r = 1, $fn = 64) square(3, center = true); }\n"
           "rotate_extrude(angle = 90, $fn = 360) translate([10, 0]) S();")
    v = _volume(src)
    expect = math.pi / 2 * 10 * ROUNDED
    assert abs(v - expect) / expect < 0.002, (v, expect)


def _unpaired(tris):
    from collections import Counter
    k = lambda p: tuple(round(c, 6) for c in p)
    edges = Counter()
    for a, b, c in tris:
        for u, v in ((a, b), (b, c), (c, a)):
            edges[(k(u), k(v))] += 1
    return sum(1 for (u, v), n in edges.items() if edges.get((v, u), 0) != n)


def test_a_partial_revolve_is_closed_and_weighs_the_same_anywhere():
    # its end caps were wound inside out: open, and its volume changed
    # with where it stood (1183 mm3 for 379 when moved 50 mm along x)
    base = ("rotate_extrude(angle = 90, $fn = 360) translate([10, 0]) "
            "square(3, center = true);")
    near, _ = scadparse.parse_scad(base)
    far, _ = scadparse.parse_scad("translate([50, 7, 3]) rotate([0, 0, 30]) "
                                  + base)
    tn, tf = mesh.tessellate(near), mesh.tessellate(far)
    assert _unpaired(tn) == 0
    vn = analysis.mass_properties(tn)["volume"]
    vf = analysis.mass_properties(tf)["volume"]
    assert abs(vn - math.pi / 2 * 10 * 9) < 0.05, vn
    assert abs(vf - vn) < 1e-6, (vn, vf)
