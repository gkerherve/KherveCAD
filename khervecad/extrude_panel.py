"""The Extrude window (2026-10-28, the user, from SolidCraft's: "very
easy, very descriptive"): whenever an extrude's arrow is up — a new
Extruded Boss / Cut, or an extrude selected — a `tool_panel.ToolPanel`
shows what it extrudes and every option the extrude really has:

- Profiles — what is extruded (the regions, the shapes);
- From — Sketch Plane, or Offset a distance along the extrude
  (extrude_from.py, SolidWorks' From: Offset);
- (no Sketch plane row: the plane was chosen before the window opened,
  2026-11-01, the user);
- Direction — One side (`height`), Two sides (`height2`), Symmetric
  (`center`);
- End condition — Blind, Through all (`extent`, extent.py);
- Distance / Distance 2;
- Twist (degrees over the height) and Scale (the top's size, a taper);
- Reverse direction (`drag_feature.set_direction`).

Every change is applied at once (one undo step each, the arrow follows);
dragging the arrow updates Distance. OK keeps it, Cancel takes it back
(a new extrude goes) — the drag tool's own ok / cancel.

Copyright (C) 2026 Gwilherm Kerherve

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.
"""

ONE, TWO, SYMMETRIC = "one", "two", "symmetric"
DIRECTIONS = [(ONE, "One side"), (TWO, "Two sides"),
              (SYMMETRIC, "Symmetric")]
def _extents():
    from . import extent
    return [(k, extent.LABELS[k]) for k in extent.EXTENTS]


EXTENTS = _extents()


def _set_offset(window, ext, value):
    """Offset From Surface's distance: the depth follows at once."""
    from . import extent, refgeom_ui
    ext.params["up_to_offset"] = float(value)
    try:
        h, c = extent.height_for(window.model, ext)
    except ValueError as exc:
        refgeom_ui._tell(window, str(exc))
        return
    window.model.set_param(ext, "center", c)
    ext.params["height"] = h
    window.model.node_changed.emit(ext)


def choose_extent(window, ext, kind, offset=None):
    """Set the end condition *kind*. Those that need something in the 3D
    view (a vertex, a surface, a body) ask for a click first — the rest
    apply at once. A failure is said in the status bar and the extrude
    stays as it was."""
    from . import extent, refgeom_ui
    model = window.model

    def apply(**kw):
        try:
            h = extent.set_extent(model, ext, kind, **kw)
        except ValueError as exc:
            refgeom_ui._tell(window, str(exc))
            refresh(window)
            return
        refgeom_ui._tell(window, "%s: %s mm." % (extent.LABELS[kind],
                                                  "%g" % h))
        refresh(window)

    if kind == "":
        ext.params.pop("up_to_offset", None)
        model.set_param(ext, "extent", "")
        refresh(window)
        return
    what = extent.PICKS.get(kind)
    if what is None:
        apply()
        return
    off = offset
    if off is None:
        off = float(ext.params.get("up_to_offset") or 0.0)
        if kind == "offset_face" and not off:
            off = 5.0

    def got(desc, node, _tris):
        if what == "vertex":
            p = desc["pos"]
            seg = desc.get("seg")
            if seg:                  # an edge: its nearer end, a corner
                import math
                p = min(seg, key=lambda e: math.dist(e, desc["pos"]))
            apply(point=list(p), offset=off if kind != "up_to" else 0.0)
        elif what == "face":
            apply(face=list(desc["pos"]) + list(desc["dir"]), offset=off)
        else:
            apply(up_to=_unique_name(model, node), side="contact")
    banner = {"vertex": "%s: click the vertex (a corner of an edge)",
              "face": "%s: click the surface",
              "body": "%s: click the body"}[what] % extent.LABELS[kind]
    refgeom_ui._pick(window, banner, got,
                     ("face",) if what == "face" else ("face", "edge"))


def _unique_name(model, node):
    """The picked body is found again by NAME: two parts called "Boss
    sketch" (each feature's group) would send the depth to the first, so
    the clicked one is renamed "Boss sketch 2"."""
    base = node.name or node.type
    names = {n.name for n in model.root.walk() if n is not node}
    if base in names:
        k = 2
        while "%s %d" % (base, k) in names:
            k += 1
        model.rename(node, "%s %d" % (base, k))
    return node.name


def _num(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def direction_of(ext):
    p = ext.params
    if p.get("center"):
        return SYMMETRIC
    if _num(p.get("height2")) > 0.02:      # (0.01: a cut's lead, re-imported)
        return TWO
    return ONE


def is_cut(ext):
    """An extrude cut: inside a difference, not its body."""
    probe, child = ext.parent, ext
    while probe is not None:
        if probe.type == "difference":
            return probe.children and probe.children[0] is not child
        child, probe = probe, probe.parent
    return False


def profiles_text(ext):
    from . import mesh
    kids = [c for c in ext.children]
    regions = [c for c in kids if c.type == "regions"]
    if regions:
        try:
            loops = mesh.collect_outlines(regions[0])
        except Exception:
            loops = []
        picks = len(regions[0].params.get("seeds") or [])
        holes = max(0, len(loops) - 1)
        text = "%d region(s) of the sketch" % max(picks, 1)
        if holes:
            text += " — %d hole(s)" % holes
        return text
    names = [c.name for c in kids]
    return ", ".join(names) if names else "Nothing — draw a 2D shape."


def _match_extent(model, ext, which):
    """The end condition agreeing with the direction (2026-10-31, the
    user: Direction kept jumping back to Symmetric — Through All - Both
    centres the extrude itself, and each refresh put it back). One side
    or Two sides from Through All - Both is Through All (one way) from
    the face; Symmetric from a one-way condition is its two-way twin
    (Through All -> Through All - Both, the others -> Blind, centred)."""
    from . import extent
    p = ext.params
    kind = p.get("extent") or ""
    if which != SYMMETRIC:
        new = {"through_all": "through_all_one", "mid_plane": ""}.get(
            kind, kind)
    else:
        new = "through_all" if kind == "through_all_one" else (
            kind if kind in ("", "through_all", "mid_plane") else "")
    if new == kind:
        return
    if new:
        p["extent"] = new
    else:
        p.pop("extent", None)
    if new:
        try:
            p["height"], p["center"] = extent.height_for(model, ext)
        except ValueError:
            pass


def set_direction(model, ext, which):
    p = ext.params
    _match_extent(model, ext, which)
    if which == SYMMETRIC:
        model.set_param(ext, "height2", 0.0)
        model.set_param(ext, "center", True)
    elif which == TWO:
        model.set_param(ext, "center", False)
        if _num(p.get("height2")) <= 0:
            model.set_param(ext, "height2", max(_num(p.get("height"), 10),
                                                0.01))
    else:
        model.set_param(ext, "center", False)
        model.set_param(ext, "height2", 0.0)


def is_reversed(ext):
    """Going the other way: its own reverse param (a cut's) or the
    mirror the arrow wraps round it."""
    from . import drag_feature
    return bool(ext.params.get("reverse")) or \
        drag_feature.reversed_of(ext) is not None


def set_reversed(model, ext, on):
    from . import drag_feature, extrude_from
    if not on and ext.params.get("reverse"):
        model.set_param(ext, "reverse", False)
    drag_feature.set_direction(model, ext, bool(on))
    extrude_from.follow(model, ext)


def _regions_of(ext):
    return next((c for c in ext.children if c.type == "regions"), None)


def is_flipped(ext):
    reg = _regions_of(ext)
    return bool(reg is not None and reg.params.get("flip"))


def set_flip(model, ext, on):
    """SolidWorks' "Flip side to cut": the cut removes everything AROUND
    the picked regions (the part keeps their inside). False when the
    extrude has no picked regions (a plain shape sketch)."""
    reg = _regions_of(ext)
    if reg is None:
        return False
    if on:
        reg.params["flip"] = True
    else:
        reg.params.pop("flip", None)
    model.node_changed.emit(reg)
    return True


def set_from(model, ext, mode, distance=None):
    """From: "sketch" (the sketch plane) or "offset" (*distance* mm along
    the extrude, its last value or extrude_from.DEFAULT)."""
    from . import extrude_from
    if mode != "offset":
        extrude_from.set_offset(model, ext, None)
        return
    if distance is None:
        distance = extrude_from.offset_of(ext) or extrude_from.DEFAULT
    extrude_from.set_offset(model, ext, distance)


OPERATIONS = [("join", "Boss (add)"), ("cut", "Cut (remove)")]
#: the Difference an Operation ▸ Cut made, so Boss can undo it
CUT_KEY = "cut_operation"
#: what a cut made on its way (a Body union, a plane turn, a "Sketch
#: place"), so going back to a boss — Cancel — takes exactly that away
BODY_KEY = "cut_made_body"
MADE_KEY = "cut_made_group"


def operation_of(ext):
    return "cut" if is_cut(ext) else "join"


def _holder(ext):
    """The top of *ext*'s branch inside its part / scope (the sketch
    group holding it)."""
    from .view2d import _produces_3d
    probe = ext
    while probe.parent is not None and probe.parent.type not in (
            "component", "root") and \
            not probe.parent.params.get(CUT_KEY):
        sibs = probe.parent.children
        if any(n.visible and _produces_3d(n)
               for n in sibs[:sibs.index(probe)]):
            # the sketch shares its plane's group with what was built
            # before (every Front sketch is one rotate): cut that
            break
        probe = probe.parent
    return probe


def _bodies_for(holder):
    """What the cut removes from: EVERY sibling before the sketch that
    makes 3D geometry — the whole body, as SolidWorks cuts it (the
    nearest one alone left the clevis's lugs uncut when the ring was the
    feature just before the slot, 2026-10-29); else the first after it."""
    from .view2d import _produces_3d
    parent = holder.parent
    if parent is None:
        return []
    sibs = parent.children
    i = sibs.index(holder)
    before = [n for n in sibs[:i] if n.visible and _produces_3d(n)]
    if before:
        return before
    return [n for n in sibs[i + 1:]
            if n.visible and _produces_3d(n)][:1]


def _body_for(holder):
    """The first of `_bodies_for`, or None."""
    bodies = _bodies_for(holder)
    return bodies[0] if bodies else None


def _own_plane_group(model, ext, holder):
    """A cut's sketch sharing its plane's group with earlier features is
    moved into a group of its own (the same turn) at the end of the
    scope, so the cut takes EVERYTHING built before — the bracket's rib,
    made on the Side plane, stood inside a bore cut on the Front plane."""
    plane = _plane_holder(ext)
    if plane is None or holder is plane or plane.parent is None:
        return holder
    branch = holder
    while branch.parent is not None and branch.parent is not plane:
        branch = branch.parent
    if branch.parent is not plane:
        return holder
    scope = plane.parent
    twin = model.add_node("rotate", {k: plane.params.get(k)
                                     for k in ("x", "y", "z")},
                          parent=scope, name=plane.name)
    twin.params[MADE_KEY] = True
    model.move_node(branch, twin, 0)
    return _holder(ext)


def _lift_reused(model, ext):
    """A cut made from a sketch a BOSS already used (one sketch, several
    features) sits beside that boss inside the boss's sketch group, so
    it cut only that boss (2026-11-14, Exercise 52: the M8 hole of
    Sketch4 went through the Ø17 ring and stopped at the bearing).
    It goes to the end of the scope in its own place (a multmatrix of
    the sketch's frame), after everything built before it."""
    reg = next((c for c in ext.children if c.type == "regions"), None)
    if reg is None or not reg.params.get("sketch_of"):
        return
    top = ext
    while top.parent is not None and top.parent.type not in (
            "component", "root"):
        top = top.parent
    if top is ext or top.parent is None:
        return
    from . import mesh
    mat = mesh.ancestor_matrix(ext, {}, stop=top.parent)
    scope = top.parent
    holder = model.add_node("multmatrix", {"matrix": [
        [round(float(mat[r][c]), 9) for c in range(4)] for r in range(4)]},
        parent=scope, name="Sketch place (%s)" % reg.params["sketch_of"])
    holder.params[MADE_KEY] = True
    model.move_node(ext, holder, 0)


def set_operation(model, ext, op):
    """Boss: the extrude adds (as drawn). Cut: the part before it and
    the sketch's branch go into a Difference — the area is removed, Through
    all by default (the user: a line across the lever, the top cut)."""
    if op == operation_of(ext):
        return True
    if op == "cut":
        _lift_reused(model, ext)
    holder = _holder(ext)
    if op == "cut":
        holder = _own_plane_group(model, ext, holder)
        bodies = _bodies_for(holder)
        if not bodies:
            return False
        body = bodies[0]
        if len(bodies) > 1:
            # several features make the body: one group, cut as one
            body = model.wrap_nodes(bodies, "union")
            if body is None:
                return False
            model.rename(body, "Body")
            body.params[BODY_KEY] = True
        parent = body.parent
        if parent.children.index(body) > parent.children.index(holder):
            model.move_node(holder, parent, parent.children.index(body))
        diff = model.wrap_nodes([body, holder], "difference")
        if diff is None:
            return False
        diff.params[CUT_KEY] = True
        model.rename(diff, "Extruded Cut")
        if holder.params.get("ref_plane_sketch"):
            # a sketch on a reference plane through the part: SolidWorks'
            # Blind, one side — not through all both ways (2026-11-16)
            model.set_param(ext, "extent", "")
            set_direction(model, ext, ONE)
        else:
            model.set_param(ext, "extent", "through_all")
            # into the face, as the face Cut tool and MCP already make it:
            # chosen Blind later, the cut went OUT of the face and removed
            # nothing (2026-11-20, Exercise 009's counterbore)
            from . import face_sketch
            if holder.params.get(face_sketch.KEY) and \
                    not holder.params.get(face_sketch.ON_PLANE):
                model.set_param(ext, "reverse", True)
        return True
    # back to a boss: undo what the cut wrapped, wherever the sketch went
    # since (Cancel of a cut by mouse left the Difference with the post
    # inside it, cut away: the Light Mount, 2026-12-12)
    diff = ext.parent
    while diff is not None and not diff.params.get(CUT_KEY):
        diff = diff.parent
    if diff is None:
        return False
    model.set_param(ext, "extent", "")
    kids = list(diff.children)
    model.ungroup(diff)
    for kid in kids:
        if kid.params.get(BODY_KEY) and kid.parent is not None:
            model.ungroup(kid)
    drop_empty_made(model)
    return True


def drop_empty_made(model):
    """Remove the groups a cut made for its sketch (its own plane turn,
    a "Sketch place") once they hold nothing."""
    gone = [n for n in model.root.walk()
            if n.params.get(MADE_KEY)
            and not n.children and n.parent is not None]
    for n in gone:
        model.remove_node(n)
    return len(gone)


#: a main plane's sketch group turn (view2d.SketchScene.SKETCH_TURNS)
PLANE_TURNS = {"Top (XY)": (0.0, 0.0, 0.0), "Front (XZ)": (90.0, 0.0, 0.0),
               "Side (YZ)": (90.0, 0.0, 90.0)}


def _plane_holder(ext):
    """The rotate that puts *ext*'s sketch on its plane — by its TURN,
    not its name (an imported "Body-Rotate" read as Top) — or None."""
    probe = ext.parent
    while probe is not None and probe.type not in ("component", "root"):
        if probe.type == "rotate":
            return probe
        probe = probe.parent
    return None


def plane_of(ext):
    """Front (XZ) / Top (XY) / Side (YZ) the sketch lies in, or ''."""
    rot = _plane_holder(ext)
    if rot is None:
        return "Top (XY)"
    turn = tuple(round(_num(rot.params.get(k)), 3) for k in "xyz")
    for name, t in PLANE_TURNS.items():
        if turn == t:
            return name
    return ""


def plane_text(ext):
    from . import plane_pick
    name = plane_of(ext)
    return plane_pick.name_of(name) if name else "A face / plane of its own"


def set_plane(model, ext, plane):
    """Put the sketch (and so its extrude) on main *plane*."""
    turn = PLANE_TURNS.get(plane)
    if turn is None:
        return False
    rot = _plane_holder(ext)
    if rot is None:
        holder = _holder(ext)
        rot = model.wrap_nodes([holder], "rotate")
        if rot is None:
            return False
    for k, v in zip("xyz", turn):
        model.set_param(rot, k, v)
    model.rename(rot, plane.split()[0] + " sketch")
    return True


def _panel(window):
    return getattr(window, "_extrude_panel", None)


def show(window, tool):
    """The window for the drag tool *tool* (its extrude)."""
    from .tool_panel import ToolPanel
    from . import drag_feature
    ext = tool.target()
    if ext is None or ext.type != "linear_extrude":
        return None
    close(window)
    model = window.model
    view = window.view3d
    # OK / Cancel find the tool when pressed: holding the drag tool (its
    # buttons, its timer) past its window crashed PyQt's clean-up at exit
    import weakref
    ref = weakref.ref(tool)

    def press(name):
        t = ref()
        if t is not None:
            getattr(t, name)()
    panel = ToolPanel(view, "Extruded Cut" if is_cut(ext) else
                      "Extrude", on_ok=lambda: press("ok"),
                      on_cancel=lambda: press("cancel"))
    panel.tool, panel.ext = ref, ext
    panel.busy = False
    panel.hint("Drag the blue arrow in the 3D view, or set the options "
               "here; every change shows at once. OK keeps it.")
    from . import profile_pick

    def profiles(_key):
        # pick the extrude's regions again (Edit Feature), or stop
        if profile_pick.active(window):
            profile_pick.stop(window)
            return
        if panel.ext is None:
            return
        panel.set_active("profiles")
        profile_pick.start(window, panel.ext, on_change=lambda: (
            panel.boxes["profiles"].set_text(profiles_text(ext))
            if panel.ext is not None else None))
    panel.selection("profiles", "Profiles", profiles_text(ext),
                    on_activate=profiles)
    panel.set_active("profiles")
    from . import extrude_from

    def changed(fn):
        def run(value):
            # the panel's own edit (Reverse wraps the extrude in a mirror
            # and moves the selection): the arrow and this window stay
            panel.busy = True
            try:
                fn(value)
            finally:
                panel.busy = False
            tree = window.builder.active_tree()
            if ext.parent is not None and \
                    tree.selected_nodes() != [ext]:
                panel.busy = True
                try:
                    tree.select_nodes([ext])
                finally:
                    panel.busy = False
            refresh(window)
        return run
    panel.choice("operation", "Operation", OPERATIONS, operation_of(ext),
                 changed(lambda v: set_operation(model, ext, v)))
    panel.choice("from", "From", extrude_from.CHOICES,
                 extrude_from.mode_of(ext),
                 changed(lambda v: set_from(model, ext, v)))
    panel.number("from_offset", "Offset (start)",
                 extrude_from.offset_of(ext) or extrude_from.DEFAULT,
                 changed(lambda v: set_from(model, ext, "offset", v)),
                 minimum=-100000.0)
    panel.choice("direction", "Direction", DIRECTIONS, direction_of(ext),
                 changed(lambda v: set_direction(model, ext, v)))
    panel.choice("extent", "End condition", EXTENTS,
                 ext.params.get("extent") or "",
                 changed(lambda v: choose_extent(window, ext, v)))
    panel.number("offset", "Offset",
                 _num(ext.params.get("up_to_offset"), 0),
                 changed(lambda v: _set_offset(window, ext, v)),
                 minimum=-100000.0)
    panel.number("height", "Distance", _num(ext.params.get("height"), 10),
                 changed(lambda v: (model.set_param(ext, "height", v),
                                    follow_draft(model, ext))),
                 minimum=0.01)
    panel.number("height2", "Distance 2",
                 _num(ext.params.get("height2"), 0),
                 changed(lambda v: model.set_param(ext, "height2", v)),
                 minimum=0.0)
    # the extrude's own shaping (the user): a twist turns the profile
    # as it rises, a scale tapers it to the top
    panel.number("twist", "Twist", _num(ext.params.get("twist"), 0),
                 changed(lambda v: model.set_param(ext, "twist", v)),
                 suffix="°", minimum=-100000.0, maximum=100000.0,
                 step=15.0, decimals=1)
    # SolidWorks' Draft On/Off: the sides lean in (out for a negative
    # angle) by that angle — the top scaled to match (2026-12-11, the
    # snow globe's base: a 20 degree drafted block)
    panel.number("draft", "Draft", _num(ext.params.get("draft"), 0),
                 changed(lambda v: set_draft(model, ext, v)),
                 suffix="°", minimum=-60.0, maximum=60.0, step=1.0,
                 decimals=2)
    panel.number("scale", "Scale (top)", _num(ext.params.get("scale"), 1),
                 changed(lambda v: model.set_param(ext, "scale", v)),
                 suffix="", minimum=0.0, maximum=10000.0, step=0.1,
                 decimals=3)
    panel.section("Options")
    panel.check("flip", "Flip side to cut (keep the inside)",
                is_flipped(ext),
                changed(lambda v: set_flip(model, ext, bool(v))))
    panel.check("reverse", "Reverse direction", is_reversed(ext),
                changed(lambda v: set_reversed(model, ext, bool(v))))
    panel.finish()

    def follow(node):
        if node is ext:
            refresh(window)
    model.node_changed.connect(follow)
    panel._follow = follow
    window._extrude_panel = panel

    refresh(window)
    panel.open()
    return panel


def refresh(window):
    """The fields show the extrude as it is now (the arrow dragged)."""
    from . import drag_feature
    panel = _panel(window)
    if panel is None:
        return
    ext = panel.ext
    if ext.parent is None:
        return
    d = direction_of(ext)
    panel.set_value("operation", operation_of(ext))
    if "plane" in panel.boxes:
        panel.boxes["plane"].set_text(
            plane_text(ext) + " — click to choose another")
    panel.title.setText("Extruded Cut" if is_cut(ext) else "Extrude")
    panel.set_value("direction", d)
    from . import extrude_from
    mode = extrude_from.mode_of(ext)
    panel.set_value("from", mode)
    if mode == "offset":
        panel.set_value("from_offset", extrude_from.offset_of(ext))
    panel.show_row("from_offset", mode == "offset")
    panel.set_value("extent", ext.params.get("extent") or "")
    panel.set_value("height", _num(ext.params.get("height"), 10))
    panel.set_value("height2", _num(ext.params.get("height2"), 0))
    panel.set_value("reverse", is_reversed(ext))
    panel.set_value("flip", is_flipped(ext))
    panel.show_row("flip", is_cut(ext) and _regions_of(ext) is not None)
    panel.set_value("twist", _num(ext.params.get("twist"), 0))
    panel.set_value("draft", _num(ext.params.get("draft"), 0))
    panel.set_value("scale", _num(ext.params.get("scale"), 1))
    kind = ext.params.get("extent") or ""
    panel.fields["height"].setEnabled(kind in ("", "mid_plane"))
    panel.set_value("offset", _num(ext.params.get("up_to_offset"), 0))
    panel.show_row("offset", kind == "offset_face")
    panel.show_row("height2", d == TWO)
    panel.adjustSize()
    if not panel._beside:
        panel.place()


def close(window, tool=None):
    panel = _panel(window)
    if panel is None or (tool is not None and panel.tool is not None
                         and panel.tool() is not tool):
        return
    window._extrude_panel = None
    try:
        from . import profile_pick
        profile_pick.stop(window)
    except Exception:                          # pragma: no cover
        pass
    try:
        window.model.node_changed.disconnect(panel._follow)
    except (TypeError, RuntimeError):
        pass
    panel.tool = panel.ext = None
    try:
        panel.hide()
        # deleted NOW, not later: a panel waiting for an event loop that
        # never came (a window closed at exit) crashed PyQt's clean-up
        from PyQt5 import sip
        if not sip.isdeleted(panel):
            panel.setParent(None)
            sip.delete(panel)
    except RuntimeError:                       # went with its window
        pass


def busy(window):
    """True while the window applies one of its own changes."""
    panel = _panel(window)
    return panel is not None and getattr(panel, "busy", False)


# ------------------------------------------------------------- draft
def draft_scale(ext, angle, height=None):
    """The top scale that leans the profile's sides in by *angle*
    degrees over the extrude's height: exact for a square or circle
    centred on the sketch's origin (the profile's narrower side else)."""
    import math
    from . import mesh
    loops = [o for o in mesh.collect_outlines(ext) if len(o) >= 3]
    if not loops:
        return None
    xs = [x for lp in loops for x, _ in lp]
    ys = [y for lp in loops for _, y in lp]
    width = min(max(xs) - min(xs), max(ys) - min(ys))
    h = _num(ext.params.get("height") if height is None else height, 0)
    if width <= 0 or h <= 0:
        return None
    return max((width - 2.0 * h * math.tan(math.radians(angle))) / width,
               0.0)


def set_draft(model, ext, angle):
    """Draft *angle* on the extrude: kept as params["draft"] (so a new
    height keeps the angle, `follow_draft`) and written as its scale."""
    angle = float(angle or 0.0)
    if not angle:
        ext.params.pop("draft", None)
        model.set_param(ext, "scale", 1.0)
        return
    ext.params["draft"] = angle
    from . import extrude_draft
    if extrude_draft.exact(ext):
        # every side leans by the angle itself (extrude_draft): no scale
        model.set_param(ext, "scale", 1.0)
        return
    s = draft_scale(ext, angle)
    if s is not None:
        model.set_param(ext, "scale", round(s, 9))


def follow_draft(model, ext):
    """The height changed: the drafted top follows it."""
    angle = _num(ext.params.get("draft"), 0)
    from . import extrude_draft
    if angle and extrude_draft.exact(ext):
        return
    if angle:
        s = draft_scale(ext, angle)
        if s is not None and abs(_num(ext.params.get("scale"), 1) - s) > 1e-9:
            model.set_param(ext, "scale", round(s, 9))
