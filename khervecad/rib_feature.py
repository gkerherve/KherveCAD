"""SolidWorks' **Rib** (2026-11-14, the user's Exercise 6 video, "Rib
Tool": a cradle and a pillow block, each braced by one).

A rib is ONE open sketch line (or a few) on a plane through the part:
the area it closes with the part's outline on that plane is filled and
given a thickness about the plane — SolidWorks' Rib with "both sides"
and the extrusion parallel to the sketch. It is built from what Extruded
Boss already uses: the part's section on the sketch plane
(`sketch_section.with_section`) splits the plane into areas with the
line (`sketch_regions.faces`); the areas the line borders that lie
OUTSIDE the part are the rib. They become a Regions node (seeds, so a
moved line or a resized part re-finds the area) under a Linear extrude,
centred, `height` = thickness, named "Rib n", `params["rib"]` marking
it. Plain OpenSCAD: a centred linear_extrude of the area.

Copyright (C) 2026 Gwilherm Kerherve

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.
"""

import math

KEY = "rib"
THICKNESS = 10.0
#: how far beside a line its two sides are probed (mm): beyond the
#: line's own drawn width, well inside any real area
PROBE = 0.25


def is_rib(node):
    return node is not None and node.type == "linear_extrude" and \
        isinstance(node.params.get(KEY), dict)


def _lines(group):
    from . import sketch_regions
    return [s for s in sketch_regions.shapes_of(group)
            if s.type == "line" and s.params.get("modifier") != "%"]


def _probes(line):
    """Points just either side of *line*, along its length."""
    p = line.params
    try:
        x1, y1, x2, y2 = (float(p[k]) for k in ("x1", "y1", "x2", "y2"))
    except (KeyError, TypeError, ValueError):
        return []
    off = PROBE + float(p.get("width", 0) or 0) / 2
    from . import sketch_arc
    bulge = sketch_arc.bulge_of(p)
    if bulge:
        # an arc: probe either side OF THE ARC — the chord's probes both
        # landed in the open (2026-11-20, Exercise 009's R55 web)
        pts = sketch_arc.points(x1, y1, x2, y2, bulge, steps=4)
        out = []
        for i in (1, 2, 3):
            (ax, ay), (bx, by) = pts[i - 1], pts[i + 1]
            n = math.hypot(bx - ax, by - ay)
            if n < 1e-9:
                continue
            nx, ny = -(by - ay) / n, (bx - ax) / n
            mx, my = pts[i]
            out.append((mx + nx * off, my + ny * off))
            out.append((mx - nx * off, my - ny * off))
        return out
    dx, dy = x2 - x1, y2 - y1
    n = math.hypot(dx, dy)
    if n < 1e-9:
        return []
    nx, ny = -dy / n, dx / n
    out = []
    for t in (0.25, 0.5, 0.75):
        mx, my = x1 + dx * t, y1 + dy * t
        out.append((mx + nx * off, my + ny * off))
        out.append((mx - nx * off, my - ny * off))
    return out


def rib_faces(face_list, lines, ghost):
    """Indices of the areas *lines* border that lie outside the part
    (not inside the section polygon *ghost*)."""
    from . import sketch_regions
    picked = set()
    for line in lines:
        for pt in _probes(line):
            i = sketch_regions.face_at(face_list, pt)
            if i is None:
                continue
            inside = face_list[i][2] if len(face_list[i]) > 2 else []
            if ghost is not None and any(s is ghost for s in inside):
                continue
            picked.add(i)
    return sorted(picked)


def _next_name(model):
    used = {n.name for n in model.root.walk()}
    k = 1
    while "Rib%d" % k in used:
        k += 1
    return "Rib%d" % k


#: an end this near the part's outline is ON it (mm)
ON_EDGE = 0.05


def _outline_segments(ghost):
    """The section polygon's edges [(a, b)] in the sketch's x, y."""
    pts = [tuple(float(v) for v in p[:2])
           for p in ghost.params.get("points") or []]
    paths = ghost.params.get("paths") or [list(range(len(pts)))]
    segs = []
    for path in paths:
        loop = [pts[i] for i in path if 0 <= i < len(pts)]
        segs += [(loop[i - 1], loop[i]) for i in range(len(loop))]
    return segs


def _ray_hit(p, d, segs):
    """Distance along the unit ray p + t d to the nearest segment, or
    None."""
    best = None
    for (ax, ay), (bx, by) in segs:
        ex, ey = bx - ax, by - ay
        den = d[0] * ey - d[1] * ex
        if abs(den) < 1e-12:
            continue
        wx, wy = ax - p[0], ay - p[1]
        t = (wx * ey - wy * ex) / den
        u = (wx * d[1] - wy * d[0]) / den
        if t > ON_EDGE and -1e-9 <= u <= 1 + 1e-9 and \
                (best is None or t < best):
            best = t
    return best


def _on(p, segs, tol=ON_EDGE):
    for (ax, ay), (bx, by) in segs:
        ex, ey = bx - ax, by - ay
        n2 = ex * ex + ey * ey
        t = 0.0 if n2 < 1e-18 else max(0.0, min(1.0, (
            (p[0] - ax) * ex + (p[1] - ay) * ey) / n2))
        if math.hypot(ax + ex * t - p[0], ay + ey * t - p[1]) <= tol:
            return True
    return False


def extend_to_part(model, lines, ghost):
    """SolidWorks' Rib runs an open line on to the part: an end that is
    not on the part's outline is moved along the line to the outline it
    first meets (2026-11-14, Exercise 52: the bracket's rib line stops
    2 mm under the bearing). The lines moved."""
    segs = _outline_segments(ghost)
    # the outline is the section GROWN by section_grow: a true corner of
    # the part lies grow * sqrt 2 from it, and is on the part (2026-11-14,
    # Exercise 57: corner-to-corner lines were run on through the part)
    try:
        grow = abs(float(ghost.params.get("section_grow") or 0))
    except (TypeError, ValueError):
        grow = 0.0
    tol = ON_EDGE + grow * 1.5
    moved = []
    for line in lines:
        p = line.params
        try:
            a = (float(p["x1"]), float(p["y1"]))
            b = (float(p["x2"]), float(p["y2"]))
        except (KeyError, TypeError, ValueError):
            continue                     # an expression: left as drawn
        n = math.hypot(b[0] - a[0], b[1] - a[1])
        if n < 1e-9 or p.get("bulge"):
            continue
        d = ((b[0] - a[0]) / n, (b[1] - a[1]) / n)
        ends = {}
        for key, q, sign in (("1", a, -1), ("2", b, 1)):
            if _on(q, segs, tol):
                continue
            ray = (d[0] * sign, d[1] * sign)
            t = _ray_hit(q, ray, segs)
            if t is not None and t < 10 * n:
                ends[key] = (q[0] + ray[0] * t, q[1] + ray[1] * t)
        for key, (x, y) in ends.items():
            model.set_param(line, "x" + key, round(x, 6))
            model.set_param(line, "y" + key, round(y, 6))
        if ends:
            moved.append(line)
    return moved


def make(window, group, thickness=THICKNESS):
    """The rib the open lines of the sketch *group* make with the part:
    a centred Linear extrude of a Regions, or None when the lines close
    no area against the part."""
    from . import sketch_regions, sketch_section
    lines = _lines(group)
    if not lines:
        return None
    try:
        shapes, ghost = sketch_section.with_section(
            window, group, sketch_regions.shapes_of(group))
        if ghost is not None and extend_to_part(window.model, lines,
                                                ghost):
            shapes, ghost = sketch_section.with_section(
                window, group, sketch_regions.shapes_of(group))
        face_list = sketch_regions.faces(shapes)
    except Exception:                         # no Manifold, odd shapes
        return None
    if ghost is None:
        return None                           # the plane misses the part
    picked = rib_faces(face_list, lines, ghost)
    if not picked:
        return None
    model = window.model
    real = sketch_section.keep(model, group, ghost)
    hide = [real if s is ghost else s for s in shapes]
    reg = sketch_regions.make(model, group, face_list, picked, hide=hide)
    if reg is None:
        return None
    reg.params["fuse"] = True        # pushed into the part, as a boss's
    ext = model.wrap_nodes([reg], "linear_extrude")
    if ext is None:
        return None
    ext.params.update(height=float(thickness), center=True)
    ext.params[KEY] = {"thickness": float(thickness)}
    ext.name = _next_name(model)
    model.node_changed.emit(reg)
    model.node_changed.emit(ext)
    model.structure_changed.emit()    # History: "Rib 1", not a boss
    return ext


SIDES = (("both", "Both sides"), ("first", "First side"),
         ("second", "Second side"))


def side_of(rib):
    from . import extrude_panel
    if rib.params.get("center", True):
        return "both"
    return "second" if extrude_panel.is_reversed(rib) else "first"


def set_side(model, rib, side):
    """Both sides = centred on the sketch plane; First / Second = all of
    the thickness on one side (SolidWorks' Rib "Thickness" buttons)."""
    from . import extrude_panel
    model.set_param(rib, "center", side == "both")
    extrude_panel.set_reversed(model, rib, side == "second")


def set_thickness(model, rib, value):
    value = max(float(value), 0.01)
    model.set_param(rib, "height", value)
    rib.params[KEY]["thickness"] = value


def open_panel(window, rib, group=None, had=None):
    """SolidWorks' Rib window: Thickness and Side, applied live; OK
    keeps the rib, Cancel puts the line back in its sketch (2026-12-12,
    the user's bracket video: a 12 mm rib on the second side)."""
    from . import language, sketch_regions
    from .tool_panel import ToolPanel
    old = getattr(window, "_rib_panel", None)
    if old is not None:
        try:
            old.hide()
            old.deleteLater()
        except RuntimeError:
            pass
    model = window.model
    # editing a rib already made: Cancel puts these back
    was = (float(rib.params.get("height", THICKNESS)), side_of(rib)) \
        if had is None and group is None else None

    def ok():
        panel.hide()
        window._rib_panel = None

    def cancel():
        panel.hide()
        window._rib_panel = None
        if was is not None:
            set_thickness(model, rib, was[0])
            set_side(model, rib, was[1])
            return
        if rib.parent is not None:
            set_side(model, rib, "both")
            if not sketch_regions.take_back(model, rib):
                model.remove_node(rib)
            # what the rib added to its sketch (the kept part outline)
            if group is not None and had is not None:
                for n in list(group.children):
                    if n.id not in had:
                        if n.type != "line":
                            model.remove_node(n)
                        continue
                    for k in ("x1", "y1", "x2", "y2"):   # run on: undone
                        if k in had[n.id] and n.params.get(k) != had[n.id][k]:
                            model.set_param(n, k, had[n.id][k])
        window.statusBar().showMessage(language.tr("Rib cancelled."), 4000)

    panel = ToolPanel(window.view3d, language.tr("Rib"), on_ok=ok,
                      on_cancel=cancel)
    panel.hint(language.tr(
        "The rib fills the area the line closes with the part. Thickness "
        "on both sides of the sketch plane, or all on one side."))
    panel.number("thickness", language.tr("Thickness"),
                 float(rib.params.get("height", THICKNESS)),
                 lambda v: set_thickness(model, rib, v), minimum=0.01)
    panel.choice("side", language.tr("Thickness side"),
                 [(k, language.tr(t)) for k, t in SIDES], side_of(rib),
                 lambda v: set_side(model, rib, v))
    panel.finish()
    window._rib_panel = panel
    panel.open()
    return panel


def run_mcp(window, args):
    """MCP `rib`: node_id = the sketch (a plane / face sketch Group, or
    any container) holding the line(s); thickness (default 10)."""
    node = window.model.find(int(args.get("node_id", -1))) \
        if hasattr(window.model, "find") else None
    if node is None:
        node = next((n for n in window.model.root.walk()
                     if n.id == args.get("node_id")), None)
    if node is None:
        return {"error": "no node with id %r" % args.get("node_id")}
    if not _lines(node):
        return {"error": "the sketch holds no line: draw the rib's line "
                         "(open, from the part to the part) first"}
    rib = make(window, node, float(args.get("thickness", THICKNESS)))
    if rib is None:
        return {"error": "the line closes no area against the part on "
                         "this plane — make it start and end on the "
                         "part's edges"}
    return {"rib_id": rib.id, "name": rib.name,
            "thickness": rib.params["height"]}


TIP = ("Rib",
       "A thin brace between a wall and a base, from ONE open line: the "
       "area the line closes with the part on its plane, given a "
       "thickness about that plane (SolidWorks' Rib).",
       ["Click Rib (or select a sketch holding the line, then Rib).",
        "Click a plane through the part — Front, Top or Right in 3D — or "
        "a face.",
        "Draw one Line from a point on the part's edge to another (e.g. "
        "from the top of a wall down to the far edge of the base); "
        "dimension it if you like (an end short of the part is run on "
        "to it, as SolidWorks does).",
        "Leave the sketch: the rib fills the triangle the line closes and "
        "the Rib window opens.",
        "Rib window: Thickness, and Thickness side — Both sides (centred "
        "on the plane), First side or Second side (all on one side, "
        "flush with a face). OK keeps it, Cancel takes it back."],
       "The line must START and END on the part: it closes the area with "
       "the part's edges on that plane.")


def start(window):
    """The Rib button: a selected sketch with a line makes the rib at
    once; else the Boss / Cut toggles, with the planes on, and one click
    on a plane or face opens the rib's sketch."""
    try:
        nodes = window.builder.active_tree().selected_nodes()
    except Exception:
        nodes = []
    from . import face_sketch
    for n in nodes:
        if is_rib(n):                      # SolidWorks' Edit Feature
            return open_panel(window, n) and n
        group = face_sketch.group_of(n) or (n if n.children else None)
        if group is None and n.type == "line" and n.parent is not None \
                and n.parent is not window.model.root:
            group = n.parent        # History lists a one-line sketch as it
        if group is not None and _lines(group):
            had = {n.id: dict(n.params) for n in group.children}
            rib = make(window, group)
            if rib is not None:
                window.builder.active_tree().select_nodes([rib])
                open_panel(window, rib, group, had)
                window.statusBar().showMessage(
                    "%s made from %s." % (rib.name, group.name), 6000)
                return rib
            msg = ("%s: its line closes no area against the part — make "
                   "it start and end on the part's edges." % group.name)
            window.statusBar().showMessage(msg, 8000)
            try:
                window.view3d.flash(msg, 5000)
            except Exception:
                pass
            return None
    from . import feature_pick
    feature_pick.start(window, "rib")
    return None


def action(window):
    act = getattr(window, "_rib_act", None)
    if act is not None:
        return act
    from PyQt5.QtWidgets import QAction
    from . import icons, language, toolbars, tooltips
    tooltips.TIPS.setdefault("rib", TIP)
    glyph = "mdi.triangle-outline"
    act = QAction(icons.icon(glyph), language.tr("Rib"), window)
    act.setData("rib")
    toolbars.remember_glyph(act, glyph, "finish")
    tooltips.apply(act, "rib")
    act.triggered.connect(lambda _=False: start(window))
    window._rib_act = act
    return act
