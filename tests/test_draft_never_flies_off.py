# KherveCAD — Copyright (C) 2026 Gwilherm Kerherve. GPL-3.0-or-later.
"""Draft on a filleted, cut body: no vertex may fly off (the Round
Spacer, 2026-12-12). A fillet left a folded sliver facing the other way
beside its wall, the vertex solve asked n·Δ = d and -n·Δ = d at once,
the vertex went 50 m away and the view zoomed out to nothing, so no face
could be clicked."""

import math

from khervecad import draft

# the six side triangles round the vertex that flew (taken from the part)
V = (-56.832, -56.762, 28.209)
TRIS = [
    [(-59.176, -59.319, 0.0), (-56.611, -59.829, 0.0), V],
    [(-59.176, -59.319, 0.0), V, (-58.434, -56.436, 28.242)],
    [(-56.611, -59.829, 0.0), (-56.223, -56.883, 28.209), V],
    [(-58.434, -56.436, 28.242), V, (-58.284, -56.473, 28.212)],   # fold
    [(-58.284, -56.473, 28.212), V, (-56.15, -56.374, 30.42)],
    [V, (-56.223, -56.883, 28.209), (-56.15, -56.374, 30.42)],
]


def test_a_folded_sliver_does_not_send_a_vertex_away():
    out = draft.draft_tris(TRIS, 6, "top")
    limit = 3 * 37 * math.tan(math.radians(6)) + 1e-6
    for t0, t1 in zip(TRIS, out):
        for p, q in zip(t0, t1):
            assert math.dist(p, q) <= limit, (p, q)


def test_one_click_on_a_round_hole_drafts_the_whole_wall():
    """A pick on a hole's wall takes every facet of the wall, not one."""
    from khervecad import mesh, scadparse
    root = scadparse.parse_scad(
        "difference() { cube([100, 100, 30], center = true);"
        " cylinder(r = 30, h = 40, center = true, $fn = 48); }")[0]
    tris = [t[:3] for t in mesh.tessellate(root)]
    out = draft.draft_tris(tris, -6, "top", picks=[(30, 0, 0)])
    bottom = [q for t in out for q in t if abs(q[2] + 15) < 1e-6
              and math.hypot(q[0], q[1]) < 40]
    radii = [math.hypot(q[0], q[1]) for q in bottom]
    want = 30 - 30 * math.tan(math.radians(6))
    assert radii and max(radii) < 30 - 1, radii           # all moved in
    assert min(radii) > want - 0.2
    outer = [q for t in out for q in t if abs(q[0]) > 49]
    assert all(abs(abs(q[0]) - 50) < 1e-6 for q in outer)  # box untouched
