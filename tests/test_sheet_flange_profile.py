"""The EL bracket 24-WC-46 as a sheet metal body (2026-12-12, the user:
"it needs to be done with the sheet metal — make it work"). Three things
the body could not do: an S-shaped contour (bends both ways: the
contour's face is INSIDE the bends turning away from the sheet), a
flange placed Bend Outside (the wall stands r beyond the strip's edge,
the strip not set back) and an Edit Flange Profile outline (the wall
hangs from the sloped panel with a horizontal bottom edge).

Copyright (C) 2026 Gwilherm Kerherve

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.
"""

import math

import pytest

from khervecad import sheet_body as sb

S55, C55 = math.sin(math.radians(55)), math.cos(math.radians(55))
# the strip's underside, at its virtual sharps (25 / 45 / 50 flats)
CONTOUR = [[0, 22], [28.1234, 22], [43.528, 0], [103.9827, 0],
           [113.6289, 36], [168.2328, 36]]
# Detail A in the wall flange's frame: x along the slope's edge, y away
# from where the bend ends
PROFILE = [17.6075, 42.8483, 32.5205, 21.5503, 17.4868, 11.0236,
           17.4868, 0, 0, 0, 0, 3.4869, -12.7011, 21.626]


def _box(panel, t=6.0):
    pts = [panel.frame.at(q) for q in panel.poly] + \
        [panel.frame.at(q, t) for q in panel.poly]
    return [(round(min(p[k] for p in pts), 2),
             round(max(p[k] for p in pts), 2)) for k in range(3)]


def _body(**extra):
    return sb.build(dict(contour=CONTOUR, width=60, thickness=6, radius=6,
                         k_factor=0.5, **extra))


def test_an_s_contour_keeps_its_flats():
    body = _body()
    assert not body.errors
    flats = [round(_box(p)[0][1] - _box(p)[0][0], 2) for p in body.panels]
    assert flats[0] == 25 and flats[2] == 45 and flats[4] == 50
    tris = sb.folded_tris(body)
    xs = [q[0] for t in tris for q in t]
    zs = [q[2] for t in tris for q in t]
    assert max(xs) == pytest.approx(168.2328, abs=1e-3)
    assert (min(zs), max(zs)) == pytest.approx((0, 42), abs=1e-3)


def test_bend_outside_and_a_flange_profile_make_the_wall_and_tab():
    body = _body(flanges=[[1, 1, 0, -90, 0, 0, 0, 0, 1], [5, 1, 39, 90]],
                 profiles=[[0] + PROFILE])
    assert not body.errors, body.errors
    wall, tab = body.panels[5], body.panels[6]
    # 6 beyond the strip's edge (y = 0), x 0..35.03, cut 12 above the
    # tab's virtual sharp at z = -23
    assert _box(wall) == [(0, 35.03), (-12, -6), (-11, 16)]
    assert _box(tab) == [(0, 26), (-45, -18), (-23, -17)]


def test_without_bend_outside_the_wall_is_flush_with_the_edge():
    body = _body(flanges=[[1, 1, 0, -90]], profiles=[[0] + PROFILE])
    assert _box(body.panels[5])[1] == (0, 6)
