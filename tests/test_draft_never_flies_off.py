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
