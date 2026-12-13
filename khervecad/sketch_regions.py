"""Extrude chosen REGIONS of a sketch (2026-10-25, the user, from a
SolidWorks video: a rectangle with a perimeter circle at one end is
three regions — the rectangle's long part, the circle, the rectangle's
corners beyond it — and picking the first two extrudes a slot-ended
plate).

Every 2D EDGE in one container — lines, polygon sides, every shape's
outline — cuts the plane (2026-10-28, the user: "a polygon is the same
as lines, we need to make shapes with all the parts we have"):
`arrangement` splits the edges where they cross, drops loose ends and
walks the bounded faces, so a line across a rectangle halves it, lines
alone close a triangle, two circles joined by lines make a band. A line
end stopping short of an edge (up to REST) is carried on to it; one
inside a shape stays (its own crossing joins it). Crumbs where a line
dips into a circle's polygon are dropped (`CRUMB`) and a union of picks
closes hairline gaps (`CLOSE`). Faces are picked by AREA (a click
inside) or by CONTOUR (`contour_pick`: a click on a shape's outline
takes everything inside it, on a line the smaller face beside it).
The Extrude regions tool (`REGIONS`, a scene
tool) toggles faces by clicking inside them; Enter, right-click or
double-click makes one `polygon` (outlines as `paths`) under a Linear
extrude in the same container, and hides the sketch shapes it used,
as SolidWorks absorbs a sketch into its feature. The polygon is the
regions as drawn: editing the sketch afterwards does not regrow it.

Copyright (C) 2026 Gwilherm Kerherve

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.
"""

import math

REGIONS = "regions"
MAKE = "make_region"     # Create Region: the Regions node, no extrude
MAX_SHAPES = 10        # 2^n combinations
MAX_EDGE_SHAPES = 200  # shapes whose edges cut the sketch into faces
HEIGHT = 10.0


def _cross_section(outlines):
    import manifold3d as m
    loops = [[(float(x), float(y)) for x, y in o] for o in outlines
             if len(o) >= 3]
    return m.CrossSection(loops, m.FillRule.Positive) if loops else None


def shapes_of(container, construction=False):
    """The sketch shapes of *container*; *construction* also takes the
    ones a regions extrude turned into construction (they keep the
    dimensions that drive it)."""
    from .model import SHAPE_2D
    from . import regions2d
    if container.type == "regions" or regions2d._extrude_sketch(container):
        # an extruded sketch, picked again for another feature: its own
        # shapes (kept hidden inside it), or the sketch it reuses
        return regions2d.shapes(container)
    return [n for n in container.children
            if n.visible and (n.category == SHAPE_2D or _pattern_2d(n))
            and (construction or n.params.get("modifier") != "%")]


def _pattern_outlines(node):
    """The outlines of every copy of a sketch pattern, hidden or not."""
    from .mesh import collect_outlines
    hidden = [n for n in node.walk() if not n.visible]
    mods = [(n, n.params.pop("modifier")) for n in node.walk()
            if n.params.get("modifier") == "%"]
    for n in hidden:
        n.visible = True
    try:
        return collect_outlines(node)
    finally:
        for n in hidden:
            n.visible = False
        for n, mod in mods:
            n.params["modifier"] = mod


def _pattern_2d(node):
    """A sketch pattern (a for loop round 2D shapes, Circular / Linear
    Sketch Pattern): its copies are edges too — the six bolt holes of
    the user's flange were no region at all."""
    from .model import SHAPE_2D
    if node.type != "for_loop" or not node.children:
        return False
    leaves = [n for n in node.walk() if not n.children and n is not node]
    return bool(leaves) and all(n.category == SHAPE_2D for n in leaves)


def _in_pattern(node):
    """True for a node inside a sketch pattern (or the pattern itself)."""
    probe = node
    while probe is not None:
        if _pattern_2d(probe):
            return True
        probe = probe.parent
    return False


_FACES = {}                     # content key -> faces(): the regions of a
_FACES_MAX = 64                 # sketch are asked for many times an edit


def _faces_key(shapes, any_state):
    from . import mesh
    try:
        # (the segment count asked for: the true-circle mass samples the
        # same sketch finer and must not get the screen's faces back)
        return (bool(any_state), mesh._FN_OVERRIDE, tuple(
            (s.type, repr(sorted(s.params.items())), s.visible,
             tuple(_faces_key(s.children, True)[2]) if s.children else ())
            for s in shapes))
    except Exception:
        return None


def faces(shapes, any_state=False):
    """Cached :func:`_faces` (same shapes, same answer)."""
    key = _faces_key(list(shapes)[:MAX_EDGE_SHAPES], any_state)
    if key is not None and key in _FACES:
        return list(_FACES[key])
    out = _faces(shapes, any_state)
    if key is not None:
        if len(_FACES) >= _FACES_MAX:
            _FACES.pop(next(iter(_FACES)))
        _FACES[key] = list(out)
    return out


def _faces(shapes, any_state=False):
    """[(CrossSection, [loops], [shapes it lies in])] — every connected
    region the shapes' EDGES cut the plane into. Lines, polygon sides
    and every shape's outline are all edges alike (the user: "a polygon
    is the same as lines"): wherever they cross they split each other,
    loose ends are dropped, and each bounded face of what is left is a
    region — two circles joined by lines, a line cutting a rectangle in
    two, a polygon on a circle, lines closing a loop by themselves."""
    from .mesh import collect_outlines, node_outlines, _oriented
    from . import slot2d
    segs, loose = [], []
    closed = []                    # (shape index, CrossSection)
    for idx, s in enumerate(shapes[:MAX_EDGE_SHAPES]):
        if s.type == "line" and not slot2d.is_slot(s):
            p = s.params
            try:
                a = (float(p["x1"]), float(p["y1"]))
                b = (float(p["x2"]), float(p["y2"]))
            except (KeyError, TypeError, ValueError):
                continue
            from . import sketch_arc
            if sketch_arc.is_arc(s):
                # an open arc: its curve, piece by piece, an edge like a
                # line's (it closes areas with the other edges)
                pts = sketch_arc.points(a[0], a[1], b[0], b[1],
                                        sketch_arc.bulge_of(p))
                for q0, q1 in zip(pts, pts[1:]):
                    loose.append(len(segs))
                    segs.append((q0, q1))
                continue
            loose.append(len(segs))
            segs.append((a, b))
            continue
        if _pattern_2d(s):
            # every copy of a sketch pattern, shown or not (inside a
            # Regions the shapes are kept hidden)
            outlines = _pattern_outlines(s)
        elif any_state or s.params.get("modifier") == "%" or not s.visible:
            # construction (a regions extrude's sketch): its own outline,
            # which collect_outlines leaves out like OpenSCAD does
            outlines = _oriented(s, node_outlines(s, {}))
        else:
            outlines = collect_outlines(s)
        cs = _cross_section(outlines)
        if cs is None or cs.is_empty():
            continue
        closed.append((idx, cs))
        # its outline as the solid sees it (overlapping pieces merged)
        for loop in cs.to_polygons():
            lp = [(float(q[0]), float(q[1])) for q in loop]
            segs.extend(zip(lp, lp[1:] + lp[:1]))
    loops = arrangement(segs, loose, lambda p: any(
        _covers(sec, p) for _i, sec in closed))
    cells = [_cross_section([lp]) for lp in loops]
    out = []
    xs = [q[0] for a, b in segs for q in (a, b)]
    ys = [q[1] for a, b in segs for q in (a, b)]
    crumb = CRUMB * ((max(xs) - min(xs)) * (max(ys) - min(ys))) if xs \
        else 0.0
    for k, cs in enumerate(cells):
        if cs is None or cs.is_empty():
            continue
        # an island inside this face (a hole, a shape standing in it)
        # (only cells smaller than it: the face round an island must not
        # take the island away from itself)
        area = cs.area()
        for j, other in enumerate(cells):
            if j != k and other is not None and not cs.is_empty() \
                    and other.area() < area:
                cs = cs - other
        for piece in _pieces(cs) if not cs.is_empty() else []:
            if piece.area() <= max(1e-6, crumb):
                continue          # a line dipping into a circle's polygon
            pt = seed(piece)
            inside = [i for i, sec in closed
                      if pt and _covers(sec, pt)]
            out.append((piece, [[(float(q[0]), float(q[1]))
                                 for q in loop]
                                for loop in piece.to_polygons()], inside))
    return _merge_slivers(out, crumb)


#: a face this thin (4π·area / perimeter²: 1 a disc, 0.79 a square) and small is a
#: sliver: a line drawn rim to rim, not quite tangent, dips into a circle
#: and cuts a crescent off its ring
SLIVER = 0.3


def _perimeter(loops):
    return sum(math.dist(a, b) for lp in loops
               for a, b in zip(lp, lp[1:] + lp[:1]))


def _merge_slivers(out, crumb):
    """Each sliver joins the face it shares the longest edge with, so it
    is neither a region of its own nor a notch in the union."""
    import manifold3d as m
    small = max(crumb * 1000.0, 1e-6)
    thin = [k for k, (cs, loops, _i) in enumerate(out)
            if cs.area() < small and 4 * math.pi * cs.area()
            < SLIVER * _perimeter(loops) ** 2]
    if not thin:
        return out
    faces_ = list(out)
    for k in thin:
        cs = out[k][0]
        grown = cs.offset(1e-3, m.JoinType.Miter)
        best, best_a = None, 0.0
        for j, (other, _l, _i) in enumerate(faces_):
            if j in thin or other is None:
                continue
            a = (grown ^ other).area()
            if a > best_a:
                best, best_a = j, a
        if best is None:
            continue
        other, _l, inside = faces_[best]
        fused = (other + cs).offset(1e-4, m.JoinType.Miter).offset(
            -1e-4, m.JoinType.Miter)
        faces_[best] = (fused, [[(float(q[0]), float(q[1])) for q in lp]
                                for lp in fused.to_polygons()], inside)
    return [f for k, f in enumerate(faces_) if k not in thin]


def _covers(cs, pt):
    loops = [[(float(q[0]), float(q[1])) for q in lp]
             for lp in cs.to_polygons()]
    return sum(_inside(pt, lp) for lp in loops) % 2 == 1


JOIN = 1e-3            # mm: line ends this close meet


def line_loops(lines):
    """[(points counter-clockwise, the loop's first line)] of the closed
    loops the *lines* make end to end."""
    def key(p):
        return (round(p[0] / JOIN), round(p[1] / JOIN))
    ends = {}
    segs = []
    for ln in lines:
        p = ln.params
        try:
            a = (float(p["x1"]), float(p["y1"]))
            b = (float(p["x2"]), float(p["y2"]))
        except (KeyError, TypeError, ValueError):
            continue
        i = len(segs)
        segs.append((a, b, ln))
        ends.setdefault(key(a), []).append(i)
        ends.setdefault(key(b), []).append(i)
    used = set()
    loops = []
    for start in range(len(segs)):
        if start in used:
            continue
        a, b, ln = segs[start]
        pts, cur, at = [a], start, b
        chain = {start}
        closed = False
        while True:
            pts.append(at)
            if key(at) == key(a) and len(chain) > 1:
                closed = True
                break
            nxt = [j for j in ends.get(key(at), ()) if j not in chain]
            if len(nxt) != 1:
                break
            cur = nxt[0]
            chain.add(cur)
            s0, s1, _l = segs[cur]
            at = s1 if key(s0) == key(at) else s0
        if closed and len(chain) >= 3:
            used |= chain
            pts = pts[:-1]
            area = sum(pts[i][0] * pts[i - 1][1] - pts[i - 1][0] * pts[i][1]
                       for i in range(len(pts)))
            if area > 0:              # clockwise: turn it round
                pts.reverse()
            loops.append((pts, ln))
    return loops


REST = 0.5            # mm: a line end this near a shape rests on it
ON_EDGE = 0.1         # mm: the same from inside: past sketch_section.GROW


def _chains(lines):
    """[(points, first line)] of the OPEN runs the *lines* make end to
    end (a fork ends a run)."""
    def key(p):
        return (round(p[0] / JOIN), round(p[1] / JOIN))
    segs, ends = [], {}
    for ln in lines:
        p = ln.params
        try:
            a = (float(p["x1"]), float(p["y1"]))
            b = (float(p["x2"]), float(p["y2"]))
        except (KeyError, TypeError, ValueError):
            continue
        segs.append((a, b, ln))
        ends.setdefault(key(a), []).append(len(segs) - 1)
        ends.setdefault(key(b), []).append(len(segs) - 1)
    seen, out = set(), []
    for i, (a, b, ln) in enumerate(segs):
        if i in seen or len(ends[key(a)]) == 2 and len(ends[key(b)]) == 2:
            continue                  # inside a run, or part of a loop
        start = a if len(ends[key(a)]) != 2 else b
        pts, cur, at = [start], i, None
        seen.add(i)
        while True:
            s0, s1, _l = segs[cur]
            at = s1 if key(s0) == key(pts[-1]) else s0
            pts.append(at)
            nxt = [j for j in ends[key(at)] if j not in seen]
            if len(ends[key(at)]) != 2 or not nxt:
                break
            cur = nxt[0]
            seen.add(cur)
        out.append((pts, ln))
    return out


def _near(pt, cs):
    loops = [[(float(q[0]), float(q[1])) for q in lp]
             for lp in cs.to_polygons()]
    if sum(_inside(pt, lp) for lp in loops) % 2:
        return True
    x, y = pt
    for lp in loops:
        for (x1, y1), (x2, y2) in zip(lp, lp[1:] + lp[:1]):
            dx, dy = x2 - x1, y2 - y1
            t = ((x - x1) * dx + (y - y1) * dy) / (dx * dx + dy * dy or 1)
            t = min(1.0, max(0.0, t))
            if math.hypot(x1 + t * dx - x, y1 + t * dy - y) < REST:
                return True
    return False


def bridges(lines, sections):
    """[(points counter-clockwise, first line)]: the region between each
    two open runs of lines whose four ends rest on the *sections* — the
    shapes then cut it back to their own edges."""
    rested = [(pts, ln) for pts, ln in _chains(lines)
              if any(_near(pts[0], cs) for cs in sections)
              and any(_near(pts[-1], cs) for cs in sections)]
    out = []
    for i in range(len(rested)):
        for j in range(i + 1, len(rested)):
            a, b = rested[i][0], rested[j][0]
            # join end to the nearer end, so the closing sides do not cross
            if math.dist(a[-1], b[0]) + math.dist(b[-1], a[0]) > \
                    math.dist(a[-1], b[-1]) + math.dist(b[0], a[0]):
                b = b[::-1]
            pts = a + b
            area = sum(pts[k][0] * pts[k - 1][1] - pts[k - 1][0] * pts[k][1]
                       for k in range(len(pts)))
            if abs(area) < 1e-6:
                continue
            if area > 0:
                pts.reverse()
            out.append((pts, rested[i][1]))
    return out


def _pieces(cs, eps=1e-3):
    """The connected pieces of *cs*, pieces that only TOUCH at a point
    kept apart: where a perimeter circle meets a rectangle's sides the
    long part and the far corners share just the tangent points, and
    `decompose` alone took them for one region."""
    import manifold3d as m
    shrunk = cs.offset(-eps, m.JoinType.Miter)
    parts = shrunk.decompose() if not shrunk.is_empty() else []
    if len(parts) <= 1:
        return cs.decompose()
    return [cs ^ p.offset(2 * eps, m.JoinType.Miter) for p in parts]


def _inside(pt, loop):
    x, y = pt
    hit = False
    for i in range(len(loop)):
        (x1, y1), (x2, y2) = loop[i], loop[i - 1]
        if (y1 > y) != (y2 > y) and \
                x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            hit = not hit
    return hit


def face_at(face_list, pt):
    """Index of the face holding *pt* (even-odd over its loops)."""
    for i, (_cs, loops, *_m) in enumerate(face_list):
        if sum(_inside(pt, lp) for lp in loops) % 2:
            return i
    return None


def _outline(cs):
    """polygon params (points, + paths for several loops) of *cs*."""
    loops = [[[round(float(p[0]), 4), round(float(p[1]), 4)]
              for p in loop] for loop in cs.to_polygons() if len(loop) >= 3]
    if not loops:
        return None
    points, paths = [], []
    for loop in loops:
        paths.append(list(range(len(points), len(points) + len(loop))))
        points.extend(loop)
    params = {"points": points}
    if len(loops) > 1:
        params["paths"] = paths
    return params


def seed(cs):
    """A point surely inside *cs*: the centre of one of its triangles."""
    import manifold3d as m
    mesh_ = m.Manifold.extrude(cs, 1.0).to_mesh()
    v = mesh_.vert_properties
    best = None
    for tri in mesh_.tri_verts:
        if all(abs(v[i][2] - 1.0) < 1e-9 for i in tri):
            a, b, c = (v[i] for i in tri)
            area = abs((b[0] - a[0]) * (c[1] - a[1])
                       - (c[0] - a[0]) * (b[1] - a[1]))
            if best is None or area > best[0]:
                best = (area, [round(float(a[0] + b[0] + c[0]) / 3, 4),
                               round(float(a[1] + b[1] + c[1]) / 3, 4)])
    return best[1] if best else None


def union_of(face_list, picked):
    picked = sorted(set(picked))
    if not picked:
        return None
    cs = face_list[picked[0]][0]
    for i in picked[1:]:
        cs = cs + face_list[i][0]
    if len(picked) > 1:
        # close hairline gaps between faces (a crumb dropped where a line
        # dips into a circle's polygon would be a hole in the union)
        import manifold3d as m
        b = cs.bounds()
        eps = CLOSE * math.hypot(b[2] - b[0], b[3] - b[1])
        if eps > 0:
            closed = cs.offset(eps, m.JoinType.Miter).offset(
                -eps, m.JoinType.Miter)
            if not closed.is_empty():
                cs = closed
    return cs


CLOSE = 1e-4           # of the sketch's diagonal: gaps this thin close
CRUMB = 1e-6           # of the sketch's box area: faces this small go


def extrude(model, container, face_list, picked, height=HEIGHT,
            hide=None):
    """A Linear extrude in *container* holding a **Regions** node (see
    `make`). The extrude."""
    reg = make(model, container, face_list, picked, hide)
    if reg is None:
        return None
    ext = model.wrap_nodes([reg], "linear_extrude")
    if ext is None:
        return None
    ext.params["height"] = height
    ext.name = "Extrude regions"
    model.node_changed.emit(ext)
    return ext


def make(model, container, face_list, picked, hide=None):
    """A **Regions** node in *container* where the sketch was, holding
    the sketch shapes (*hide*, moved in with their Smart Dimensions) and
    drawing the picked regions' union (regions2d). The Regions node."""
    picked = sorted(set(picked))
    from . import regions2d
    if container.type == "regions" or regions2d._extrude_sketch(container):
        return _reuse(model, container, face_list, picked)
    shapes = [s for s in (hide or []) if s.parent is container]
    if not picked or not shapes:
        return None
    from . import sketch_constraints as sc
    from .model import SHAPE_2D
    # the sketch's construction shapes (a centerline, a reference point
    # on the origin) go in WITH the shapes they locate — left behind,
    # every relation to them was dropped and a centred boss came loose
    helpers = [c for c in container.children
               if c not in shapes and c.category == SHAPE_2D
               and c.params.get("modifier") == "%"]
    shapes = shapes + helpers
    at = min(container.children.index(s) for s in shapes)
    reg = model.add_node("regions", {
        "seeds": [seed(face_list[i][0]) for i in picked],
        "inside": [face_list[i][2] for i in picked]},
        parent=container, name="Regions")
    # the dimensions go with the shapes: rows naming only them, re-indexed
    old = [sc.ref_of(container, s, "").rstrip(".") for s in shapes]
    new_index = {o: str(i) for i, o in enumerate(old)}
    moved, kept = [], []
    for row in sc.rows(container):
        idxs = [r.partition(".")[0] for r in row["refs"]]
        if all(i in new_index for i in idxs):
            row = dict(row, refs=["%s.%s" % (new_index[i],
                                             r.partition(".")[2])
                                  for i, r in zip(idxs, row["refs"])])
            moved.append(row)
        elif not any(i in new_index for i in idxs):
            kept.append(row)
    # the rows come OFF the container while the shapes move: each move
    # re-solves the sketch, and rows still numbered for the shapes that
    # were there solved the wrong lines (a triangle of lines came out
    # squashed to a quarter of its height)
    container.params.pop(sc.KEY, None)
    # moved in quietly, ONE redraw after: each move_node redrew the whole
    # window (27 shapes, 40 s on the user's flange)
    for s in shapes:
        s.parent.remove(s)
        reg.add(s)
        if s not in helpers:
            s.params.pop("modifier", None)
    if moved:
        reg.params[sc.KEY] = moved
    # the container's own rows: re-indexed for the shapes taken out
    container.params[sc.KEY] = kept
    if not kept:
        container.params.pop(sc.KEY, None)
    else:
        _reindex(container, old)
    # Regions goes where the sketch was
    model.move_node(reg, container, at)
    model.node_changed.emit(reg)
    return reg


#: what a Regions inside it is used by: such a Regions is a feature's
EXTRUDERS = ("linear_extrude", "rotate_extrude", "sweep", "section_loft")


def stray(node):
    """True for a Regions left in a sketch BESIDE other sketch shapes
    with no feature using it — what an extrude made from a region pick
    leaves when it is cancelled (2026-11-13, the user's Exercise 10: the
    Ø32 circle sat in one, so no region could have it as a hole)."""
    from .model import SHAPE_2D
    parent = node.parent
    if node.type != "regions" or parent is None or \
            node.params.get("sketch_of") or parent.type in EXTRUDERS:
        return False
    return any(c is not node and c.category == SHAPE_2D
               for c in parent.children)


def absorb(model, reg):
    """*reg*'s shapes back into the sketch it sits in, with their
    dimensions, and *reg* gone. True when done."""
    from . import sketch_constraints as sc
    container = reg.parent
    if container is None:
        return False
    r = container.children.index(reg)
    n_before = len(container.children)
    own = [dict(row) for row in sc.rows(reg)]
    shapes = list(reg.children)

    def moved(ref):                      # a container ref after the move
        i, dot, rest = ref.partition(".")
        if not i.isdigit():
            return ref
        i = int(i)
        if i == r:
            return None                  # (a row on the Regions itself)
        return "%d%s%s" % (i - 1 if i > r else i, dot, rest)
    rows = []
    for row in sc.rows(container):
        refs = [moved(x) for x in row["refs"]]
        if None not in refs:
            rows.append(dict(row, refs=refs))
    base = n_before - 1                  # where the shapes land: the end
    for row in own:
        refs = []
        for x in row["refs"]:
            i, dot, rest = x.partition(".")
            refs.append("%d%s%s" % (base + int(i), dot, rest)
                        if i.isdigit() else x)
        rows.append(dict(row, refs=refs))
    container.params.pop(sc.KEY, None)   # (no re-solve on the old rows)
    container.remove(reg)
    for s in shapes:
        reg.remove(s)
        container.add(s)
    if rows:
        container.params[sc.KEY] = rows
    model.structure_changed.emit()
    return True


def take_back(model, ext):
    """Cancel a feature just made from a region pick: the sketch's shapes
    go back into the sketch as they were (a Boss's Cancel removed the
    whole sketch; one left their Regions behind, hiding the shapes from
    every later pick). False when *ext* is not such a feature."""
    reg = ext.children[0] if len(ext.children) == 1 else None
    if reg is None or reg.type != "regions" or reg.params.get("sketch_of"):
        return False
    from . import drag_feature, extrude_panel
    if extrude_panel.operation_of(ext) == "cut":
        extrude_panel.set_operation(model, ext, "join")
    drag_feature.set_direction(model, ext, False)
    model.ungroup(ext)
    if reg.parent is not None and reg.parent.type not in EXTRUDERS:
        absorb(model, reg)
    extrude_panel.drop_empty_made(model)
    return True


def tidy(window, container=None):
    """Fold every stray Regions of *container* (else the scope) back
    into its sketch. How many were folded."""
    scope = container or window._render_scope()[0]
    found = [n for n in scope.walk() if stray(n)]
    for reg in found:
        absorb(window.model, reg)
    return len(found)


def _reuse(model, source, face_list, picked):
    """A new Regions drawing *picked* areas of *source*'s sketch, which
    stays where it is (SolidWorks: one sketch, several features). Placed
    beside the feature that first used the sketch, in the same frame."""
    from . import regions2d
    if not picked:
        return None
    root = regions2d.sketch_source(source) or source
    if any(n is not root and n.name == root.name
           for n in model.root.walk()):
        root.name = model.unique_name("regions")       # a name to point at
    # beside the feature that made the sketch, in its frame — but never
    # as a later child of a Difference (that one is subtracted: the
    # user's boss came out a CUT), nor inside a fillet / intersection
    anchor = root if root.type == "linear_extrude" else (
        root.parent if root.parent is not None else root)
    BOOLEANS = ("difference", "intersection", "fillet", "minkowski",
                "hull", "bevel", "shell")
    top = anchor
    while top.parent is not None and top.parent.type not in (
            "component", "root"):
        top = top.parent
    path, p = [], anchor
    while p is not top and p.parent is not None:
        path.append(p.parent)
        p = p.parent
    frame = None
    if any(n.type in BOOLEANS for n in path):
        # out of every boolean, to the Object's top level, in the
        # sketch's own place (one matrix: the moves / turns in between)
        from . import mesh
        stop = top.parent
        mat = mesh.ancestor_matrix(anchor, {}, stop=stop)
        if anchor.type == "linear_extrude":
            mat = mesh.mat_mul(mat, mesh.node_matrix(anchor, {}))
        frame = [[round(float(mat[r][c]), 9) for c in range(4)]
                 for r in range(4)]
        anchor = top
    parent = anchor.parent
    at = parent.children.index(anchor) + 1 if parent is not None else None
    reg = model.add_node("regions", {
        "seeds": [seed(face_list[i][0]) for i in picked],
        "inside": [face_list[i][2] for i in picked],
        regions2d.SOURCE: root.name},
        parent=parent, name=model.unique_name("regions"))
    if at is not None and parent.children.index(reg) != at:
        model.move_node(reg, parent, at)
    if frame is not None:
        holder = model.add_node("multmatrix", {"matrix": frame},
                                parent=parent,
                                name="Sketch place (%s)" % root.name)
        model.move_node(holder, parent, parent.children.index(reg))
        reg.parent.remove(reg)
        holder.add(reg)
        model.structure_changed.emit()
    model.node_changed.emit(reg)
    return reg


def _reindex(container, removed):
    """Rows left on *container* after shapes at *removed* (old child
    indices, as text) were taken out: later indices move down."""
    from . import sketch_constraints as sc
    gone = sorted(int(i) for i in removed)

    def fn(ref):
        idx, _, name = ref.partition(".")
        i = int(idx)
        return "%d.%s" % (i - sum(1 for g in gone if g < i), name)
    for row in sc.rows(container):
        row["refs"] = [fn(r) for r in row["refs"]]


_BUSY = False


def _match(face_list, point, inside):
    """The face standing for a remembered region: the one holding its
    seed when that face lies in the same shapes, else the nearest face
    that does, else the one under the seed."""
    under = face_at(face_list, tuple(point))
    if inside is None:
        return under
    if under is not None and face_list[under][2] == inside:
        return under
    same = [i for i, f in enumerate(face_list) if f[2] == inside]
    if not same:
        return under
    import math

    def dist(i):
        p = seed(face_list[i][0]) or point
        return math.hypot(p[0] - point[0], p[1] - point[1])
    return min(same, key=dist)


def refresh(model):
    """Every regions extrude follows its sketch: the faces holding its
    seed points, of the construction shapes beside it, re-unioned."""
    global _BUSY
    if _BUSY:
        return
    _BUSY = True
    try:
        from . import regions2d
        for node in list(model.root.walk()):
            if node.type == "regions":
                regions2d.track(node)        # its picks follow the shapes
        for poly in list(model.root.walk()):
            info = poly.params.get("regions") if poly.type == "polygon" \
                else None
            if not isinstance(info, dict) or poly.parent is None or \
                    poly.parent.parent is None:
                continue
            try:
                faces_ = faces(shapes_of(poly.parent.parent, True))
                picked = set()
                insides = info.get("inside") or []
                for k, p in enumerate(info.get("seeds") or []):
                    want = insides[k] if k < len(insides) else None
                    picked.add(_match(faces_, p, want))
                picked.discard(None)
                cs = union_of(faces_, picked)
                params = _outline(cs) if cs is not None else None
            except Exception:                 # no Manifold, odd shapes
                continue
            if not params:
                continue
            if params["points"] != poly.params.get("points") or \
                    params.get("paths") != poly.params.get("paths"):
                poly.params["points"] = params["points"]
                if "paths" in params:
                    poly.params["paths"] = params["paths"]
                else:
                    poly.params.pop("paths", None)
                # the seeds follow the regions they stand for
                info["seeds"] = [seed(faces_[i][0]) for i in sorted(picked)]
                info["inside"] = [faces_[i][2] for i in sorted(picked)]
                model.node_changed.emit(poly)
    finally:
        _BUSY = False


# ------------------------------------------------------- the scene tool
def _state(scene):
    st = getattr(scene, "_regions", None)
    if st is None:
        st = scene._regions = {"container": None, "faces": [],
                               "picked": set(), "items": [], "frame": None}
    return st


def drop(scene):
    st = _state(scene)
    for it in st["items"]:
        if it.scene() is not None:
            it.scene().removeItem(it)
    scene._regions = None


def _redraw(scene):
    from PyQt5.QtGui import QBrush, QColor, QPainterPath, QPen
    from PyQt5.QtWidgets import QGraphicsPathItem
    st = _state(scene)
    for it in st["items"]:
        if it.scene() is not None:
            it.scene().removeItem(it)
    st["items"] = []
    for i in st["picked"]:
        path = QPainterPath()
        path.setFillRule(0)                       # odd-even
        for loop in st["faces"][i][1]:
            path.moveTo(*loop[0])
            for p in loop[1:]:
                path.lineTo(*p)
            path.closeSubpath()
        item = QGraphicsPathItem(path, st["frame"])
        if st["frame"] is None:
            scene.addItem(item)
        item.setBrush(QBrush(QColor(60, 140, 255, 110)))
        item.setPen(QPen(QColor(30, 100, 230), 0))
        item.setZValue(50)
        st["items"].append(item)


def press(scene, event):
    from PyQt5.QtCore import Qt
    if event.button() == Qt.RightButton:
        finish(scene)
        event.accept()
        return
    if event.button() != Qt.LeftButton:
        return
    from .sketch_constrain_ui import _shape_items
    from .view2d_edit import in_frame_coords
    st = _state(scene)
    pos = event.scenePos()
    if st["container"] is None:
        for item in _shape_items(scene):
            q = in_frame_coords(item, pos)
            shapes = shapes_of(item.node.parent)
            got = faces(shapes)
            px = scene.views()[0].transform().m11() \
                if scene.views() else 1.0
            if face_at(got, (q.x(), q.y())) is not None or contour_pick(
                    shapes, got, (q.x(), q.y()), CONTOUR_PX / max(px, 1e-9)):
                st.update(container=item.node.parent, faces=got,
                          shapes=shapes, frame=item.parentItem(),
                          probe=item)
                break
        else:
            scene.status.emit("Extrude regions: click inside a region "
                              "of the sketch.")
            event.accept()
            return
    q = in_frame_coords(st["probe"], pos)
    views = scene.views()
    px = views[0].transform().m11() if views else 1.0
    group = contour_pick(st["shapes"], st["faces"], (q.x(), q.y()),
                         CONTOUR_PX / max(px, 1e-9))
    i = face_at(st["faces"], (q.x(), q.y()))
    if group:
        # a click ON an outline takes the area it closes, all of it
        if group <= st["picked"]:
            st["picked"] -= group
        else:
            st["picked"] |= group
        _redraw(scene)
        scene.status.emit("Extrude regions: %d chosen — Enter or "
                          "right-click extrudes them." % len(st["picked"]))
    elif i is not None:
        st["picked"] ^= {i}
        _redraw(scene)
        scene.status.emit("Extrude regions: %d chosen — Enter or "
                          "right-click extrudes them." % len(st["picked"]))
    event.accept()


CONTOUR_PX = 5        # a click this near an outline picks its contour


def _seg_dist(pt, loop):
    best = float("inf")
    for a, b in zip(loop, loop[1:] + loop[:1]):
        _t, q = _closest(pt, a, b)
        best = min(best, math.dist(pt, q))
    return best


def contour_pick(shapes, face_list, pt, tol):
    """The faces a click ON a contour stands for: on a closed shape's
    outline, every face inside that shape; on a line, the smallest face
    the line borders. An empty set when *pt* is on no edge."""
    from .mesh import collect_outlines, node_outlines, _oriented
    best = None
    for idx, s in enumerate(shapes):
        if s.type == "line":
            p = s.params
            try:
                a = (float(p["x1"]), float(p["y1"]))
                b = (float(p["x2"]), float(p["y2"]))
            except (KeyError, TypeError, ValueError):
                continue
            from . import sketch_arc
            pts = sketch_arc.points(a[0], a[1], b[0], b[1],
                                    sketch_arc.bulge_of(p))
            for q0, q1 in zip(pts, pts[1:]):
                d = math.dist(pt, _closest(pt, q0, q1)[1])
                if d <= tol and (best is None or d < best[0]):
                    best = (d, idx, (q0, q1))
            continue
        loops = collect_outlines(s) or _oriented(s, node_outlines(s, {}))
        for lp in loops:
            lp = [(float(x), float(y)) for x, y in lp]
            if len(lp) < 2:
                continue
            d = _seg_dist(pt, lp)
            if d <= tol and (best is None or d < best[0]):
                best = (d, idx, None)
    if best is None:
        return set()
    _d, idx, seg = best
    if seg is None:
        return {i for i, f in enumerate(face_list) if idx in f[2]}
    # faces with a boundary run lying on this line
    a, b = seg
    touching = []
    for i, (cs, loops, *_r) in enumerate(face_list):
        for lp in loops:
            if any(math.dist(m, _closest(m, a, b)[1]) < 1e-3 and
                   math.dist(p1, p2) > 1e-6
                   for p1, p2 in zip(lp, lp[1:] + lp[:1])
                   for m in [((p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2)]):
                touching.append((cs.area(), i))
                break
    return {min(touching)[1]} if touching else set()


def finish(scene):
    st = _state(scene)
    ext = None
    if st["container"] is not None and st["picked"]:
        build = make if scene.tool == MAKE else extrude
        ext = build(scene.model, st["container"], st["faces"],
                    st["picked"], hide=st.get("shapes"))
    drop(scene)
    if ext is not None:
        scene.node_created.emit(ext)
    return ext


def key(scene, event):
    from PyQt5.QtCore import Qt
    if event.key() in (Qt.Key_Return, Qt.Key_Enter):
        finish(scene)
        return True
    if event.key() == Qt.Key_Escape:
        drop(scene)
        return True
    return False


# ------------------------------------------------------- in the 3D view
def _slab_tris(cs, matrix, height=0.02):
    """A face as a slab placed in the world: thin for picking, the
    extrude's height for the preview."""
    import manifold3d as m
    from .fillet_pick import _apply
    mesh_ = m.Manifold.extrude(cs, height).to_mesh()
    verts = [tuple(float(c) for c in v[:3]) for v in mesh_.vert_properties]
    return [tuple(_apply(matrix, verts[i]) for i in tri)
            for tri in mesh_.tri_verts]


#: what a sketch already made something of sits under
USED_BY = ("linear_extrude", "rotate_extrude", "regions", "sweep",
           "section_loft", "loft", "difference", "intersection")


def used(node):
    """True when *node* (a sketch or its container) is already part of
    a feature — an extruded Regions' rectangle is not a free sketch to
    pick regions of again (the user's side-face boss picked it)."""
    probe = node
    while probe is not None:
        if probe.type in USED_BY:
            return True
        probe = probe.parent
    return False


def free_shapes(window):
    """2D shapes in the scope that no feature uses yet."""
    from .model import SHAPE_2D
    scope = window._render_scope()[0]
    return [n for n in scope.walk() if n.category == SHAPE_2D
            and n.visible and not used(n)]


def last_sketch(window):
    """The shapes of the ONE sketch no feature uses yet, else [].

    SolidWorks leaves the sketch just finished selected, so Extruded
    Boss opens its window on it; here leaving the sketch (Esc, Exit
    Sketch) clears the selection and the Boss asked for a click on the
    sketch's region instead (2026-12-11, the user: "Extrude opens its
    window without the tree click"). Construction shapes (a reference
    point copied in for a dimension, a centerline) do not count and are
    not extruded; two free sketches still ask which."""
    from .sketch_tools2 import is_construction
    shapes = []
    for n in free_shapes(window):
        if is_construction(n):
            continue
        # a shape copied round by a sketch pattern is the PATTERN (the
        # flange's six holes cut as one — Exercise 15)
        up = n
        while up.parent is not None and _in_pattern(up.parent):
            up = up.parent
        if up not in shapes:
            shapes.append(up)
    parents = {id(n.parent) for n in shapes}
    if len(parents) != 1:
        return []
    # ... and only a sketch DRAWN here, by hand: an old loose shape (a
    # program's, a file's) still gets the toggles to choose with
    drawn = getattr(window, "_last_drawn", None)
    if drawn is None:
        return []
    while drawn.parent is not None and _in_pattern(drawn.parent):
        drawn = drawn.parent
    if drawn.parent is None or id(drawn.parent) not in parents:
        # an undo rebuilt the tree (new nodes): the same shape by name
        name = getattr(drawn, "name", None)
        if not name or not any(n.name == name for n in shapes):
            return []
    return shapes


def note_drawn(window, node):
    """A shape drawn by mouse (2D sketch or 3D sketch): its sketch is the
    one `last_sketch` may hand to Extrude / Revolve / Cut."""
    if window is not None and node is not None:
        window._last_drawn = node


def sketch_container(window):
    """The group whose sketch shapes overlap into regions: the selected
    shape's, else the first in the scope with two or more."""
    from .model import SHAPE_2D
    scope = window._render_scope()[0]
    sel = [n for n in window.builder.active_tree().selected_nodes()] \
        if hasattr(window.builder.active_tree(), "selected_nodes") else []
    for n in sel:
        # an extruded sketch picked again (the feature, its Regions or one
        # of its shapes): its regions are offered for another feature
        reg = _regions_of(n)
        if reg is not None:
            return reg
        if n.category == SHAPE_2D and n.parent is not None:
            return n.parent
        if len(shapes_of(n)) >= 2:
            return n
    for n in scope.walk():
        if len(shapes_of(n)) >= 2 and not used(n):
            return n
    # a single line the part's outline may close areas with (the user's
    # line across the lever)
    for n in scope.walk():
        if not used(n) and any(c.type == "line" for c in shapes_of(n)):
            return n
    # one closed shape (a hole's circle) the part's section splits into
    # areas: the latest sketch holding any (the user's pivot hole)
    for n in reversed(list(scope.walk())):
        if not used(n) and shapes_of(n):
            return n
    # every sketch already used: the latest extruded one, for another
    # feature at another thickness
    for n in reversed(list(scope.walk())):
        if n.type == "regions" and len(faces(shapes_of(n))) > 1:
            return n
    return None


def reusable(window):
    """The latest extruded sketch in the scope with regions to offer
    again, or None."""
    scope = window._render_scope()[0]
    for n in reversed(list(scope.walk())):
        from . import regions2d
        if (n.type == "regions" and not n.params.get("sketch_of")
                or regions2d._extrude_sketch(n)) and faces(shapes_of(n)):
            return n
    return None


def _regions_of(node):
    """The EXTRUDED Regions *node* is, holds (one extrude round it) or
    sits in — one not yet extruded is simply extruded, never reused."""
    from . import regions2d
    if regions2d._extrude_sketch(node):
        return node
    if node.parent is not None and regions2d._extrude_sketch(node.parent):
        return node.parent
    reg = None
    if node.type == "regions":
        reg = node
    elif node.parent is not None and node.parent.type == "regions":
        reg = node.parent
    elif node.type == "linear_extrude" and len(node.children) == 1 and \
            node.children[0].type == "regions":
        reg = node.children[0]
    if reg is not None and reg.params.get("sketch_of"):
        from . import regions2d             # a reuse: the sketch it reuses
        return regions2d.sketch_source(reg)
    if reg is None or not used(reg.parent or reg):
        return None
    return reg


def overlapping(container):
    """True when the container's shapes cut each other into more
    regions than there are shapes (a circle ON a rectangle)."""
    return overlapping_shapes(shapes_of(container))


def overlapping_shapes(shapes):
    if len(shapes) < 2:
        return False
    face_list = faces(shapes)
    got = len(face_list)
    if got > len(shapes):
        return True
    # a face inside two shapes at once: a circle in a circle (a washer)
    # or shapes overlapping — what a plain extrude would fill in
    if any(len(f[2]) > 1 for f in face_list):
        return True
    # lines bridging shapes (two circles joined by two lines) add a band
    lines = [n for n in shapes if n.type == "line"]
    return bool(lines) and got > len(shapes) - len(lines)


def own_picks(own_shapes, face_list, picked):
    """(faces of *own_shapes*, keys) standing for the *picked* areas of
    *face_list* (cut with the part's outline too) when every one lies in
    an area the sketch's own lines close — else None."""
    try:
        own = faces(own_shapes)
    except Exception:
        return None
    if not own:
        return None
    keys = set()
    for i in picked:
        at = seed(face_list[i][0])
        k = face_at(own, tuple(at)) if at else None
        if k is None:
            return None
        keys.add(k)
    return own, keys


def overlap_container(window, nodes):
    """The sketch an Extruded Boss on *nodes* (or nothing selected)
    should split into regions, or None."""
    from .model import SHAPE_2D
    if nodes:
        seen = []
        for n in nodes:
            c = n.parent if n.category == SHAPE_2D else n
            if c is not None and c not in seen:
                seen.append(c)
        cands = seen
    else:
        c = sketch_container(window)
        cands = [c] if c is not None else []
    for c in cands:
        reg = _regions_of(c)
        if reg is not None:
            # an extruded sketch: its other regions, for another feature
            if len(faces(shapes_of(reg))) > 1:
                return reg
            continue
        if used(c):
            continue
        try:
            if overlapping(c):
                return c
            # loose lines — or, with nothing selected, a lone circle /
            # rectangle — the parts' outline closes into areas (a shape
            # SELECTED is extruded whole)
            shapes = shapes_of(c)
            # a SLOT is a closed contour (the user's slot on the rib's
            # slope, drawn from the face's edge: clipped to the face, its
            # round end was never cut into the block) — only thin sketch
            # lines need the model's edges to close
            from . import cut_feature, slot2d

            def loose(n):
                try:
                    return n.type == "line" and not slot2d.is_slot(n) and \
                        float(n.params.get("width", 0.2) or 0.2) <= \
                        cut_feature.THIN_LINE
                except (TypeError, ValueError):
                    return False
            closed = [n for n in shapes if not loose(n)]
            if any(loose(n) for n in shapes) or \
                    (shapes and not nodes and not all(
                        n.type == "line" for n in closed)):
                from . import sketch_section
                more, ghost = sketch_section.with_section(window, c,
                                                          shapes)
                if ghost is not None and faces(more):
                    return c
        except Exception:                     # no Manifold, odd shapes
            return None
    return None


def self_closed(shapes, tol=2e-3):
    """True when the sketch has lines and every line end lies on another
    shape (an end, a circle's rim or a line): nothing is left loose for
    the part's outline to close."""
    lines = [s for s in shapes if s.type == "line"]
    if not lines:
        return False
    circles = [s for s in shapes if s.type == "circle"]
    ends = []
    for s in lines:
        p = s.params
        ends.append((s, (p["x1"], p["y1"])))
        ends.append((s, (p["x2"], p["y2"])))

    def on_shape(owner, pt):
        for o, q in ends:
            if o is not owner and math.dist(pt, q) < tol:
                return True
        for c in circles:
            cp = c.params
            d = math.hypot(pt[0] - cp["x"], pt[1] - cp["y"])
            if abs(d - cp["radius"]) < tol:
                return True
        return False
    return all(on_shape(s, pt) for s, pt in ends)


def start_3d(window, container=None, make_only=False, cut=False,
             window_at_once=False, on_nothing=None, preselect=None):
    """Pick regions on the 3D view: the region under the mouse lights
    up, a click keeps it (again drops it), Esc or right-click extrudes
    what was picked. False when no sketch has regions. *window_at_once*:
    the first click makes the feature and opens its window, where the
    direction and depth are set (the user had nowhere to reverse it);
    Shift+click collects several areas first."""
    from . import mesh, region_panel
    try:                    # a cancelled extrude's Regions: its shapes
        tidy(window, container)            # count again (the user)
    except Exception:
        pass
    container = container or sketch_container(window)
    if container is None:
        window.statusBar().showMessage(
            "Extrude regions: draw overlapping 2D shapes first (a "
            "rectangle and a circle on it).", 6000)
        return False
    # the parts' outline at the sketch's plane closes areas with its
    # lines (the user's line across the lever, "select the top")
    from . import sketch_section
    own = shapes_of(container)
    if not cut and self_closed(own):
        # every line already ends on another shape: the sketch closes its
        # own areas, and the part's outline only swallows the thin ones
        # (the slivers between a tangent line and two circles - the
        # flange of Exercise 010)
        shapes, ghost = list(own), None
    else:
        shapes, ghost = sketch_section.with_section(
            window, container, own)
    face_list = faces(shapes)
    if not face_list:
        return False
    scope = window._render_scope()[0]
    iso = scope if scope is not window.model.root else None
    with window._isolated_frame(iso):
        mat = mesh.ancestor_matrix(container, {}, stop=iso)
        mat = mesh.mat_mul(mat, mesh.node_matrix(container, {}))
    groups = [(i, _slab_tris(cs, mat)) for i, (cs, *_l) in
              enumerate(face_list)]
    # what is picked shows as the solid it will make (SolidWorks' yellow
    # preview), the default height
    tris = {i: _slab_tris(cs, mat, HEIGHT) for i, (cs, *_l) in
            enumerate(face_list)}
    picked = set()
    view = window.view3d
    from .fillet_pick import _apply
    lift = 0.05                    # just above the sketch, never inside it
    lines = []
    shown = []
    for k, (_cs, loops, *_m) in enumerate(face_list):
        world = []
        for loop in loops:
            pts = [_apply(mat, (x, y, lift)) for x, y in loop]
            lines.append(pts + pts[:1])
            world.append(pts)
        at = seed(_cs)
        if at:
            shown.append((world, _apply(mat, (at[0], at[1], lift)), k + 1))
    from . import region_show
    region_show.start(window, shown)

    def banner():
        if make_only:
            return ("Create Region: click the regions to keep (%d picked) "
                    "· Esc or right-click makes it" % len(picked))
        if cut:
            return ("Extruded Cut — Selected Contours: click the area to "
                    "cut away (%d picked) · OK in its window cuts"
                    % len(picked))
        return ("Extruded Boss/Base — Selected Contours: click the "
                "regions to extrude (%d picked) · OK in its window "
                "makes it" % len(picked))

    def on_pick(desc, key):
        nonlocal shapes, face_list, picked, ghost
        if desc is None:                       # done
            region_panel.close(window)
            region_show.stop(window)
            view.set_highlight_mesh([])
            if not picked and on_nothing is not None:
                on_nothing()
                return
            if picked and ghost is not None:
                # areas the sketch's OWN lines close are taken whole, the
                # part's outline left out: split by its grown outline, a
                # leg drawn under a plate came out 0.05 mm below it where
                # the push back could not follow an arc (Exercise 53)
                own = own_picks(shapes_of(container), face_list, picked)
                if own is not None:
                    face_list, picked = own[0], set(own[1])
                    shapes = [s for s in shapes if s is not ghost]
                    ghost = None
            if picked and ghost is not None:
                # the section the picked areas rely on: kept in the sketch
                real = sketch_section.keep(window.model, container, ghost)
                shapes = [real if s is ghost else s for s in shapes]
            if make_only:
                reg = make(window.model, container, face_list, picked,
                           hide=shapes) if picked else None
                if reg is not None:
                    window.statusBar().showMessage(
                        "Regions made from %d region(s) — extrude or "
                        "revolve it when you like." % len(picked), 6000)
                return
            ext = extrude(window.model, container, face_list, picked,
                          hide=shapes) if picked else None
            if ext is not None and not cut and ghost is not None:
                # a boss closed with the model's edges FUSES with the part
                # (regions2d `fuse`: pushed into it along those edges)
                reg = next((n for n in ext.walk()
                            if n.type == "regions"), None)
                if reg is not None:
                    reg.params["fuse"] = True
                    window.model.node_changed.emit(reg)
            if ext is not None:
                window.statusBar().showMessage(
                    "Extruded %d region(s) — drag the arrow or set the "
                    "height in Properties." % len(picked), 6000)
                if window_at_once:
                    _open_window(window, ext, cut)
                else:
                    try:
                        from . import drag_feature
                        drag_feature.start(window, ext, quiet=True,
                                           created=True)
                    except Exception:          # pragma: no cover
                        pass
                    if cut:
                        # what the window's Operation ▸ Cut does
                        from . import extrude_panel
                        panel = extrude_panel._panel(window)
                        box = panel.fields.get("operation") if panel \
                            else None
                        if box is not None:
                            box.setCurrentIndex(box.findData("cut"))
                        else:
                            extrude_panel.set_operation(window.model, ext,
                                                        "cut")
            return
        picked.symmetric_difference_update({key})
        # shown as the region filled and numbered (region_show), not a
        # slab seen only through the holes
        region_show.set_picked(window, picked)
        arm()
        if window_at_once and picked:
            from PyQt5.QtCore import Qt, QTimer
            from PyQt5.QtWidgets import QApplication
            if not QApplication.keyboardModifiers() & Qt.ShiftModifier:
                QTimer.singleShot(0, view.cancel_pick)

    def arm():
        view.pick_lines = lines        # every region's edges, seen
        view.start_pick(on_pick, groups=groups, banner=banner(),
                        done=make_only, labeler=lambda _d, k: "Region — click to %s" % (
                            "drop" if k in picked else "keep"))
        region_panel.update(window, len(picked),
                            region_show.label(picked, len(face_list)))

    def cancel():
        picked.clear()
        view.cancel_pick()
    if not make_only:
        # the Extrude window, not a Done button over the view (2026-11-10,
        # the user: "we don't want to see Done — it's the window")
        region_panel.open(window, cut, ok=view.cancel_pick, cancel=cancel)
    arm()
    if preselect is not None and 0 <= preselect < len(face_list):
        on_pick({"kind": "face"}, preselect)   # the click that chose it
    if window_at_once:
        # lines closing a loop by themselves: THAT area, nothing to ask
        try:
            own = faces(shapes_of(container))
            key = face_at(face_list, seed(own[0][0])) if len(own) == 1 \
                else None
        except Exception:
            key = None
        if key is None and len(face_list) == 2:
            # a chain and the part's edges: the area they fence off, not
            # the rest of the face (the user had to find a second step,
            # pressed Done, and nothing was cut)
            key = min((0, 1), key=lambda i: face_list[i][0].area())
        if key is not None:
            on_pick({"kind": "face"}, key)
    return True


def _open_window(window, ext, cut):
    """The new feature's Extrude window. A cut is one first — one side,
    blind, as every cut starts — so the window is titled and set for it."""
    from . import drag_feature, extrude_panel
    model = window.model
    try:
        if not cut:
            # a boss opens at the default height, as a rectangle's does
            model.set_param(ext, "height", HEIGHT)
            drag = drag_feature.start(window, ext, quiet=True, panel=True)
            if drag is not None:
                drag.on_cancel = lambda: take_back(model, ext) or \
                    model.remove_node(extrude_panel._holder(ext))
            return
        if not extrude_panel.set_operation(model, ext, "cut"):
            drag_feature.start(window, ext, quiet=True, created=True)
            return
        model.set_param(ext, "extent", "")
        model.set_param(ext, "center", False)
        model.set_param(ext, "reverse", True)
        model.set_param(ext, "height", HEIGHT)
        holder = extrude_panel._holder(ext)
        drag = drag_feature.start(window, ext, quiet=True, panel=True)
        if drag is not None:
            def undo():
                if take_back(model, ext):
                    return
                diff = holder.parent
                model.remove_node(holder)
                if diff is not None and len(diff.children) == 1:
                    model.ungroup(diff)
            drag.on_cancel = undo
    except Exception:                      # pragma: no cover
        import traceback
        traceback.print_exc()


def _shape_section(s):
    from .mesh import collect_outlines, node_outlines, _oriented
    outlines = collect_outlines(s) or _oriented(s, node_outlines(s, {}))
    return _cross_section(outlines)


def solid_faces(shapes, face_list):
    """The faces that are material, not holes: a face is a HOLE when the
    shapes it lies in nest an even number deep — a circle wholly inside
    another (the lever's bore) — while shapes that merely overlap (a
    circle on a rectangle's corner) stay solid where they meet."""
    secs = {}
    for i, s in enumerate(shapes):
        try:
            secs[i] = _shape_section(s)
        except Exception:
            secs[i] = None

    def within(b, a):
        A, B = secs.get(a), secs.get(b)
        if A is None or B is None or A.is_empty() or B.is_empty():
            return False
        return (B - A).area() < 1e-6 * max(B.area(), 1e-9) \
            and B.area() < A.area()
    out = []
    for i, (_cs, _loops, inside) in enumerate(face_list):
        inside = list(inside)
        # the deepest chain of shapes nested one inside the next
        depth = {}
        for a in sorted(inside, key=lambda k: -(secs[k].area()
                                                if secs.get(k) else 0)):
            depth[a] = 1 + max((depth[b] for b in depth if within(a, b)),
                               default=0)
        if max(depth.values(), default=1) % 2 == 1:
            out.append(i)
    # a contour inside another is a hole whatever draws it (2026-11-13,
    # the user's lug: lines and an arc round a Ø47 circle — no shape held
    # the circle, so it was filled): enclosed by an odd number of the
    # other faces' outer outlines, a face is a hole
    try:
        holes = _enclosed_odd(face_list)
    except Exception:                          # no Manifold
        holes = set()
    return [i for i in out if i not in holes]


def _enclosed_odd(face_list):
    """Indices of the faces lying inside an ODD number of the other
    faces' outlines (their own holes filled)."""
    import manifold3d as m

    def signed(loop):
        return sum(loop[k][0] * loop[(k + 1) % len(loop)][1] -
                   loop[(k + 1) % len(loop)][0] * loop[k][1]
                   for k in range(len(loop))) / 2
    filled = []
    for cs, loops, _in in face_list:
        outer = [[(float(x), float(y)) for x, y in lp] for lp in loops
                 if len(lp) >= 3 and signed(lp) > 0]
        filled.append(m.CrossSection(outer, m.FillRule.Positive)
                      if outer else None)
    holes = set()
    for i, (cs, _l, _in) in enumerate(face_list):
        area = cs.area()
        if area <= 0:
            continue
        n = 0
        for j, f in enumerate(filled):
            if j == i or f is None or f.area() <= area:
                continue
            if (cs - f).area() < 1e-6 * area:
                n += 1
        if n % 2 == 1:
            holes.add(i)
    return holes


#: what may hold a sketch without making it 3D: the plane's rotate, an
#: Object, a group, a move
SKETCH_HOLDERS = ("rotate", "translate", "mirror", "scale", "multmatrix",
                  "union", "component", "color")


def extrude_targets(nodes):
    """What an extrude of *nodes* should wrap: the 2D content INSIDE the
    plane's rotate, never the rotate (an extrude round a turned 2D shape
    makes nothing — the user's Front-plane lever). An Object, a sketch
    group or a move holding only 2D is looked into; a shape inside an
    unextruded Regions stands for the Regions."""
    from .model import SHAPE_2D

    def flat(n):
        return not any(c.category == "3d" or c.type in (
            "linear_extrude", "rotate_extrude", "reference", "sweep",
            "section_loft") for c in n.walk())
    out = []
    for n in nodes:
        if n.category == SHAPE_2D and n.parent is not None and \
                n.parent.type == "regions":
            n = n.parent
        m = n
        while m.type in SKETCH_HOLDERS and m.children and flat(m):
            kids = [c for c in m.children if c.visible]
            if kids and all(c.category == SHAPE_2D or c.type == "regions"
                            for c in kids):
                regions = [c for c in kids if c.type == "regions"]
                m = None
                out.extend(regions or kids)
                break
            if len(kids) == 1:
                m = kids[0]
                continue
            break
        if m is not None:
            out.append(m)
    seen, uniq = set(), []
    for n in out:
        if id(n) not in seen:
            seen.add(id(n))
            uniq.append(n)
    return uniq


def whole_sketch(nodes):
    """ONE shape of a sketch on a main plane selected: the whole sketch
    — its loose sibling shapes and sketch patterns — as SolidWorks takes
    a sketch, not a single entity of it (2026-12-12, the flange
    coupling: the bore was cut and its patterned bolt holes left
    standing). Anything else comes back as it is."""
    from .model import SHAPE_2D
    if len(nodes) != 1 or nodes[0].category != SHAPE_2D:
        return nodes
    node = nodes[0]
    container = node.parent
    if container is None or used(container):
        return nodes
    from .sketch_focus import FEATURES
    probe = container
    while probe is not None:
        if probe.type in FEATURES:
            return nodes                # inside a feature: as it is
        probe = probe.parent
    if node.params.get("modifier") == "%":
        return nodes
    from . import slot2d
    if node.type == "line" and not slot2d.is_slot(node):
        # a LINE is the one just drawn, still selected: the regions are
        # the user's to pick (the lever's Selected Contours)
        return nodes
    mates = shapes_of(container)
    if node in mates and _nested_in_another(node, mates):
        # a circle drawn INSIDE another of the sketch is ITS area — the
        # whole sketch made it a hole and cut the ring round it (the
        # Light Mount's Ø12 inside the Ø22, 2026-12-12)
        return nodes
    return mates if node in mates and len(mates) > 1 else nodes


def _nested_in_another(node, mates):
    """True when *node*'s area lies wholly inside another shape's."""
    try:
        mine = _shape_section(node)
    except Exception:
        return False
    if mine is None or mine.is_empty():
        return False
    for other in mates:
        if other is node:
            continue
        try:
            big = _shape_section(other)
        except Exception:
            continue
        if big is None or big.is_empty() or big.area() <= mine.area():
            continue
        if (mine - big).area() < 1e-6 * mine.area():
            return True
    return False


def extrude_selection(window, nodes, cut=False, ask_touching=False):
    """Extruded Boss on SELECTED sketch shapes — lines, a polygon's
    sides, circles: the area they close is extruded at once, holes left
    out, no regions to click (the user: "as simple as possible"). False
    when the selection is not such a sketch (a single closed shape
    extrudes the usual way)."""
    from .model import SHAPE_2D
    if cut:
        # a CUT from one selected shape takes its whole sketch (a Boss
        # with the circle just drawn still selected asks for the regions)
        nodes = whole_sketch(nodes)
    shapes = [n for n in nodes if n.category == SHAPE_2D or
              _pattern_2d(n)]
    if not shapes or len(shapes) != len(nodes):
        return False
    container = shapes[0].parent
    if container is None or any(s.parent is not container
                                for s in shapes) or used(container):
        return False
    shapes.sort(key=container.children.index)
    has_lines = any(s.type == "line" for s in shapes)
    try:
        if not cut and not has_lines and (len(shapes) < 2 or
                                          not overlapping_shapes(shapes)):
            return False
        face_list = faces(shapes)
    except Exception:                         # no Manifold, odd shapes
        return False
    keep = solid_faces(shapes, face_list)
    if not keep:
        # closes nothing (often just the line drawn last, still
        # selected): ask for the regions the usual way
        return False
    if _dividing_line(shapes, face_list, keep) or (
            ask_touching and _touching(face_list, keep)):
        # lines inside an outline split it into areas side by side (the
        # stool's seat-and-front strip and the end wall's panel): which
        # to extrude is the user's choice, as SolidWorks' Selected
        # Contours — the whole outline was taken at once
        return False
    ext = extrude(window.model, container, face_list, keep, hide=shapes)
    if ext is None:
        return False
    window.statusBar().showMessage(
        "Extruded the area the %d selected shape(s) close — drag the "
        "arrow or set the height in Properties." % len(shapes), 6000)
    try:
        from . import drag_feature
        drag_feature.start(window, ext, quiet=True, created=True)
    except Exception:                          # pragma: no cover
        pass
    if cut:
        # Extruded Cut on selected shapes: the whole area they close is
        # cut — no piece left standing where a part's outline split it
        _make_cut(window, ext)
    return True


def _touching(face_list, keep):
    """Two kept areas sharing an edge. A whole sketch taken because it was
    just left (not selected by hand): lines tangent to a circle close a
    triangle against the circle's disc — Exercise 14's web filled the
    lug's bore — so the user picks, as SolidWorks' Selected Contours."""
    if len(keep) < 2:
        return False
    cs = [face_list[i][0] for i in keep]
    union = cs[0]
    for c in cs[1:]:
        union = union + c
    return len(union.decompose()) < len(cs)


def _dividing_line(shapes, face_list, keep):
    """True when a selected straight line has kept area on BOTH sides
    at its middle: it divides the outline (the stool's inner lines)
    rather than bounding it (the lever's sides, which have air beyond)."""
    if len(keep) < 2:
        return False
    loops = [face_list[i][1] for i in keep]

    def solid(pt):
        return any(sum(_inside(pt, lp) for lp in ls) % 2 for ls in loops)
    from . import sketch_arc
    for s in shapes:
        if s.type != "line" or sketch_arc.is_arc(s):
            continue
        p = s.params
        try:
            ax, ay = float(p["x1"]), float(p["y1"])
            bx, by = float(p["x2"]), float(p["y2"])
        except (KeyError, TypeError, ValueError):
            continue
        L = math.hypot(bx - ax, by - ay)
        if L < 1e-6:
            continue
        mx, my = (ax + bx) / 2.0, (ay + by) / 2.0
        nx, ny = -(by - ay) / L * 0.05, (bx - ax) / L * 0.05
        if solid((mx + nx, my + ny)) and solid((mx - nx, my - ny)):
            return True
    return False


def _make_cut(window, ext):
    """What the Extrude window's Operation ▸ Cut does."""
    from . import extrude_panel
    panel = extrude_panel._panel(window)
    box = panel.fields.get("operation") if panel else None
    if box is not None:
        box.setCurrentIndex(box.findData("cut"))
    else:
        extrude_panel.set_operation(window.model, ext, "cut")


def from_selection(window):
    """Create Region on the shapes selected (in the sketch or the tree):
    the area they enclose — closed lines, a polygon, shapes on shapes —
    becomes one Regions node holding them. False when nothing usable is
    selected (the tool then asks for clicks on the regions)."""
    from .model import SHAPE_2D
    nodes = window.builder.active_tree().selected_nodes()
    shapes = [n for n in nodes if n.category == SHAPE_2D
              and n.parent is not None]
    if not shapes:
        return False
    container = shapes[0].parent
    shapes = [s for s in shapes if s.parent is container]
    face_list = faces(shapes)
    if not face_list:
        window.statusBar().showMessage(
            "Create Region: the selected shapes enclose nothing — join "
            "the lines end to end into a closed shape.", 7000)
        return True
    reg = make(window.model, container, face_list,
               solid_faces(shapes, face_list), hide=shapes)
    if reg is not None:
        window.builder.active_tree().select_nodes([reg])
        window.statusBar().showMessage(
            "Region made from %d shape(s)." % len(shapes), 6000)
    return True


# --------------------------------------------- planar arrangement
SNAP = 1e-4            # mm: crossing points this close are one vertex


def _seg_cross(a, b, c, d):
    """Parameters (t on ab, u on cd) where the segments meet, or None."""
    rx, ry = b[0] - a[0], b[1] - a[1]
    sx, sy = d[0] - c[0], d[1] - c[1]
    den = rx * sy - ry * sx
    if abs(den) < 1e-12:
        return None
    qx, qy = c[0] - a[0], c[1] - a[1]
    t = (qx * sy - qy * sx) / den
    u = (qx * ry - qy * rx) / den
    e = 1e-9
    if -e <= t <= 1 + e and -e <= u <= 1 + e:
        return min(1.0, max(0.0, t)), min(1.0, max(0.0, u))
    return None


def _closest(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy
                                                     or 1)
    t = min(1.0, max(0.0, t))
    return t, (a[0] + t * dx, a[1] + t * dy)


#: mm: two line / arc ENDS this close are one point. Trimming, mirroring
#: and filleting round each piece's ends on their own, so a loop the user
#: closed came back a few hundredths apart (0.012 mm where an arc met its
#: neighbour) and the picker never saw the area it closed
END_JOIN = 0.05


def _join_ends(segs, loose):
    """*segs* with the free ends of the loose segments that lie within
    END_JOIN of another loose segment's end moved onto one point."""
    segs = [list(s) for s in segs]
    # an end shared by two pieces of one curve is not free
    count = {}
    for i in loose:
        for k in (0, 1):
            key = (round(segs[i][k][0] / JOIN), round(segs[i][k][1] / JOIN))
            count[key] = count.get(key, 0) + 1
    free = [(i, k) for i in loose for k in (0, 1)
            if count[(round(segs[i][k][0] / JOIN),
                      round(segs[i][k][1] / JOIN))] == 1]
    done = set()
    for a, (i, k) in enumerate(free):
        if (i, k) in done:
            continue
        p = segs[i][k]
        best = None
        for j, m in free[a + 1:]:
            if j == i or (j, m) in done:
                continue
            d = math.dist(p, segs[j][m])
            if d < END_JOIN and (best is None or d < best[0]):
                best = (d, j, m)
        if best is not None:
            _d, j, m = best
            q = segs[j][m]
            mid = ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)
            segs[i][k] = segs[j][m] = mid
            done.update({(i, k), (j, m)})
    return [tuple(s) for s in segs]


def arrangement(segs, loose, inside=None):
    """The bounded faces [loop counter-clockwise] the segments cut the
    plane into. *segs* [(a, b)]; *loose* the indices of segments whose
    ENDS may rest on another segment up to REST away (a drawn line
    ending on a circle's true arc, just off its polygon); *inside(p)*
    tells whether a point lies inside a closed shape."""
    segs = [(tuple(map(float, a)), tuple(map(float, b))) for a, b in segs
            if math.dist(a, b) > SNAP]
    n = len(segs)
    segs = _join_ends(segs, [i for i in loose if i < n])
    cuts = [[0.0, 1.0] for _ in range(n)]
    ends = [list(s) for s in segs]
    # a loose end stopping short of another segment is carried on to
    # it: along its own line first, else to a corner or the nearest
    # point. An end INSIDE a shape stays — the line's own crossing joins
    # it and the stub inside is dropped (moving it onto the rim bent the
    # line back across the circle, cutting crumbs off it)
    for i in loose:
        if i >= n:
            continue
        for k in (0, 1):
            p, o = ends[i][k], ends[i][1 - k]
            within = inside is not None and inside(p)
            ln = math.dist(p, o)
            d = ((p[0] - o[0]) / ln, (p[1] - o[1]) / ln)
            # (inside: only straight on, and only over the part's outline
            # being grown: a line drawn ON the part's edge is 0.05 inside
            # it, and with its stub dropped closed nothing, the user's)
            reach = ON_EDGE if within else REST
            ray = (p, (p[0] + d[0] * reach, p[1] + d[1] * reach))
            best = None
            for j in range(n):
                if j == i:
                    continue
                hit = _seg_cross(*ray, *segs[j])
                if hit and (best is None or hit[0] < best[0]):
                    best = (hit[0], j, hit[1])
            if best is not None:
                t, j, u = best
                q = (p[0] + d[0] * reach * t, p[1] + d[1] * reach * t)
                if math.dist(p, q) > SNAP:
                    ends[i][k] = q
                    cuts[j].append(u)
                continue
            if within:
                continue
            near = None
            for j in range(n):
                if j == i:
                    continue
                t, q = _closest(p, *segs[j])
                dist = math.dist(p, q)
                # a corner within reach wins
                for tt, corner in ((0.0, segs[j][0]), (1.0, segs[j][1])):
                    if math.dist(p, corner) < REST:
                        t, q, dist = tt, corner, math.dist(p, corner) - REST
                        break
                if dist < REST and (near is None or dist < near[0]):
                    near = (dist, j, t, q)
            if near and math.dist(p, near[3]) > SNAP:
                ends[i][k] = near[3]
                cuts[near[1]].append(near[2])
    segs = [tuple(e) for e in ends]
    box = [(min(a[0], b[0]), max(a[0], b[0]), min(a[1], b[1]),
            max(a[1], b[1])) for a, b in segs]
    order = sorted(range(n), key=lambda i: box[i][0])
    for k, i in enumerate(order):
        for j in order[k + 1:]:
            if box[j][0] > box[i][1] + SNAP:
                break
            if box[j][3] < box[i][2] - SNAP or box[j][2] > box[i][3] + SNAP:
                continue
            # an end touching the other segment: they meet THERE. Tried
            # first — a line drawn tangent to a circle runs nearly along
            # the polygon side it starts on, and the crossing of two such
            # sides is ill-conditioned (it landed 0.01 mm along them and
            # left sliver faces at every tangent point)
            touched = False
            for (s_, o) in ((i, j), (j, i)):
                for p in segs[s_]:
                    t, q = _closest(p, *segs[o])
                    if math.dist(p, q) < SNAP:
                        cuts[o].append(t)
                        touched = True
            if touched:
                continue
            hit = _seg_cross(*segs[i], *segs[j])
            if hit:
                cuts[i].append(hit[0])
                cuts[j].append(hit[1])
    keys, pts = {}, []

    def vid(p):
        key = (round(p[0] / SNAP), round(p[1] / SNAP))
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                v = keys.get((key[0] + dx, key[1] + dy))
                if v is not None:
                    return v
        keys[key] = len(pts)
        pts.append(p)
        return keys[key]
    edges = set()
    for (a, b), ts in zip(segs, cuts):
        ts = sorted(set(round(t, 12) for t in ts))
        vs = [vid((a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])))
              for t in ts]
        for u, v in zip(vs, vs[1:]):
            if u != v:
                edges.add((min(u, v), max(u, v)))
    adj = {}
    for u, v in edges:
        adj.setdefault(u, set()).add(v)
        adj.setdefault(v, set()).add(u)
    # dangling ends bound nothing
    stack = [v for v, s in adj.items() if len(s) < 2]
    while stack:
        v = stack.pop()
        for w in adj.pop(v, ()):
            if w in adj:
                adj[w].discard(v)
                if len(adj[w]) < 2:
                    stack.append(w)
    around = {v: sorted(s, key=lambda w: math.atan2(
        pts[w][1] - pts[v][1], pts[w][0] - pts[v][0])) for v, s in adj.items()}
    seen, loops = set(), []
    for u in around:
        for v in around[u]:
            if (u, v) in seen:
                continue
            loop, a, b = [], u, v
            while (a, b) not in seen:
                seen.add((a, b))
                loop.append(pts[a])
                ring = around[b]
                k = ring.index(a)
                a, b = b, ring[k - 1]          # turn as far right as can
            if len(loop) < 3:
                continue
            area = sum(loop[k][0] * loop[k - 1][1] - loop[k - 1][0]
                       * loop[k][1] for k in range(len(loop)))
            if area < -1e-9:                  # counter-clockwise: a face
                loops.append(loop)
    return loops


# ------------------------------------------------- every sketch at once
def all_sketches(window):
    """Every sketch in the scope with regions to pick: the free ones and
    the extruded ones (2026-11-12, the user: Exercise 1 showed the regions
    of one plane only, "it should show all possible planes")."""
    scope = window._render_scope()[0]
    out = []
    for n in scope.walk():
        if _in_pattern(n):
            # a sketch pattern's copy holder ("Turn copy i") belongs to
            # the sketch round the pattern: taken as a sketch of its own,
            # a click there took the whole face and the cut landed in the
            # loop, three times over (the Round Spacer, 2026-12-12)
            continue
        try:
            from . import regions2d
            if regions2d._extrude_sketch(n):
                pass                         # an older extrude's shapes
            elif n.type == "regions":
                if n.params.get("sketch_of") or not used(n.parent or n):
                    continue
            elif used(n) or not shapes_of(n):
                continue
            if faces(shapes_of(n)):
                out.append(n)
                continue
            # lines that close areas only WITH the part's edges at their
            # plane (the user's trimmed rectangle ending on a boss's ring)
            from . import sketch_section
            shapes, ghost = sketch_section.with_section(
                window, n, shapes_of(n))
            if ghost is not None and faces(shapes):
                out.append(n)
        except Exception:
            continue
    return out


def _frame(window, container):
    from . import mesh
    scope = window._render_scope()[0]
    iso = scope if scope is not window.model.root else None
    with window._isolated_frame(iso):
        mat = mesh.ancestor_matrix(container, {}, stop=iso)
        return mesh.mat_mul(mat, mesh.node_matrix(container, {}))


def tie_rank(sketch, index=0):
    """Sort key for sketches whose regions may tie in depth (two sketches
    on one plane): the sketch being drawn first, then the NEWEST feature
    by History order (`feature_order`), then the later in the tree.
    The Cut bar listed them oldest first, so a click on the origin of a
    thimble's tube sketch took the plate's region under it (2026-12-11)."""
    order = -1
    n = sketch
    for _ in range(4):
        if n is None:
            break
        try:
            order = int(n.params.get("feature_order"))
            break
        except (TypeError, ValueError):
            n = n.parent
    return (not _is_free(sketch), -order, -index)


def _is_free(sketch):
    """A sketch no feature has used yet (not an older extrude's shapes)."""
    from . import regions2d
    return not (regions2d._extrude_sketch(sketch) or
                sketch.type == "regions")


def start_any(window, cut=False):
    """Show the regions of EVERY sketch, each on its own plane and
    numbered across them all; the first click chooses that sketch and
    the pick goes on there (`start_3d`, the clicked region already
    picked). False when fewer than two sketches have regions."""
    from . import region_show, sketch_section
    from .fillet_pick import _apply
    scope = window._render_scope()[0]
    if scope is window.model.root:
        # the Main assembly: every part's sketches at once is a jumble
        # (the user's screenshot) — only inside an Object
        return False
    try:
        tidy(window)
    except Exception:
        pass
    sketches = all_sketches(window)
    if len(sketches) < 2:
        return False
    groups, shown, lines = [], [], []
    number = 0
    for ci, cont in enumerate(sketches):
        try:
            shapes, _ghost = sketch_section.with_section(
                window, cont, shapes_of(cont))
            face_list = faces(shapes)
            mat = _frame(window, cont)
        except Exception:
            continue
        for k, (cs, loops, *_m) in enumerate(face_list):
            number += 1
            groups.append(((ci, k), _slab_tris(cs, mat)))
            world = [[_apply(mat, (x, y, 0.05)) for x, y in lp]
                     for lp in loops]
            lines += [w + w[:1] for w in world]
            at = seed(cs)
            if at:
                shown.append((world, _apply(mat, (at[0], at[1], 0.05)),
                              number))
    if not groups:
        return False
    # where two sketches' regions tie in depth (same plane, the part's own
    # section under both) the sketch being drawn wins over the extruded
    # ones, newest first — the first group in the list takes a tie
    groups.sort(key=lambda g: tie_rank(sketches[g[0][0]], g[0][0]))
    view = window.view3d
    region_show.start(window, shown)

    def on_pick(desc, key):
        region_show.stop(window)
        view.pick_lines = []
        if desc is None or key is None:
            return
        ci, k = key
        from PyQt5.QtCore import QTimer
        QTimer.singleShot(0, lambda: start_3d(
            window, sketches[ci], cut=cut, preselect=k))

    view.pick_lines = lines
    view.start_pick(on_pick, groups=groups, done=False,
                    banner="%s — every sketch's regions: click one to "
                           "start (its sketch is then used)"
                           % ("Extruded Cut" if cut else
                              "Extruded Boss/Base"),
                    labeler=lambda _d, key: "Sketch %d, region — click "
                    "to use this sketch" % (key[0] + 1))
    return True
