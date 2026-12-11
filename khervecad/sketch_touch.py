# KherveCAD — Copyright (C) 2026 Gwilherm Kerherve
# This program is free software: you can redistribute it and/or modify it
# under the terms of the GNU General Public License v3 or later.
"""Relations a new sketch shape gets by where it was drawn (2026-10-31,
the user: a slot's end drawn on a rectangle's side came off it at the
first Smart Dimension). As SolidWorks does: a point drawn ON another
shape's point becomes Coincident, a point drawn on its side, line or
circle becomes Point on curve ("On Edge") — and a point drawn at the
MIDDLE of a straight side or line becomes Midpoint, so it stays in the
middle when the side changes (2026-11-10, the user: a circle locked on
the middle of a rectangle's side; it only slid along the side)."""
import math

from . import sketch_constraints as sc

TOL = 1e-4                              # mm: snapped points are exact


def _points(node):
    t = node.type
    if t == "line":
        return ["p1", "p2"]
    if t == "circle":
        return ["c"]
    if t == "rect":
        # (no centre: a corner rectangle has no centre point in
        # SolidWorks, and a circle drawn there tied the two together)
        return ["v0", "v1", "v2", "v3"]
    if t == "polygon":
        return ["v%d" % i for i in range(len(node.params.get("points")
                                              or []))]
    return []


def _at_middle(p, a, b):
    m = ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)
    return math.hypot(p[0] - m[0], p[1] - m[1]) < TOL


def _curves(node):
    t = node.type
    if t == "line":
        if node.params.get("bulge"):    # an arc: not a straight line
            return []
        return ["l"]
    if t == "circle":
        # a sketch POINT (an origin's dot) is a point, never a curve to
        # land on: the Ø30 drawn on Origin 2 went On its 0.25 mm rim and
        # stood a quarter of a millimetre off (2026-11-11, the user)
        from .view2d import is_sketch_point
        if is_sketch_point(node):
            return []
        return [] if node.params.get("angle", 360) not in (360, 360.0) \
            else ["o"]
    if t == "rect":
        return ["e0", "e1", "e2", "e3"]
    if t == "polygon":
        return ["e%d" % i for i in range(len(node.params.get("points")
                                              or []))]
    return []


def _on_segment(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    n2 = dx * dx + dy * dy
    if n2 < 1e-12:
        return False
    t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n2
    if t < -1e-6 or t > 1 + 1e-6:
        return False
    return abs(dx * (p[1] - a[1]) - dy * (p[0] - a[0])) / math.sqrt(n2) \
        < TOL


def found(container, node):
    """[(kind, refs)] the drawing shows for ``node``'s points."""
    if node.type not in sc.SHAPES or node.parent is not container:
        return []
    have = set()
    for r in sc.rows(container):
        have.add((r["kind"], tuple(sorted(r["refs"]))))
    out = []
    for name in _points(node):
        me = sc.ref_of(container, node, name)
        p = sc._point(node, name, {})
        for other in container.children:
            if other is node or other.type not in sc.SHAPES or \
                    other.params.get("modifier") == "*":
                continue
            hit = None
            for on in _points(other):
                try:
                    q = sc._point(other, on, {})
                except (KeyError, ValueError, IndexError):
                    continue
                if math.hypot(p[0] - q[0], p[1] - q[1]) < TOL:
                    hit = ("coincident", [me, sc.ref_of(container,
                                                        other, on)])
                    break
            if hit is None:
                for cn in _curves(other):
                    try:
                        if cn == "o":
                            c, r = sc._circle(other, cn, {})
                            ok = abs(math.hypot(p[0] - c[0], p[1] - c[1])
                                     - r) < TOL
                        else:
                            seg = sc._line(other, cn, {})
                            ok = _on_segment(p, *seg)
                    except (KeyError, ValueError, IndexError):
                        continue
                    if ok:
                        kind = "midpoint" if cn != "o" and \
                            _at_middle(p, *seg) else "point_on"
                        hit = (kind, [me, sc.ref_of(container, other, cn)])
                        break
            if hit and (hit[0], tuple(sorted(hit[1]))) not in have:
                have.add((hit[0], tuple(sorted(hit[1]))))
                out.append(hit)
    # a straight line closing an arc end to end (a half disc to revolve)
    # keeps the arc's centre ON it: typing the radius then moves the
    # ends, as in SolidWorks, instead of bending the arc past a half
    # circle (2026-12-11, the snow globe's R55 seat closed at 119)
    for line, arc in _closing_pairs(container, node):
        hit = ("point_on", [sc.ref_of(container, arc, "c"),
                            sc.ref_of(container, line, "l")])
        if (hit[0], tuple(sorted(hit[1]))) not in have:
            have.add((hit[0], tuple(sorted(hit[1]))))
            out.append(hit)
    return out


def _ends(node):
    return sc._point(node, "p1", {}), sc._point(node, "p2", {})


def _closing_pairs(container, node):
    """(straight line, arc) pairs, one of them ``node``, sharing both
    ends, the arc's centre on the line."""
    if node.type != "line":
        return []
    out = []
    for other in container.children:
        if other is node or other.type != "line" or \
                other.params.get("modifier") == "*":
            continue
        line, arc = (node, other) if not node.params.get("bulge") \
            else (other, node)
        if line.params.get("bulge") or not arc.params.get("bulge"):
            continue
        try:
            a, b = _ends(line)
            c, d = _ends(arc)
            (cx, cy), _r = sc._circle(arc, "o", {})
        except (KeyError, ValueError, IndexError, TypeError):
            continue
        same = (math.dist(a, c) < TOL and math.dist(b, d) < TOL) or \
            (math.dist(a, d) < TOL and math.dist(b, c) < TOL)
        if same and _on_segment((cx, cy), a, b):
            out.append((line, arc))
    return out


def relate(model, node):
    """Add what ``found`` sees for a new shape (or the shapes of a new
    group, e.g. a Polyline). Returns how many relations were added."""
    shapes = [node] if node.type in sc.SHAPES else \
        [c for c in node.children if c.type in sc.SHAPES]
    added = 0
    for shape in shapes:
        container = shape.parent
        if container is None:
            continue
        for kind, refs in found(container, shape):
            try:
                sc.add(model, container, kind, refs)
                added += 1
            except (ValueError, KeyError):   # a conflict: leave it
                pass
    return added
