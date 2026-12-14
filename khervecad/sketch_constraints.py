"""Sketch constraints and driven dimensions (Qt-free), 2026-10-21.

The user pointed at SolidCraft (solidcraft.io, an open-source Rust CAD)
and asked for its constraint work in KherveCAD. This is our own
implementation of the same ideas, not a port: a damped Gauss-Newton
solver with degree-of-freedom feedback over the 2D shapes that are
already in the tree.

A constraint lives on the CONTAINER that holds the shapes (the document
root, an Object, a Group, an extrude...) as ``params["constraints"]``:
rows ``{"kind": ..., "refs": [...], "value": ...}``. A ref is
``"<child index>.<entity>"`` relative to that container — child indices
survive undo restores, where node ids are fresh — and the entities are

- line:    ``p1``, ``p2`` (ends), ``l`` (the line itself)
- rect:    ``v0`` .. ``v3`` (corners, counter-clockwise from the lower
           left), ``e0`` .. ``e3`` (edges: bottom, right, top, left),
           ``c`` (centre)
- circle:  ``c`` (centre), ``o`` (the circle itself)
- polygon: ``v<i>`` (vertices), ``e<i>`` (edge from v<i> to v<i+1>)

The unknowns are the shapes' own numeric params (line x1..y2, rect x y
width height, circle x y radius, polygon points); a param holding an
expression is a given, never moved. Solving writes the params back, so
the program stays plain OpenSCAD — constraints only decide the numbers.

Constraints (SolidCraft's list, plus point-on-curve and the dimensions
as constraints): coincident, horizontal, vertical, parallel,
perpendicular, tangent, equal, concentric, collinear, midpoint,
symmetric, fix, point_on; dimensions distance, hdistance, vdistance,
length, point_line (distance), radius, diameter, angle. A dimension's
value may be an expression of the document's variables ("w / 2").

`refresh` re-solves every constrained container after an edit, the
edited shape weighted heavily so the REST follows it (drag a line's end
and the parallel line turns with it). A constraint that cannot be met
together with the others is refused when added (`add` raises
`Conflict`) and the sketch is left as it was.

Copyright (C) 2026 Gwilherm Kerherve

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.
"""

import math

try:
    import numpy as np
except ImportError:                     # pragma: no cover
    np = None

KEY = "constraints"
SHAPES = ("line", "rect", "circle", "polygon")
TOL = 1e-6
OK_TOL = 1e-4      # mm: a sketch this close to its rows counts as solved
#: a singular value of the rows' Jacobian under this times the largest
#: is a freedom (finite-difference noise reaches ~1e-6)
RANK_TOL = 1e-5
MAX_ITER = 60
#: a shape pulled by a relation MOVES before it resizes (the user: a
#: square dimensioned from the plate's top was squashed, not moved)
SIZE_WEIGHT = 1e-5

#: kind -> (label, what to pick, takes a value)
KINDS = {
    "coincident": ("Coincident", ["point", "point"], False),
    "horizontal": ("Horizontal", ["line"], False),
    "vertical": ("Vertical", ["line"], False),
    # a side at 45° (or 135°) to the horizontal (2026-10-21, the user:
    # a 45° polygon side was marked H — there was no such relation)
    "diagonal": ("45°", ["line"], False),
    "parallel": ("Parallel", ["line", "line"], False),
    "perpendicular": ("Perpendicular", ["line", "line"], False),
    "tangent": ("Tangent", ["curve", "circle"], False),
    "equal": ("Equal", ["curve", "curve"], False),
    "concentric": ("Concentric", ["circle", "circle"], False),
    "collinear": ("Collinear", ["line", "line"], False),
    "midpoint": ("Midpoint", ["point", "line"], False),
    "symmetric": ("Symmetric", ["point", "point", "line"], False),
    "fix": ("Fix", ["point"], False),
    "point_on": ("Point on curve", ["point", "curve"], False),
    # a point kept on an edge of the PART under the sketch (the face or
    # the section outline): the row carries the edge, ``edge`` [ax, ay,
    # bx, by] in the sketch's frame (2026-10-27, the user's rectangle
    # drawn up to a face's edge came off it at the first dimension)
    "on_edge": ("On model edge", ["point"], False),
    "distance": ("Distance", ["point", "point"], True),
    "hdistance": ("Horizontal distance", ["point", "point"], True),
    "vdistance": ("Vertical distance", ["point", "point"], True),
    "length": ("Length", ["line"], True),
    "point_line": ("Point to line distance", ["point", "line"], True),
    "radius": ("Radius", ["circle"], True),
    "diameter": ("Diameter", ["circle"], True),
    # SolidWorks' arc length: the two ends of an arc, then the arc
    "arc_length": ("Arc length", ["line"], True),
    "angle": ("Angle", ["line", "line"], True),
}
#: H and V also take two points (SolidCraft's two-point alignment)
TWO_POINT = ("horizontal", "vertical")


class Conflict(ValueError):
    """A constraint that cannot hold together with the others."""


# ------------------------------------------------------------ variables
def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _is_model_outline(node):
    from . import sketch_section
    return sketch_section.is_section(node)


def _vars(node, slot=False, arc=False):
    """(param path, value) of a shape's free numbers. A path is a key,
    or (key, row, col) for polygon points. A line's width is free only
    when a row sizes its round end (*slot*): every plain line would
    otherwise count one more freedom."""
    p = node.params
    keys = {"line": ("x1", "y1", "x2", "y2") + (("width",) if slot
                                                 else ())
            # (an arc's bulge is free only under an Arc length)
            + (("bulge",) if arc else ()),
            "rect": ("x", "y", "width", "height"),
            "circle": ("x", "y", "radius")}.get(node.type)
    out = []
    if keys and node.type == "circle" and p.get("modifier") == "%" and \
            _num(p.get("radius")) and abs(float(p["radius"]) - 0.25) < 1e-9:
        # a sketch POINT (a 0.25 mm construction circle): its size is
        # not a freedom — a fully tied sketch read "1 degree left"
        keys = ("x", "y")
    if keys:
        out = [(k, float(p.get(k, 0.0))) for k in keys if _num(p.get(k))]
    elif node.type == "polygon" and _is_model_outline(node):
        # the part's own outline kept in the sketch (Model edges): it is
        # the MODEL, so nothing in it is free. Its corners were — a
        # dimension of 48 to the part's edge moved the edge 0.4 mm and
        # the sketch only 0.1
        return []
    elif node.type == "polygon":
        for i, pt in enumerate(p.get("points") or []):
            for j in (0, 1):
                if len(pt) > j and _num(pt[j]):
                    out.append((("points", i, j), float(pt[j])))
    return out


def _get(node, path):
    if isinstance(path, tuple):
        return node.params[path[0]][path[1]][path[2]]
    return node.params.get(path, 0.0)


def _set(node, path, value):
    value = round(float(value), 6)
    if isinstance(path, tuple):
        node.params[path[0]][path[1]][path[2]] = value
    else:
        node.params[path] = value


def _f(node, key, vals, default=0.0):
    """A param's current value: the solver's trial value, else the
    node's own number (an expression counts as 0 — it is never free)."""
    k = (node.id, key)
    if k in vals:
        return vals[k]
    v = node.params.get(key, default)
    if _num(v):
        return float(v)
    try:                         # a number written as text: a given size
        return float(v)
    except (TypeError, ValueError):
        return default


# ------------------------------------------------------------- entities
def entity(container, ref):
    """(node, entity name) for a ref, or raise KeyError."""
    idx, _, name = str(ref).partition(".")
    node = container.children[int(idx)]
    if node.type not in SHAPES:
        raise KeyError(ref)
    return node, name


def kind_of(node, name):
    """'point', 'line' or 'circle' for an entity name."""
    if name in ("p1", "p2", "c", "m") or name.startswith("v"):
        return "point"
    if name in ("l",) or name.startswith("e"):
        return "line"
    if name in ("o", "a1", "a2"):
        return "circle"
    raise KeyError(name)


def _point(node, name, vals):
    t = node.type
    if t == "line":
        if name == "p1":
            return _f(node, "x1", vals), _f(node, "y1", vals)
        if name == "p2":
            return _f(node, "x2", vals), _f(node, "y2", vals)
        if name == "m":                  # its midpoint (the user)
            return ((_f(node, "x1", vals) + _f(node, "x2", vals)) / 2,
                    (_f(node, "y1", vals) + _f(node, "y2", vals)) / 2)
        if name == "c":                  # an ARC's centre (a trimmed circle)
            g = _arc_of(node, vals)
            if g is not None:
                return g[0], g[1]
    if t == "circle" and name == "c":
        return _f(node, "x", vals), _f(node, "y", vals)
    if t == "rect":
        x, y = _f(node, "x", vals), _f(node, "y", vals)
        w, h = _f(node, "width", vals), _f(node, "height", vals)
        if name == "c":
            return x + w / 2, y + h / 2
        i = int(name[1:]) % 4
        return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)][i]
    if t == "polygon" and name.startswith("v"):
        pts = node.params.get("points") or []
        i = int(name[1:]) % len(pts)
        ox, oy = _f(node, "x", vals), _f(node, "y", vals)
        px = vals.get((node.id, ("points", i, 0)), pts[i][0])
        py = vals.get((node.id, ("points", i, 1)), pts[i][1])
        return ox + float(px), oy + float(py)
    raise KeyError(name)


def _line(node, name, vals):
    if node.type == "line" and name == "l":
        return _point(node, "p1", vals), _point(node, "p2", vals)
    if node.type in ("rect", "polygon") and name.startswith("e"):
        i = int(name[1:])
        n = 4 if node.type == "rect" else len(node.params["points"])
        return (_point(node, "v%d" % (i % n), vals),
                _point(node, "v%d" % ((i + 1) % n), vals))
    raise KeyError(name)


def _arc_of(node, vals):
    """(cx, cy, r) of a line with a bulge, or None for a straight one."""
    from . import sketch_arc
    b = vals.get((node.id, "bulge"), node.params.get("bulge", 0.0))
    try:
        b = float(b)
    except (TypeError, ValueError):
        return None
    g = sketch_arc.geometry(_f(node, "x1", vals), _f(node, "y1", vals),
                            _f(node, "x2", vals), _f(node, "y2", vals), b)
    return None if g is None else (g[0], g[1], g[2])


def _circle(node, name, vals):
    if node.type == "circle":
        return _point(node, "c", vals), _f(node, "radius", vals, 1.0)
    if node.type == "line" and name == "o":
        # an ARC: a circle trimmed keeps its Ø and centre relations
        g = _arc_of(node, vals)
        if g is not None:
            return (g[0], g[1]), g[2]
    if node.type == "line" and name in ("a1", "a2"):
        # a slot's round end: centred on that end, half its width
        # (SolidWorks' slot R from the end's centre, 2026-10-25)
        return (_point(node, "p" + name[1], vals),
                _f(node, "width", vals, 1.0) / 2.0)
    raise KeyError(name)


def _geom(container, ref, vals):
    node, name = entity(container, ref)
    k = kind_of(node, name)
    if k == "point":
        return k, _point(node, name, vals)
    if k == "line":
        return k, _line(node, name, vals)
    return k, _circle(node, name, vals)


# ------------------------------------------------------------ residuals
def _sub(a, b):
    return a[0] - b[0], a[1] - b[1]


def _len(v):
    return math.hypot(v[0], v[1])


def _unit(v):
    n = _len(v) or 1e-12
    return v[0] / n, v[1] / n


def _cross(a, b):
    return a[0] * b[1] - a[1] * b[0]


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1]


def _pl_dist(p, line):
    """Signed distance of p from the infinite line."""
    a, b = line
    return _cross(_unit(_sub(b, a)), _sub(p, a))


def arc_length(line, bulge):
    """Length of the arc over chord *line* with DXF *bulge* (tan of a
    quarter of its sweep); the chord itself when straight."""
    chord = _len(_sub(line[1], line[0]))
    theta = 4.0 * math.atan(abs(float(bulge or 0.0)))
    if theta < 1e-9:
        return chord
    return chord / (2.0 * math.sin(theta / 2.0)) * theta


def _rim(container, row, vals):
    """What a row's min / max arc conditions add to the distance between
    centres: ``row["rim"]`` {ref index: "min" | "max"} — to the NEAR side
    of that circle (minus its radius) or the FAR side (plus it)."""
    total = 0.0
    for i, cond in (row.get("rim") or {}).items():
        try:
            node, _name = entity(container, row["refs"][int(i)])
        except (KeyError, ValueError, IndexError):
            continue
        if node.type == "circle":
            r = _f(node, "radius", vals, 0.0)
        else:
            # an ARC (a line with a bulge): its own circle's radius — the
            # wire thimble's "35 TO TANGENT" runs to an R10 tip
            arc = _arc_of(node, vals) if node.type == "line" else None
            if arc is None:
                continue
            r = arc[2]
        total += r if cond == "max" else -r
    return total


def value_of(row, env=None):
    from . import expr
    v = row.get("value")
    if _num(v):
        return float(v)
    return float(expr.resolve(v, env or {}, 0.0))


def residuals(container, row, vals, env=None):
    """The equations one row asks to be zero."""
    kind = row["kind"]
    if row.get("driven"):
        return []                # it only measures (SolidWorks' driven)
    g = [_geom(container, r, vals) for r in row["refs"]]
    kinds = [k for k, _ in g]
    geo = [x for _, x in g]
    if kind == "coincident":
        d = _sub(geo[0], geo[1])
        return [d[0], d[1]]
    if kind in TWO_POINT:
        if kinds == ["line"]:
            a, b = geo[0]
        else:
            a, b = geo[0], geo[1]
        return [b[1] - a[1]] if kind == "horizontal" else [b[0] - a[0]]
    if kind == "diagonal":
        a, b = geo[0]
        dx, dy = b[0] - a[0], b[1] - a[1]
        length = math.hypot(dx, dy) or 1.0
        return [(dx * dx - dy * dy) / length]
    if kind in ("parallel", "perpendicular", "angle", "collinear"):
        u = _unit(_sub(geo[0][1], geo[0][0]))
        v = _unit(_sub(geo[1][1], geo[1][0]))
        if kind == "parallel":
            return [_cross(u, v)]
        if kind == "perpendicular":
            return [_dot(u, v)]
        if kind == "collinear":
            return [_cross(u, v), _pl_dist(geo[1][0], geo[0])]
        t = math.radians(value_of(row, env))
        # the turn from u to v is t (or its supplement, whichever is
        # nearer, so a reversed line does not flip the sketch)
        ang = math.atan2(_cross(u, v), _dot(u, v))
        alts = [t, -t, math.pi - t, t - math.pi]
        best = min(alts, key=lambda a: abs(math.remainder(ang - a,
                                                          2 * math.pi)))
        return [math.sin(ang - best)]
    if kind == "tangent":
        (c, r) = geo[1]
        if kinds[0] == "line":
            return [abs(_pl_dist(c, geo[0])) - r]
        c0, r0 = geo[0]
        d = _len(_sub(c, c0))
        # outside or inside, whichever is nearer now
        return [min(d - (r0 + r), d - abs(r0 - r), key=abs)]
    if kind == "equal":
        def size(k, x):
            return _len(_sub(x[1], x[0])) if k == "line" else x[1]
        return [size(kinds[0], geo[0]) - size(kinds[1], geo[1])]
    if kind == "concentric":
        d = _sub(geo[0][0], geo[1][0])
        return [d[0], d[1]]
    if kind == "midpoint":
        a, b = geo[1]
        return [geo[0][0] - (a[0] + b[0]) / 2, geo[0][1] - (a[1] + b[1]) / 2]
    if kind == "symmetric":
        p, q, line = geo
        a, b = line
        u = _unit(_sub(b, a))
        m = ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)
        return [_dot(_sub(q, p), u), _pl_dist(m, line)]
    if kind == "fix":
        x, y = row["at"]
        return [geo[0][0] - x, geo[0][1] - y]
    if kind == "on_edge":
        ax, ay, bx, by = (float(v) for v in row["edge"][:4])
        return [_pl_dist(geo[0], ((ax, ay), (bx, by)))]
    if kind == "point_on":
        if kinds[1] == "line":
            return [_pl_dist(geo[0], geo[1])]
        c, r = geo[1]
        return [_len(_sub(geo[0], c)) - r]
    v = value_of(row, env)
    if kind == "arc_length":
        node, _name = entity(container, row["refs"][0])
        return [arc_length(geo[0], _f(node, "bulge", vals)) - v]
    if row.get("double"):        # across a centerline: a diameter
        v = v / 2.0
    if row.get("rim"):           # to a circle's near / far side
        v = v - _rim(container, row, vals)
    if kind == "distance":
        return [_len(_sub(geo[1], geo[0])) - v]
    if kind == "hdistance":
        return [abs(geo[1][0] - geo[0][0]) - v]
    if kind == "vdistance":
        return [abs(geo[1][1] - geo[0][1]) - v]
    if kind == "length":
        return [_len(_sub(geo[0][1], geo[0][0])) - v]
    if kind == "point_line":
        return [abs(_pl_dist(geo[0], geo[1])) - v]
    if kind == "radius":
        return [geo[0][1] - v]
    if kind == "diameter":
        return [2 * geo[0][1] - v]
    raise KeyError(kind)


# ----------------------------------------------------------------- rows
def rows(container):
    return list(container.params.get(KEY) or [])


def check_row(container, row):
    """Raise ValueError when a row names nothing it can use."""
    kind = row.get("kind")
    if kind not in KINDS:
        raise ValueError("Unknown constraint %r." % kind)
    _label, picks, takes = KINDS[kind]
    refs = list(row.get("refs") or [])
    if kind in TWO_POINT and len(refs) == 2:
        picks = ["point", "point"]
    if len(refs) != len(picks):
        raise ValueError("%s needs %d picks." % (KINDS[kind][0], len(picks)))
    for ref, want in zip(refs, picks):
        try:
            node, name = entity(container, ref)
            got = kind_of(node, name)
            {"point": _point, "line": _line,
             "circle": _circle}[got](node, name, {})   # it exists
        except (KeyError, ValueError, IndexError):
            raise ValueError("No sketch entity %r here." % ref)
        ok = (want == got or (want == "curve" and got in ("line", "circle")))
        if not ok:
            raise ValueError("%s: %r is a %s, not a %s."
                             % (KINDS[kind][0], ref, got, want))
    if takes and row.get("value") is None:
        raise ValueError("%s needs a value." % KINDS[kind][0])


def _nodes_of(container, rs):
    seen = {}
    for row in rs:
        for ref in row["refs"]:
            node, _ = entity(container, ref)
            seen[node.id] = node
    return list(seen.values())


# --------------------------------------------------------------- solver
def solve(container, rs=None, prefer=(), env=None, write=True, dof=True,
          held=()):
    """Solve *container*'s rows (or *rs*). *prefer* = node ids that
    should move as little as possible (the shape just edited). Returns a
    report: ok, residual, dof, redundant, moved. Writes the params when
    ``write`` and the solve succeeded."""
    if np is None:
        return dict(ok=False, error="numpy is needed for constraints")
    rs = rows(container) if rs is None else rs
    nodes = _nodes_of(container, rs)
    slots, arcs = set(), set()
    for row in rs:
        for ref in row.get("refs", ()):
            idx, _, name = ref.partition(".")
            if name in ("a1", "a2"):
                slots.add(idx)
            if row.get("kind") == "arc_length" and not row.get("driven"):
                arcs.add(idx)
            # an ARC tied by its centre or circle (a trimmed circle, a
            # sketch fillet): its bend is free too, so a Ø, a radius or a
            # moved centre can be held while its ends slide round
            if name in ("c", "o"):
                arcs.add(idx)
    keys, x0, w = [], [], []
    for node in nodes:
        try:
            slot = str(container.children.index(node)) in slots
        except ValueError:
            slot = False
        try:
            arc = str(container.children.index(node)) in arcs
        except ValueError:
            arc = False
        for path, v in _vars(node, slot, arc):
            keys.append((node.id, path))
            x0.append(v)
            # what the user just typed or dragged is HELD (it barely
            # moves: the rest follows it), the rest of an edited shape
            # moves less than the shapes not touched
            w.append(1e-6 if (node.id, path) in held else
                     0.05 if node.id in prefer else
                     SIZE_WEIGHT if path in ("width", "height", "radius")
                     else 1.0)
    x0 = np.array(x0, float)
    W = np.array(w, float)
    by_id = {n.id: n for n in nodes}

    def F(x):
        vals = dict(zip(keys, x))
        out = []
        for row in rs:
            out.extend(residuals(container, row, vals, env))
        return np.array(out, float)

    def jac(x, f0):
        J = np.zeros((len(f0), len(x)))
        for j in range(len(x)):
            h = 1e-6 * max(1.0, abs(x[j]))
            xp = x.copy()
            xp[j] += h
            J[:, j] = (F(xp) - f0) / h
        return J

    x = x0.copy()
    f = F(x) if len(x) else np.zeros(0)
    if not len(x):
        return dict(ok=bool(np.all(np.abs(f) < TOL)), residual=0.0,
                    dof=0, redundant=0, moved=[])
    err0 = float(np.max(np.abs(f))) if len(f) else 0.0
    lam = 1e-9
    for _ in range(MAX_ITER):
        err = float(np.max(np.abs(f))) if len(f) else 0.0
        if err < TOL:
            break
        J = jac(x, f)
        JW = J * W                       # columns scaled by the weights
        A = JW @ J.T + lam * np.eye(len(f))
        # minimum-(weighted)-norm step: the sketch moves as little as
        # it can — what the user drew stays where it was
        step = -JW.T @ np.linalg.solve(A, f)
        xn = x + step
        fn = F(xn)
        if np.max(np.abs(fn)) < err:
            x, f = xn, fn
            lam = max(lam * 0.3, 1e-12)
        else:
            lam *= 10
            if lam > 1e6:
                break
    err = float(np.max(np.abs(f))) if len(f) else 0.0
    sv = vt = None
    if dof:
        J = jac(x, f)
        rank = 0
        if J.size:
            _u, sv, vt = np.linalg.svd(J)
            # RELATIVE to the largest: the forward differences leave
            # noise of ~1e-6 on a direction no row holds, and an absolute
            # 1e-7 counted it as held — the bird house roof read "Fully
            # constrained" with its apex still free to slide (2026-12-11)
            rank = int((sv > RANK_TOL * max(1.0, float(sv[0]))).sum())
    else:
        rank = len(x)
    if err < OK_TOL and _collapsed(container, rs, dict(zip(keys, x))):
        err = float("inf")      # met only by shrinking a shape to nothing
    report = dict(ok=err < OK_TOL, residual=err, dof=len(x) - rank,
                  redundant=len(f) - rank, moved=[])
    if dof and len(x) - rank > 0:
        # HOW it can still move (sketch_lock): the null space of J
        try:
            if J.size:
                null = vt[rank:]
            else:
                null = np.eye(len(x))
            report["free"] = [dict(zip(keys, [float(c) for c in v]))
                              for v in null]
        except Exception:
            pass
    # a sketch that already met its rows (within what counts as solved)
    # stays as it is: a few that the solver cannot bring under TOL made
    # it wander by up to 40 nm on EVERY edit anywhere, each wander a
    # node_changed that rebuilt the whole part again (a fillet's radius
    # change on the thimble froze the window for a minute)
    if report["ok"] and write and err0 >= OK_TOL:
        for (nid, path), v, v0 in zip(keys, x, x0):
            if abs(v - v0) > 1e-9:
                _set(by_id[nid], path, v)
                if nid not in report["moved"]:
                    report["moved"].append(nid)
    report["nodes"] = by_id
    return report


def _collapsed(container, rs, vals):
    """Does a line, edge or circle the rows use have (almost) no size?"""
    for row in rs:
        for ref in row["refs"]:
            node, name = entity(container, ref)
            k = kind_of(node, name)
            if k == "line":
                a, b = _line(node, name, vals)
                if _len(_sub(b, a)) < 1e-3:
                    return True
            elif k == "circle" and _circle(node, name, vals)[1] < 1e-3:
                return True
    return False


def status_text(report):
    if not report.get("ok"):
        return "Over-constrained: the constraints cannot all hold."
    dof = report["dof"]
    if dof == 0:
        return "Fully constrained."
    return "%d degree%s of freedom left." % (dof, "" if dof == 1 else "s")


# ---------------------------------------------------------- model glue
def containers(model):
    return [n for n in model.root.walk() if n.params.get(KEY)]


def _env(model):
    try:
        from .anchors import doc_env
        return doc_env(model)
    except Exception:                    # pragma: no cover
        return {}


def ref_of(container, node, name):
    return "%d.%s" % (container.children.index(node), name)


def add(model, container, kind, refs, value=None, edge=None, extra=None):
    """Add one constraint and solve. Raises ValueError / Conflict; the
    sketch is untouched then. Returns the report. *extra*: a dimension's
    options (double, rim, driven)."""
    row = {"kind": kind, "refs": list(refs)}
    row.update(extra or {})
    if kind == "on_edge":
        if edge is None or len(edge) < 4:
            raise ValueError("On model edge needs the edge.")
        row["edge"] = [round(float(v), 6) for v in edge[:4]]
    if value is not None:
        row["value"] = value
    if kind == "fix":
        node, name = entity(container, refs[0])
        row["at"] = list(_point(node, name, {}))
    elif KINDS.get(kind, (0, 0, False))[2] and (value is None or
                                                row.get("driven")):
        row["value"] = round(measure(container, kind, refs, row), 4)
    check_row(container, row)
    same = (lambda r: sorted(r["refs"]) == sorted(refs)) if kind in (
        "coincident", "parallel", "perpendicular", "equal", "collinear",
        "concentric") else (lambda r: list(r["refs"]) == list(refs))
    if value is None and "value" not in row and any(
            r["kind"] == kind and same(r) for r in rows(container)):
        # (either way round: a chained line's join came in twice, once
        # from the chain and once from drawing on the last line's end)
        # the relation is already there (drawing a line's end onto a
        # circle already made it Tangent): say so, add nothing
        return solve(container, rows(container), env=_env(model),
                     write=False)
    rs = rows(container) + [row]
    env = _env(model)
    # a line tied to a circle (tangent, on it) moves, the circle stays:
    # the line is what is being drawn to it, as in SolidWorks
    # — and so does everything else in the sketch (earlier relations
    # would otherwise nudge a circle while the new one is met)
    shapes = [entity(container, r)[0] for r in refs]
    moving = {n.id for n in shapes if n.type == "line"
              and not n.params.get("ref_source")}
    keep = ([(n.id, path) for n in container.children
             if n.id not in moving and n.type in SHAPES
             for path, _v in _vars(n, False)] if moving else [])
    report = solve(container, rs, env=env, write=False, held=keep)
    if not report["ok"] and keep:
        # holding every other shape in place can itself be the conflict
        # (Exercise 8: the base line held, its end the slanted leg's start,
        # so no 7 degrees was possible): hold the circles only, then
        # nothing — the solver still moves the drawing as little as it can
        for held in ([(n.id, path) for n in container.children
                      if n.id not in moving and n.type == "circle"
                      for path, _v in _vars(n, False)], []):
            report = solve(container, rs, env=env, write=False, held=held)
            if report["ok"]:
                keep = held
                break
    if not report["ok"]:
        from .conflict_why import explain
        raise Conflict("%s cannot hold with the sketch's other "
                       "constraints." % KINDS[kind][0] +
                       explain(container, rs, len(rs) - 1, env))
    report = solve(container, rs, env=env, held=keep)
    container.params[KEY] = rs
    _remember(_nodes_of(container, rs))
    model._last_sketch = container          # its marks show (the 2D view)
    for nid in report["moved"]:
        model.node_changed.emit(report["nodes"][nid])
    model.node_changed.emit(container)
    return report


def measure(container, kind, refs, row=None):
    """What a dimension measures now (the value it takes by default);
    *row* brings its options: doubled across a centerline, to a circle's
    near / far side."""
    g = [_geom(container, r, {}) for r in refs]
    geo = [x for _, x in g]
    if kind == "arc_length":
        node, _name = entity(container, refs[0])
        return arc_length(geo[0], _f(node, "bulge", {}))
    if row and (row.get("double") or row.get("rim")):
        plain = measure(container, kind, refs)
        plain += _rim(container, dict(row, refs=list(refs)), {})
        return plain * (2.0 if row.get("double") else 1.0)
    if kind == "distance":
        return _len(_sub(geo[1], geo[0]))
    if kind == "hdistance":
        return abs(geo[1][0] - geo[0][0])
    if kind == "vdistance":
        return abs(geo[1][1] - geo[0][1])
    if kind == "length":
        return _len(_sub(geo[0][1], geo[0][0]))
    if kind == "point_line":
        return abs(_pl_dist(geo[0], geo[1]))
    if kind == "radius":
        return geo[0][1]
    if kind == "diameter":
        return 2 * geo[0][1]
    if kind == "angle":
        u = _unit(_sub(geo[0][1], geo[0][0]))
        v = _unit(_sub(geo[1][1], geo[1][0]))
        return math.degrees(abs(math.atan2(_cross(u, v), _dot(u, v))))
    raise KeyError(kind)


def remove(model, container, index):
    rs = rows(container)
    del rs[index]
    if rs:
        container.params[KEY] = rs
    else:
        container.params.pop(KEY, None)
    model.node_changed.emit(container)


def set_driven(model, container, index, on=True):
    """Make dimension *index* DRIVEN (it only measures, shown in
    brackets) or driving again. Driving again may be refused."""
    rs = rows(container)
    row = rs[index]
    if "value" not in row:
        raise ValueError("Only a dimension can be driven.")
    if on:
        row["driven"] = True
        row["value"] = round(measure(container, row["kind"], row["refs"],
                                     row), 4)
    else:
        row.pop("driven", None)
        report = solve(container, rs, env=_env(model), write=False)
        if not report["ok"]:
            raise Conflict("Driving, that dimension cannot hold with the "
                           "sketch's other constraints.")
    container.params[KEY] = rs
    report = solve(container, rs, env=_env(model))
    model._last_sketch = container
    model.node_changed.emit(container)
    return report


def update_driven(container, rs=None):
    """Driven dimensions read what they measure now. True if any
    changed."""
    rs = rows(container) if rs is None else rs
    changed = False
    for row in rs:
        if not row.get("driven"):
            continue
        try:
            now = round(measure(container, row["kind"], row["refs"], row), 4)
        except (KeyError, ValueError, IndexError, TypeError):
            continue
        if row.get("value") != now:
            row["value"] = now
            changed = True
    if changed:
        container.params[KEY] = rs
    return changed


def set_value(model, container, index, value):
    rs = rows(container)
    if rs[index].get("driven"):
        raise ValueError("A driven dimension only measures — make it "
                         "driving to type a value.")
    old = rs[index].get("value")
    rs[index]["value"] = value
    report = solve(container, rs, env=_env(model), write=False)
    if not report["ok"]:
        from .conflict_why import explain
        why = explain(container, rs, index, _env(model))
        rs[index]["value"] = old
        raise Conflict("That value cannot hold with the other "
                       "constraints." + why)
    container.params[KEY] = rs
    report = solve(container, rs, env=_env(model))
    _remember(_nodes_of(container, rs))
    model._last_sketch = container
    for nid in report["moved"]:
        model.node_changed.emit(report["nodes"][nid])
    model.node_changed.emit(container)
    return report


_REFRESHING = False
#: {(node id, param path): value} as the last solve left them — a value
#: that differs now is what the user changed, and is held
_SOLVED = {}


def _changed_vars(nodes):
    held = set()
    for node in nodes:
        for path, v in _vars(node):
            old = _SOLVED.get((node.id, path))
            if old is not None and abs(old - v) > 1e-9:
                held.add((node.id, path))
    return held


def _remember(nodes):
    for node in nodes:
        for path, v in _vars(node):
            _SOLVED[(node.id, path)] = v


def _move_fixes(cont, good, held, edited=()):
    """A Fixed point the user MOVED (its x / y typed in Properties) is
    fixed where it now is, as SolidWorks moves the Fix: it used to snap
    straight back, so a circle's X could not be changed (2026-12-07)."""
    moved = {nid for nid, _path in held}
    for row in good:
        if row["kind"] != "fix":
            continue
        try:
            node, name = entity(cont, row["refs"][0])
        except Exception:
            continue
        if node.id in moved or node.id in set(edited or ()):
            try:
                row["at"] = list(_point(node, name, {}))
            except Exception:
                pass


def refresh(model, edited=()):
    """Re-solve every constrained container; the *edited* node ids
    weigh most, so the rest follows them. Rows that no longer name
    anything (a shape deleted) are dropped. Emits node_changed for what
    moved. Returns the reports by container id."""
    global _REFRESHING
    if _REFRESHING or np is None:
        return {}
    _REFRESHING = True
    out = {}
    try:
        env = _env(model)
        for cont in containers(model):
            good = []
            for row in rows(cont):
                try:
                    check_row(cont, row)
                    good.append(row)
                except ValueError:
                    pass
            if len(good) != len(rows(cont)):
                if good:
                    cont.params[KEY] = good
                else:
                    cont.params.pop(KEY, None)
                    continue
            nodes = _nodes_of(cont, good)
            held = _changed_vars(nodes)
            _move_fixes(cont, good, held, edited)
            report = solve(cont, good, prefer=set(edited), env=env,
                           dof=False, held=held)
            _remember(nodes)
            out[cont.id] = report
            update_driven(cont)
            for nid in report["moved"]:
                model.node_changed.emit(report["nodes"][nid])
    finally:
        _REFRESHING = False
    return out


def describe(container, row):
    label = KINDS[row["kind"]][0]
    text = "%s (%s)" % (label, ", ".join(row["refs"]))
    if "value" in row:
        unit = "°" if row["kind"] == "angle" else ""
        text += " = %s%s" % (row["value"], unit)
    return text


# ------------------------------------------------------ auto constrain
def auto_constrain(model, container, tol_deg=3.0, tol_mm=0.5):
    """Beyond SolidCraft: add the constraints the drawing already looks
    like it has — nearly horizontal / vertical lines, line ends that
    meet. Returns how many were added."""
    have = {(r["kind"], tuple(r["refs"])) for r in rows(container)}
    added = 0
    pts = []
    for i, node in enumerate(container.children):
        if node.type != "line":
            continue
        (a, b) = _line(node, "l", {})
        d = _sub(b, a)
        ang = math.degrees(math.atan2(abs(d[1]), abs(d[0])))
        for kind, ok in (("horizontal", ang < tol_deg),
                         ("vertical", ang > 90 - tol_deg)):
            key = (kind, ("%d.l" % i,))
            if ok and key not in have:
                try:
                    add(model, container, kind, ["%d.l" % i])
                    added += 1
                except ValueError:
                    pass
        pts += [("%d.p1" % i, a), ("%d.p2" % i, b)]
    for j, (ra, pa) in enumerate(pts):
        for rb, pb in pts[j + 1:]:
            if ra.split(".")[0] == rb.split(".")[0]:
                continue
            if _len(_sub(pa, pb)) < tol_mm and \
                    ("coincident", (ra, rb)) not in have:
                try:
                    add(model, container, "coincident", [ra, rb])
                    added += 1
                except ValueError:
                    pass
    return added


# ------------------------------------------------- in the OpenSCAD code
HELPER = """\
module kcad_constraints(rows = "") { }"""


VARIABLE = "kcad_constraints"


def code(container):
    """The container's rows as one OpenSCAD ASSIGNMENT — a list, one
    relation a line, the shapes named in a comment (2026-12-14, the user:
    the JSON string `"[{\\"kind\\":...` meant nothing to a person or an
    assistant). OpenSCAD reads it as a plain unused list. Not a module
    call: a call is a CHILD, and first in a difference() it became the
    (empty) body (2026-10-21). An assignment is no geometry."""
    import json
    lines = []
    for row in rows(container):
        cells = [row["kind"]] + list(row["refs"])
        extra = {k: v for k, v in row.items()
                 if k not in ("kind", "refs", "value")}
        if any(not _plain(v) for v in extra.values()):
            # an unusual row (a face reference, a rim map...) whole
            text = json.dumps(row, separators=(",", ":"))
            cells = ["row", text]
        else:
            if "value" in row:
                cells.append(row["value"])
            for k, v in extra.items():   # ["at", [x, y]], ["offset", d]...
                cells.append([k, _tidy(v)])
        lines.append((_cells(cells), _names(container, row)))
    if not lines:
        return "%s = [];" % VARIABLE
    # comments line up after the SHORT rows; a long row keeps its comment
    # right after it (one long row sent every comment far right, the user)
    short = [len(c) for c, _n in lines if len(c) <= COMMENT_COLUMN]
    width = max(short) if short else 0
    body = []
    for i, (cells, names) in enumerate(lines):
        comma = "," if i < len(lines) - 1 else ""
        text = cells + comma
        note = ("  // " + names) if names else ""
        body.append("    " + (text.ljust(width + 1) if len(cells) <= width
                              else text) + note)
    return "%s = [\n%s\n];" % (VARIABLE, "\n".join(body))


#: rows longer than this do not set the comments' column
COMMENT_COLUMN = 40


def _plain(v):
    """A value a list cell can carry: a number, text, a bool or a list
    of numbers."""
    if isinstance(v, (bool, int, float, str)):
        return True
    return isinstance(v, (list, tuple)) and all(
        isinstance(x, (int, float)) and not isinstance(x, bool) for x in v)


def _tidy(v):
    if isinstance(v, float):
        return round(v, 6)
    if isinstance(v, (list, tuple)):
        return [round(float(x), 6) for x in v]
    return v


def _cells(cells):
    import json

    def one(c):
        if isinstance(c, str):
            return json.dumps(c)
        if isinstance(c, (list, tuple)):
            return "[" + ", ".join(one(x) for x in c) + "]"
        if isinstance(c, bool):
            return "true" if c else "false"
        if isinstance(c, float) and c.is_integer():
            return str(int(c))
        return str(c)
    return one(list(cells))


def _names(container, row):
    """"Line 2 (start), Rectangle 1 (corner 4)" for a row's refs."""
    words = {"p1": "start", "p2": "end", "m": "middle", "l": "",
             "c": "centre", "o": "", "e0": "bottom", "e1": "right",
             "e2": "top", "e3": "left"}
    out = []
    for ref in row.get("refs", []):
        try:
            index, ent = str(ref).split(".", 1)
            node = container.children[int(index)]
        except (ValueError, IndexError):
            continue
        name = node.name
        if ent.startswith("v") and ent[1:].isdigit():
            what = "corner %d" % (int(ent[1:]) + 1)
        elif ent.startswith("e") and ent[1:].isdigit() and \
                ent not in words:
            what = "side %d" % (int(ent[1:]) + 1)
        else:
            what = words.get(ent, ent)
        out.append("%s (%s)" % (name, what) if what else name)
    return ", ".join(out)


def _b_constraints(parser, positional, named):
    """Parsed back as a marker child; `take` moves its rows onto the
    container (scadparse._fold_container / parse_scad for the root)."""
    import json
    from .model import CadNode
    text = str(named.get("rows", positional[0] if positional else "[]"))
    node = CadNode("union", "Group", {})
    try:
        node._kcad_constraints = json.loads(text)
    except ValueError:
        parser.warn("kcad_constraints: unreadable rows dropped")
        node._kcad_constraints = []
    return node


BUILDERS = {"kcad_constraints": _b_constraints}


def _short_row(row):
    """A row written as an OpenSCAD list — ``["length", "0.e0", 50]``:
    the kind, then the refs, then the value (a number or an expression
    string after the refs) — as the dict the solver keeps."""
    import json
    if row and row[0] == "row" and len(row) > 1:       # an unusual row
        try:
            return json.loads(row[1])
        except ValueError:
            return None
    if not row or not isinstance(row[0], str) or row[0] not in KINDS:
        return None
    refs, value, extra = [], None, {}
    for cell in row[1:]:
        if isinstance(cell, str) and "." in cell and \
                cell.split(".")[0].isdigit():
            refs.append(cell)
        elif isinstance(cell, list) and len(cell) == 2 and \
                isinstance(cell[0], str):
            extra[cell[0]] = cell[1]        # ["at", [x, y]], ["offset", d]
        elif value is None:
            value = cell
    out = {"kind": row[0], "refs": refs}
    if value is not None:
        out["value"] = value
    out.update(extra)
    return out


def take(container):
    """Move parsed constraint rows onto *container*: the assignment
    `kcad_constraints = "…";` (or an older file's kcad_constraints(…)
    marker call)."""
    import json
    for child in list(container.children):
        found = getattr(child, "_kcad_constraints", None)
        if found is None and child.type == "assign" and \
                str(child.params.get("variable", "")) == VARIABLE:
            text = child.params.get("value", "[]")
            text = str(text).strip()
            if text.startswith('"') and text.endswith('"'):
                text = text[1:-1].encode().decode("unicode_escape")
            try:
                found = json.loads(text)
            except ValueError:
                try:              # the list form, as the parser wrote it
                    import ast
                    import re as _re
                    clean = _re.sub(r"//[^\n]*", "", text)
                    clean = _re.sub(r"\btrue\b", "True", clean)
                    clean = _re.sub(r"\bfalse\b", "False", clean)
                    found = ast.literal_eval(clean)
                except (ValueError, SyntaxError):
                    found = []
            found = [_short_row(r) if isinstance(r, list) else r
                     for r in found] if isinstance(found, list) else []
            found = [r for r in found if r]
        if found is not None:
            container.remove(child)
            if found:
                container.params[KEY] = found
    for row in container.params.get(KEY) or ():
        # written by hand: `{"kind": "fix", "refs": ["0.v0"]}` holds the
        # point where it is drawn (the solver crashed on the missing at)
        if isinstance(row, dict) and row.get("kind") == "fix" and \
                "at" not in row:
            try:
                node, name = entity(container, row["refs"][0])
                row["at"] = list(_point(node, name, {}))
            except Exception:
                pass


def uses(root):
    """No helper module is needed any more (an assignment needs none)."""
    return False


# ------------------------------------------- keeping refs right on edits
def _rewrite(container, fn):
    """Apply *fn(ref) -> new ref | None* to every row; a row with a ref
    mapped to None is dropped (what it named is gone)."""
    rs = rows(container)
    if not rs:
        return
    out = []
    for row in rs:
        new = [fn(r) for r in row["refs"]]
        if all(n is not None for n in new):
            row = dict(row)
            row["refs"] = new
            out.append(row)
    if out:
        container.params[KEY] = out
    else:
        container.params.pop(KEY, None)


def points_replaced(node, index, count):
    """Vertex *index* of polygon *node* became *count* points (a sketch
    fillet's arc): renumber the vertices and edges after it, drop rows
    on the vertex that went (its edges into and out of it stay)."""
    parent = node.parent
    if parent is None:
        return
    me = str(parent.children.index(node))
    k = count - 1

    def fn(ref):
        idx, _, name = ref.partition(".")
        if idx != me or not name[:1] in "ve" or not name[1:].isdigit():
            return None if (idx == me and name == "c") else ref
        i = int(name[1:])
        if name[0] == "v":
            if i == index:
                return None
            return ref if i < index else f"{idx}.v{i + k}"
        # edge i runs v_i -> v_{i+1}: the one leaving the corner moves
        return ref if i < index else f"{idx}.e{i + k}"
    _rewrite(parent, fn)


def plan_wrap(parent, nodes, index):
    """Before *nodes* of *parent* are wrapped into one new child at
    *index*: (rows going into the wrapper, rows staying), re-indexed."""
    rs = rows(parent)
    if not rs:
        return None
    old = [parent.children.index(n) for n in nodes]
    inner = {o: k for k, o in enumerate(old)}
    gone = sorted(old)

    def outer(i):
        # children before *index* keep theirs, the wrapper takes *index*,
        # later ones move down by the wrapped ones before them, then +1
        if i < index:
            return i
        return i - sum(1 for g in gone if g < i) + 1
    moved, kept, extras = [], [], []
    copies = {}             # outer index -> index of its copy inside

    def copy_in(i):
        # a fixed reference (the origin, a model corner / edge copied in
        # for a dimension) goes in WITH the shapes, as a copy with its
        # own Fix: a row between a shape and it was dropped, so every
        # dimension to the origin vanished at the extrude (the bird
        # house's 16 and 8s, 2026-12-11) and the sketch read "Fully
        # constrained" while its shapes were free
        if i not in copies:
            copies[i] = len(old) + len(extras)
            extras.append(parent.children[i])
        return copies[i]
    for row in rs:
        idxs = [int(r.partition(".")[0]) for r in row["refs"]]
        names = [r.partition(".")[2] for r in row["refs"]]
        if all(i in inner for i in idxs):
            moved.append(dict(row, refs=["%d.%s" % (inner[i], n)
                                         for i, n in zip(idxs, names)]))
        elif not any(i in inner for i in idxs):
            kept.append(dict(row, refs=["%d.%s" % (outer(i), n)
                                        for i, n in zip(idxs, names)]))
        elif all(i in inner or _is_fixed_reference(parent, rs, i)
                 for i in idxs):
            moved.append(dict(row, refs=[
                "%d.%s" % (inner[i] if i in inner else copy_in(i), n)
                for i, n in zip(idxs, names)]))
    for i, at in copies.items():           # each copy keeps its own Fix
        for row in rs:
            idxs = [int(r.partition(".")[0]) for r in row["refs"]]
            if row.get("kind") == "fix" and idxs == [i]:
                moved.append(dict(row, refs=["%d.%s" % (
                    at, r.partition(".")[2]) for r in row["refs"]]))
    return moved, kept, extras


def _is_fixed_reference(parent, rs, i):
    """Child *i* of *parent* is a reference copied in for a dimension
    and held by a Fix row."""
    try:
        node = parent.children[i]
    except IndexError:
        return False
    p = node.params
    if not (str(node.name).startswith("Reference") or p.get("ref_world")
            or p.get("ref_source") or p.get("ref_face")):
        return False
    return any(r.get("kind") == "fix" and
               {int(x.partition(".")[0]) for x in r["refs"]} == {i}
               for r in rs)


def apply_wrap(parent, wrapper, plan):
    if not plan:
        return
    moved, kept = plan[0], plan[1]
    for node in (plan[2] if len(plan) > 2 else ()):
        wrapper.add(_copy_node(node))
    if moved:
        wrapper.params[KEY] = moved
    if kept:
        parent.params[KEY] = kept
    else:
        parent.params.pop(KEY, None)


def _copy_node(node):
    import copy as _copy
    from .model import CadNode
    out = CadNode(node.type, node.name, None)
    out.params = _copy.deepcopy(node.params)
    out.visible = node.visible
    for child in node.children:
        out.add(_copy_node(child))
    return out


def apply_unwrap(parent, index, count, inner_rows):
    """A wrapper at *index* of *parent* was replaced by its *count*
    children: the parent's own rows re-indexed (later children move by
    count - 1), and the wrapper's rows (*inner_rows*, over its children)
    come out with them — dropped, the user's rectangle lost its Smart
    Dimensions whenever a Revolve round it was removed (2026-11-12)."""
    out = []
    for row in rows(parent):
        idxs = [int(r.partition(".")[0]) for r in row["refs"]]
        names = [r.partition(".")[2] for r in row["refs"]]
        if index in idxs:
            continue                     # it named the wrapper itself
        out.append(dict(row, refs=["%d.%s" % (
            i + count - 1 if i > index else i, n)
            for i, n in zip(idxs, names)]))
    for row in inner_rows or []:
        try:
            out.append(dict(row, refs=["%d.%s" % (
                int(r.partition(".")[0]) + index, r.partition(".")[2])
                for r in row["refs"]]))
        except (TypeError, ValueError):
            continue
    if out:
        parent.params[KEY] = out
    else:
        parent.params.pop(KEY, None)


def child_inserted(parent, at):
    """A node was inserted at *at* among *parent*'s children."""
    def fn(ref):
        idx, _, name = ref.partition(".")
        i = int(idx)
        return f"{i + 1}.{name}" if i >= at else ref
    _rewrite(parent, fn)


def child_removed(parent, at):
    """Child *at* of *parent* was removed: its rows go, later indices
    move down."""
    def fn(ref):
        idx, _, name = ref.partition(".")
        i = int(idx)
        if i == at:
            return None
        return f"{i - 1}.{name}" if i > at else ref
    _rewrite(parent, fn)


def drop_between(parent, a, b, kinds=("coincident",)):
    """Remove rows of *kinds* joining nodes *a* and *b*."""
    ia, ib = (str(parent.children.index(n)) for n in (a, b))
    rs = [r for r in rows(parent) if not (
        r["kind"] in kinds and
        {x.split(".")[0] for x in r["refs"]} == {ia, ib})]
    if rs:
        parent.params[KEY] = rs
    else:
        parent.params.pop(KEY, None)


# ------------------------------------------- scale on first dimension
#: QSettings key: the first dimension of a sketch scales all of it
SCALE_FIRST = "sketch/scale_on_first_dimension"
DIMENSION_KINDS = ("distance", "hdistance", "vdistance", "length",
                   "point_line", "radius", "diameter", "arc_length")


def scale_first_enabled():
    try:
        from PyQt5.QtCore import QSettings
        return QSettings("Kherve", "KherveCAD").value(
            SCALE_FIRST, True, type=bool)
    except Exception:                       # pragma: no cover
        return True


def has_dimension(container):
    return any(r["kind"] in DIMENSION_KINDS for r in rows(container))


def scale_shapes(model, container, factor):
    """Scale every 2D shape of *container* about the origin by *factor*
    (SolidWorks' "scale sketch on first dimension"): positions, sizes
    and line widths stay in proportion; constraints still hold."""
    if factor <= 0 or abs(factor - 1.0) < 1e-12:
        return
    keys = {"line": ("x1", "y1", "x2", "y2"),
            "rect": ("x", "y", "width", "height"),
            "circle": ("x", "y", "radius"),
            "polygon": ("x", "y")}
    for node in container.children:
        if node.type not in keys:
            continue
        p = node.params
        for k in keys[node.type]:
            if _num(p.get(k)):
                p[k] = round(float(p[k]) * factor, 6)
        if node.type == "polygon":
            p["points"] = [[round(float(v) * factor, 6) if _num(v) else v
                            for v in pt] for pt in p.get("points") or []]
            if p.get("corners"):
                p["corners"] = [[r[0], round(float(r[1]) * factor, 6)]
                                + list(r[2:]) for r in p["corners"]]
        model.node_changed.emit(node)
    _remember(_nodes_of(container, rows(container)))


_SOLIDS = ("linear_extrude", "rotate_extrude", "cube", "sphere",
           "cylinder", "polyhedron", "stl_import", "sweep", "section_loft")


def _part_exists(model):
    return any(n.type in _SOLIDS and n.visible for n in model.root.walk())


def add_dimension(model, container, kind, refs, value, extra=None):
    """A sketch dimension: the FIRST one of a sketch scales the whole
    sketch to it (when the option is on and it is a length), later ones
    drive their own shapes. Returns (report, scaled)."""
    scaled = False
    # a sketch tied to the part (a point fixed on it or on its edge) is
    # never rescaled: SolidWorks scales only a free-floating sketch
    anchored = any(r["kind"] in ("fix", "on_edge")
                   for r in rows(container))
    # nor one drawn once a part exists: it is placed against that part,
    # and scaling about the origin slid a hole's circle off its spot (the
    # user's bracket: Ø8 typed on four Ø10 holes pulled them all inward)
    anchored = anchored or _part_exists(model)
    if kind in DIMENSION_KINDS and not has_dimension(container) and \
            not anchored and scale_first_enabled() and \
            not (extra or {}).get("driven"):
        try:
            now = measure(container, kind, refs, extra)
            target = float(value) if _num(value) else value_of(
                {"value": value}, _env(model))
        except (KeyError, ValueError, TypeError):
            now, target = 0.0, 0.0
        if now > 1e-9 and target > 0:
            scale_shapes(model, container, target / now)
            scaled = True
    return add(model, container, kind, refs, value, extra=extra), scaled
