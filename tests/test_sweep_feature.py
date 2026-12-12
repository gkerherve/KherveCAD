# KherveCAD - parametric CAD GUI on the OpenSCAD engine.
# Copyright (C) 2026  KherveTools.  GPL-3.0-or-later; see LICENSE.
"""Swept Boss from a profile sketch and a path sketch (the spiral
candlestick's bars, 26WC-033)."""
import math

from khervecad import analysis, mesh, sweep_feature
from khervecad.model import CadNode


def _doc():
    root = CadNode("root", "root")
    path = CadNode("union", "Sketch path")
    root.add(path)
    # 40 straight along +X, then a CCW 90 deg arc R20 up to (60, 20)
    path.add(CadNode("line", "Line", dict(x1=0.0, y1=0.0, x2=40.0, y2=0.0,
                                          width=0.5)))
    path.add(CadNode("line", "Arc", dict(x1=40.0, y1=0.0, x2=60.0, y2=20.0,
                                         width=0.5,
                                         bulge=math.tan(math.radians(22.5)))))
    path.add(CadNode("line", "Centerline", dict(x1=0, y1=-30, x2=0, y2=30,
                                                width=0.5, modifier="%")))
    # the profile on the plane x = 0 (local x -> Y, local y -> Z)
    prof = CadNode("union", "Sketch profile", dict(rx=90.0, rz=90.0))
    root.add(prof)
    prof.add(CadNode("rect", "Rectangle", dict(x=-2.0, y=-2.0, width=4.0,
                                               height=4.0)))
    return root, prof, path


def test_the_path_chain_joins_lines_and_arcs_and_skips_centerlines():
    root, prof, path = _doc()
    chain, closed = sweep_feature.path_chain(path)
    assert not closed
    ends = {tuple(round(c, 6) for c in chain[0]),
            tuple(round(c, 6) for c in chain[-1])}
    assert ends == {(0.0, 0.0, 0.0), (60.0, 20.0, 0.0)}


def test_the_swept_boss_weighs_section_times_length():
    root, prof, path = _doc()
    node, note = sweep_feature.build(None, prof, path)
    assert node is not None, note
    assert note == ""
    v = analysis.mass_properties(mesh.tessellate(node))["volume"]
    expect = 16 * (40 + 20 * math.pi / 2)
    assert abs(v - expect) / expect < 0.002, (v, expect)
    assert node.params[sweep_feature.KEY] == {"profile": "Sketch profile",
                                              "path": "Sketch path"}


def test_a_broken_path_is_refused():
    root, prof, path = _doc()
    path.children[1].params["x1"] = 45.0          # a gap
    node, why = sweep_feature.build(None, prof, path)
    assert node is None and "join" in why


def test_ends_a_solver_hair_apart_still_join():
    """The candlestick's path: the solver left a joint 0.0004 mm open,
    across a 0.001 rounding boundary — the Swept Boss said the pieces
    did not join."""
    root = CadNode("root", "root")
    path = CadNode("union", "Sketch path")
    root.add(path)
    path.add(CadNode("line", "Line", dict(x1=0.0, y1=0.0, x2=40.0004,
                                          y2=0.0, width=0.5)))
    path.add(CadNode("line", "Line 2", dict(x1=40.0006, y1=0.0, x2=40.0006,
                                            y2=30.0, width=0.5)))
    chain, closed = sweep_feature.path_chain(path)
    assert not closed
    assert math.dist(chain[0], (0, 0, 0)) < 1e-6
    assert math.dist(chain[-1], (40.0006, 30, 0)) < 1e-6
