# KherveCAD - parametric CAD GUI on the OpenSCAD engine.
# Copyright (C) 2026  KherveTools.  GPL-3.0-or-later; see LICENSE.
"""SolidWorks' Swept Boss/Base window: a PROFILE sketch driven along a
PATH sketch (2026-12-12, the user's spiral candlestick: three 5 x 5 bars
with R1 edges bent through R44 / R33 / R22 / R7 arcs, by mouse).

Before, the Swept Boss button wrapped the selection in a sweep whose path
was typed into Properties — no way to use a sketch drawn with lines and
tangent arcs. Now:

- box 1 Profile: a sketch (its closed shapes), clicked in the tree;
- box 2 Path: a sketch of lines / arcs joined end to end, clicked in the
  tree. Centerlines and construction lines are left out.

OK makes a `sweep` node at the scope's end: the path is the sketch's chain
in the scope's frame (arcs sampled every `ARC_STEP_DEG`), starting at the
end nearest the profile; the profile is the profile sketch's outline seen
in the sweep's start frame (`sweep.frames`), so it rides the path where it
was drawn — square to the path's end, as SolidWorks wants. Both sketches
are hidden, as SolidWorks absorbs them; `params["sweep_of"]` names them."""

import math

#: an arc of the path is a polyline with a point every this many degrees
ARC_STEP_DEG = 1.0
#: two ends closer than this (mm) join (a solved sketch leaves joints
#: ~1e-4 open; matched by distance, never by rounding to a grid, which
#: splits two ends lying either side of a grid line)
JOIN = 1e-2
KEY = "sweep_of"


# ------------------------------------------------------------ geometry
def _shapes(container):
    """The container's own 2D shapes (not construction)."""
    return [c for c in container.children
            if c.visible and c.params.get("modifier") != "%"]


def _apply(m, x, y, z=0.0):
    return tuple(m[i][0] * x + m[i][1] * y + m[i][2] * z + m[i][3]
                 for i in range(3))


def path_chain(container, scope=None):
    """The path sketch's lines and arcs as ONE polyline in *scope*'s
    frame ([(x, y, z), ...]) and whether it closes; None when the pieces
    do not join into one chain."""
    from . import mesh, sketch_arc
    segs = []
    for n in _shapes(container):
        if n.type != "line":
            continue
        p = n.params
        x1, y1, x2, y2 = (float(mesh.rv(p[k], {}, 0.0))
                          for k in ("x1", "y1", "x2", "y2"))
        b = sketch_arc.bulge_of(p)
        g = sketch_arc.geometry(x1, y1, x2, y2, b)
        steps = None
        if g is not None:
            steps = max(2, int(math.ceil(abs(math.degrees(g[4]))
                                         / ARC_STEP_DEG)))
        pts2 = sketch_arc.points(x1, y1, x2, y2, b, steps)
        m = mesh.ancestor_matrix(n, {}, stop=scope)
        segs.append([_apply(m, x, y) for x, y in pts2])
    if not segs:
        return None
    ends = [(i, end) for i in range(len(segs)) for end in (0, -1)]

    def touching(q, skip=None):
        return [(i, end) for i, end in ends if i != skip and
                math.dist(segs[i][end], q) <= JOIN]
    # start at an end no other piece touches (an open path)
    start = None
    for i, end in ends:
        if not touching(segs[i][end], skip=i):
            start = (i, end)
            break
    closed = start is None
    if closed:
        start = (0, 0)
    used = {start[0]}
    first = segs[start[0]] if start[1] == 0 else segs[start[0]][::-1]
    chain = list(first)
    while True:
        users = [u for u in touching(chain[-1]) if u[0] not in used]
        if not users:
            break
        i, end = users[0]
        used.add(i)
        piece = segs[i] if end == 0 else segs[i][::-1]
        chain.extend(piece[1:])
    if len(used) != len(segs):
        return None
    return chain, closed


def profile_loops(container, scope=None):
    """The profile sketch's outlines in *scope*'s frame (3D loops)."""
    from . import mesh
    shapes = _shapes(container)
    if not shapes:
        return []
    m = mesh.ancestor_matrix(shapes[0], {}, stop=scope)
    loops = mesh._children_outlines(container, {})
    return [[_apply(m, x, y) for x, y in o] for o in loops if len(o) >= 3]


def build(model, profile, path, scope=None):
    """The sweep node (not yet in the tree) or (None, why)."""
    from . import sweep as sw
    from .model import CadNode
    got = path_chain(path, scope)
    if got is None:
        return None, "the path's lines and arcs do not join end to end"
    chain, closed = got
    loops = profile_loops(profile, scope)
    if not loops:
        return None, "the profile sketch has no closed shape"
    pts = [q for o in loops for q in o]
    centre = tuple(sum(q[i] for q in pts) / len(pts) for i in range(3))
    if not closed and math.dist(centre, chain[-1]) < \
            math.dist(centre, chain[0]):
        chain = chain[::-1]                 # start where the profile is
    dense = sw.densify(chain, 0, closed)
    tangents, us, vs = sw.frames(dense, closed)
    c0, u0, v0, t0 = dense[0], us[0], vs[0], tangents[0]
    flat = []
    for o in loops:
        flat.append([(round(sum((q[i] - c0[i]) * u0[i] for i in range(3)), 6),
                      round(sum((q[i] - c0[i]) * v0[i] for i in range(3)), 6))
                     for q in o])
    node = CadNode("sweep", "Sweep", dict(
        path=[[round(c, 6) for c in q] for q in chain], smooth=0,
        twist=0.0, scale=1.0, wall=0.0, closed=closed))
    if len(flat) == 1:
        prof = CadNode("polygon", "Profile", dict(points=[list(p) for p
                                                          in flat[0]]))
    else:
        allp, paths = [], []
        for o in flat:
            paths.append(list(range(len(allp), len(allp) + len(o))))
            allp.extend(o)
        prof = CadNode("polygon", "Profile", dict(
            points=[list(p) for p in allp], paths=paths))
    node.add(prof)
    node.params[KEY] = {"profile": profile.name, "path": path.name}
    off = abs(sum((pts[0][i] - c0[i]) * t0[i] for i in range(3)))
    return node, ("" if off < 0.05 else
                  "the profile is %.2f mm off the path's end plane — "
                  "it is swept as seen from the path" % off)


def make(window, profile, path):
    """Add the sweep to the scope the user works in; hide both sketches.
    The new node, or None (said in the status bar)."""
    from . import language
    scope = window.builder.isolated_component() \
        if hasattr(window.builder, "isolated_component") else None
    node, note = build(window.model, profile, path, scope)
    if node is None:
        window.statusBar().showMessage(
            language.tr("Swept Boss: ") + note, 8000)
        window.view3d.flash(language.tr("Swept Boss: ") + note, 6000)
        return None
    parent = scope if scope is not None else window.model.root
    made = window.model.add_node("sweep", dict(node.params), parent,
                                 name="Swept Boss")
    for child in list(node.children):
        node.children.remove(child)
        made.add(child)
    for sk in (profile, path):
        window.model.set_visible(sk, False)
    window.model.structure_changed.emit()
    node = made
    window.statusBar().showMessage(
        "Swept Boss made along %s%s." % (path.name,
                                         (" — " + note) if note else ""),
        8000)
    return node


# =================================================================== Qt
def _panel(window):
    return getattr(window, "_sweep_panel", None)


def sketch_of(node):
    """The sketch a clicked tree row belongs to (a shape -> its sketch)."""
    from .model import SHAPE_2D
    n = node
    while n is not None and n.category == SHAPE_2D:
        n = n.parent
    return n


def start(window):
    from . import language
    from .tool_panel import ToolPanel
    close(window)
    st = window._sweep_state = dict(profile=None, path=None,
                                    active="profile", quiet=False)
    sel = [sketch_of(n) for n in window.builder.active_tree().selected_nodes()]
    sel = [n for n in sel if n is not None and n is not window.model.root]
    if sel:
        st["profile"] = sel[0]
    if len(sel) > 1:
        st["path"] = sel[1]
    panel = ToolPanel(window.view3d, language.tr("Swept Boss/Base"),
                      on_ok=lambda: ok(window),
                      on_cancel=lambda: close(window))
    panel.hint(language.tr(
        "1. Profile: click the profile's sketch in the tree.\n"
        "2. Path: click the path's sketch (lines and arcs end to end).\n"
        "The profile is swept from the path's end nearest to it."))
    panel.selection("profile", language.tr("Profile (sketch)"),
                    on_activate=lambda k: _activate(window, k))
    panel.selection("path", language.tr("Path (sketch)"),
                    on_activate=lambda k: _activate(window, k))
    panel.finish()
    window._sweep_panel = panel
    _hook(window, True)
    _activate(window, "path" if st["profile"] is not None and
              st["path"] is None else "profile")
    panel.open()
    return panel


def _activate(window, key):
    st = getattr(window, "_sweep_state", None)
    if st is None:
        return
    st["active"] = key
    _panel(window).set_active(key)
    _refresh(window)


def _refresh(window):
    from . import language
    st = window._sweep_state
    panel = _panel(window)
    for key in ("profile", "path"):
        n = st[key]
        panel.boxes[key].set_text(n.name if n is not None else
                                  language.tr("Click a sketch in the tree"))
    panel.set_ok_enabled(st["profile"] is not None and
                         st["path"] is not None)


def tree_selected(window, nodes):
    st = getattr(window, "_sweep_state", None)
    if not st or st["quiet"] or not nodes:
        return
    sk = sketch_of(nodes[-1])
    if sk is None or sk is window.model.root:
        return
    key = st["active"]
    st[key] = sk
    other = "path" if key == "profile" else "profile"
    if st[other] is sk:
        st[other] = None
    if st[other] is None:
        _activate(window, other)
    else:
        _refresh(window)


def _trees(window):
    out = [getattr(window.builder, "tree", None)]
    tab = getattr(window.builder, "object_tab", None)
    out.append(getattr(tab, "tree", None))
    return [t for t in out if t is not None]


def _hook(window, on):
    if not hasattr(window, "_sweep_tree_slot"):
        window._sweep_tree_slot = lambda nodes: tree_selected(window, nodes)
    for tree in _trees(window):
        try:
            if on:
                tree.selection_changed.connect(window._sweep_tree_slot)
            else:
                tree.selection_changed.disconnect(window._sweep_tree_slot)
        except (TypeError, RuntimeError, AttributeError):
            pass


def ok(window):
    st = getattr(window, "_sweep_state", None)
    if not st or st["profile"] is None or st["path"] is None:
        return None
    profile, path = st["profile"], st["path"]
    close(window)
    node = make(window, profile, path)
    if node is not None:
        try:
            window.builder.active_tree().select_nodes([node])
        except Exception:                      # pragma: no cover
            pass
    return node


def close(window):
    panel = _panel(window)
    if getattr(window, "_sweep_state", None) is None and panel is None:
        return
    window._sweep_state = None
    window._sweep_panel = None
    _hook(window, False)
    if panel is not None:
        panel.hide()
        panel.deleteLater()
    window.view3d.update()
