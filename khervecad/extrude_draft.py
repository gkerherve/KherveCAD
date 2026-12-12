# KherveCAD - easy CAD GUI on the OpenSCAD engine.
# Copyright (C) 2026 Gwilherm Kerherve. GPL-3.0-or-later; see LICENSE.
"""A TRUE per-face draft on a Linear extrude (2026-12-12, the user's
Round Spacer: "6° DRAFT ON HOLE", "6° DRAFT ON TOOTH TYP").

The Extrude window's Draft used to shrink the whole profile by ONE scale,
exact only for a centred circle or square. SolidWorks moves every side
face by the same angle: a hole's wall leans in, the teeth standing into
it lean OUT, each tip leans in. Draft moved only the points of the part
(draft.py) and folded where a growing tooth swallowed wall points.

Here the profile is what it is made of. A Regions pick (or a sketch of
plain shapes) is the intersection of the shapes it lies in minus the
shapes around it; for CONVEX shapes (circles, rectangles, convex
polygons, sketch-pattern copies of them) the drafted solid is exact:

    erode(A ∩ B ∖ C) = erode(A) ∩ erode(B) ∖ dilate(C)

and a convex shape whose sides move by z·tan(angle) is the intersection
of tilted half-spaces — one Manifold box trimmed by one plane per side.
The sides stay flat, the corners sharp, nothing folds. Anything else
(lines, arcs, concave outlines) returns None and the uniform scale is
used as before.

Positive angle = the profile narrows going away from the sketch (the
side faces lean in), as the Extrude window's Draft has always meant.
"""

from __future__ import annotations

import math

#: two outlines this close are the same corner (mm)
_EPS = 1e-9


def _convex(loop):
    """*loop* (CCW) is convex."""
    n = len(loop)
    if n < 3:
        return False
    sign = 0
    for i in range(n):
        ax, ay = loop[i]
        bx, by = loop[(i + 1) % n]
        cx, cy = loop[(i + 2) % n]
        cr = (bx - ax) * (cy - by) - (by - ay) * (cx - bx)
        if abs(cr) < 1e-12:
            continue
        s = 1 if cr > 0 else -1
        if sign and s != sign:
            return False
        sign = s
    return sign != 0


def _ccw(loop):
    a = sum(loop[i][0] * loop[(i + 1) % len(loop)][1] -
            loop[(i + 1) % len(loop)][0] * loop[i][1]
            for i in range(len(loop)))
    return list(loop) if a > 0 else list(reversed(loop))


def _shape_loops(shape, env):
    """The convex CCW outlines of one sketch shape (a pattern gives one
    per copy), or None when it has a concave or open one."""
    from .mesh import collect_outlines
    if shape.type == "line":
        return None
    loops = [o for o in collect_outlines(shape, env) if len(o) >= 3]
    if not loops:
        return None
    loops = [_ccw(o) for o in loops]
    return loops if all(_convex(o) for o in loops) else None


def regions_of(ext, env=None):
    """[(in loops, out loops)] — each picked area of *ext*'s profile as
    the convex outlines it lies in and the convex outlines around it, or
    None when the profile is not made of convex shapes."""
    env = dict(env or {})
    kids = [c for c in ext.children if c.type != "assign"]
    if len(kids) != 1:
        return None
    prof = kids[0]
    if prof.type == "regions":
        if prof.params.get("flip") or prof.params.get("fuse"):
            return None
        from . import regions2d
        from . import sketch_regions as sr
        shapes = regions2d.shapes(prof)
        loops = [_shape_loops(s, env) for s in shapes]
        if any(lp is None for lp in loops):
            return None
        face_list = sr.faces(shapes, any_state=True)
        insides = prof.params.get("inside") or []
        out = []
        for k, p in enumerate(prof.params.get("seeds") or []):
            want = insides[k] if k < len(insides) else None
            i = sr._match(face_list, (float(p[0]), float(p[1])), want)
            if i is None:
                return None
            inside = set(face_list[i][2])
            ins = [lp for j in inside for lp in loops[j]]
            if any(len(loops[j]) != 1 for j in inside):
                return None       # erosion does not split over a union
            outs = [lp for j, ls in enumerate(loops) if j not in inside
                    for lp in ls]
            if not ins:
                return None
            out.append((ins, outs))
        return out or None
    from .model import SHAPE_2D
    if prof.category == SHAPE_2D:
        loops = _shape_loops(prof, env)
        if loops is None or len(loops) != 1:
            return None
        return [(loops, [])]
    return None


def _convex_solid(loop, rate, z0, z1):
    """The convex prism over *loop* whose sides move OUT by rate·z (rate
    < 0 = in) between z0 and z1, as a Manifold."""
    import manifold3d as m
    xs = [p[0] for p in loop]
    ys = [p[1] for p in loop]
    grow = abs(rate) * max(abs(z0), abs(z1)) + 1.0
    lo = (min(xs) - grow, min(ys) - grow, z0)
    size = (max(xs) - min(xs) + 2 * grow, max(ys) - min(ys) + 2 * grow,
            z1 - z0)
    body = m.Manifold.cube(size).translate(lo)
    n = len(loop)
    for i in range(n):
        ax, ay = loop[i]
        bx, by = loop[(i + 1) % n]
        ex, ey = bx - ax, by - ay
        length = math.hypot(ex, ey)
        if length < _EPS:
            continue
        nx, ny = ey / length, -ex / length         # outward (CCW loop)
        c = nx * ax + ny * ay
        # keep  nx x + ny y - rate z <= c   ->   (-nx, -ny, rate)·p >= -c
        v = (-nx, -ny, rate)
        k = math.sqrt(v[0] ** 2 + v[1] ** 2 + v[2] ** 2)
        body = body.trim_by_plane((v[0] / k, v[1] / k, v[2] / k), -c / k)
    return body


def drafted(ext, angle, z0, z1, env=None):
    """The drafted extrude between z0 and z1 (its own frame, the sketch at
    z = 0) as a Manifold, or None when the profile cannot be drafted
    face by face."""
    try:
        import manifold3d as m     # noqa: F401
    except Exception:
        return None
    areas = regions_of(ext, env)
    if not areas or z1 - z0 <= 0:
        return None
    t = math.tan(math.radians(float(angle)))
    whole = None
    for ins, outs in areas:
        piece = None
        for lp in ins:
            s = _convex_solid(lp, -t, z0, z1)     # the area narrows
            piece = s if piece is None else piece ^ s
        for lp in outs:
            piece = piece - _convex_solid(lp, t, z0, z1)   # islands grow
        whole = piece if whole is None else whole + piece
    if whole is None or whole.is_empty():
        return None
    return whole


def drafted_tris(ext, angle, z0, z1, env=None):
    """Triangles (CCW, outward) of :func:`drafted`, or None."""
    solid = drafted(ext, angle, z0, z1, env)
    if solid is None:
        return None
    mesh = solid.to_mesh()
    pts = mesh.vert_properties
    out = []
    for a, b, c in mesh.tri_verts:
        out.append((tuple(float(v) for v in pts[a][:3]),
                    tuple(float(v) for v in pts[b][:3]),
                    tuple(float(v) for v in pts[c][:3])))
    return out


def exact(ext, env=None):
    """True when *ext*'s profile drafts face by face."""
    try:
        return regions_of(ext, env) is not None
    except Exception:
        return False


# ------------------------------------------------------------ OpenSCAD
HELPER = """\
module kcad_drafted_extrude(height = 10, draft = 0, reverse = false,
                            center = false, height2 = 0,
                            points = [], faces = []) {
    // a linear extrude whose every side leans by `draft` degrees,
    // worked out by KherveCAD (extrude_draft.py); the sketch inside is
    // kept for re-import and not drawn
    if (reverse) mirror([0, 0, 1]) polyhedron(points, faces);
    else polyhedron(points, faces);
}"""


def used(root) -> bool:
    return any(n.type == "linear_extrude" and n.params.get("draft")
               and exact(n) for n in root.walk())


def statement(ext, fmt):
    """`kcad_drafted_extrude(...)` for a drafted extrude, or None."""
    from . import bake, mesh
    p = ext.params
    if not p.get("draft") or p.get("twist"):
        return None
    env = bake._codegen_env(ext)
    if not exact(ext, env):
        return None
    try:
        tris = mesh.linear_extrude_mesh(ext, env)
        points, faces = bake.to_polyhedron(tris)
    except Exception:
        return None
    args = [f"height = {fmt(p['height'])}", f"draft = {fmt(p['draft'])}"]
    if p.get("reverse"):
        args.append("reverse = true")
    if p.get("center"):
        args.append("center = true")
    if p.get("height2"):
        args.append(f"height2 = {fmt(p['height2'])}")
    return (f"kcad_drafted_extrude({', '.join(args)},\n"
            f"    points = {bake._rows_wrapped(points, fmt)},\n"
            f"    faces = {bake._rows_wrapped(faces, fmt)})")


def build(parser, positional, named):
    """The importer: the Linear extrude back, with its draft (the points
    are recomputed from the sketch inside, never read back)."""
    from .model import CadNode, NODE_TYPES
    from .scadparse import _num
    d = NODE_TYPES["linear_extrude"]["params"]

    def flag(k):
        v = named.get(k, False)
        return v is True or v == "true"
    params = dict(height=_num(named.get("height", d["height"]), d["height"]),
                  twist=0.0, scale=1.0, center=flag("center"), segments=0,
                  draft=_num(named.get("draft", 0.0), 0.0))
    if flag("reverse"):
        params["reverse"] = True
    h2 = _num(named.get("height2", 0.0), 0.0)
    if h2:
        params["height2"] = h2
    return CadNode("linear_extrude", "Linear extrude", params)
