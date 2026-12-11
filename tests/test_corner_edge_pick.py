# KherveCAD — GPL-3.0-or-later
"""A click exactly on a concave corner of two overlapping solids takes
the EDGE (2026-12-11). The base's top runs on under the wall with no
edge at the corner, so when the hit landed on it the click became a
face pick, while a hair up the wall took the edge."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from khervecad import anchors, mesh, scadparse

CODE = ("cube([40, 20, 10]); // Base\n"
        "translate([0, 0, 10]) cube([30, 20, 30]); // Wall\n")


def _tris():
    root = scadparse.parse_scad(CODE)
    root = root[0] if isinstance(root, tuple) else root
    return [list(map(list, t[:3])) for t in mesh.tessellate(root)]


def _hit_on_base_top(tris, point):
    """The base's top triangle under *point* (the tie the view lost)."""
    for i, t in enumerate(tris):
        if all(abs(v[2] - 10) < 1e-9 for v in t) and \
                anchors._tri_normal(t)[2] > 0.9 and \
                max(v[0] for v in t) > 30.5:
            if anchors._in_triangle(point, t):
                return i
    raise AssertionError("no base-top triangle under the point")


def test_a_click_on_the_corner_takes_the_wall_edge():
    tris = _tris()
    point = [30.0, 10.0, 10.0]
    desc = anchors.describe_pick(tris, _hit_on_base_top(tris, point),
                                 point, tol=0.8)
    assert desc["kind"] == "edge", desc["kind"]
    xs = {round(p[0], 6) for p in desc["seg"]}
    zs = {round(p[2], 6) for p in desc["seg"]}
    assert xs == {30.0} and zs == {10.0}           # the corner line


def test_a_click_on_the_open_base_top_is_still_the_face():
    tris = _tris()
    point = [35.0, 10.0, 10.0]                     # 5 mm from the wall
    desc = anchors.describe_pick(tris, _hit_on_base_top(tris, point),
                                 point, tol=0.8)
    assert desc["kind"] == "face"
