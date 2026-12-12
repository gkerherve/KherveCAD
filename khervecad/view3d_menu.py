"""The 3D view's right-click menu (2026-11-01, the user: "the middle
button is for dragging the model around ... the right click will be
some of the properties, like deleting the smart dimension").

SolidWorks' context menu, as far as KherveCAD has the commands: what is
under the cursor comes first — a Smart Dimension (Edit value, Delete) or
the part (it is selected, as SolidWorks selects what you right-click:
Edit Sketch, Sketch on a face, fillet / chamfer / push-pull, Edit
vertices, Measure, Hide, Delete) — then the view (Zoom to Fit, Zoom to
Selection, the standard orientations). A right DRAG still pans; the
middle drag pans too.

Copyright (C) 2026 Gwilherm Kerherve

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.
"""

from . import language

#: the standard orientations offered, in SolidWorks' order
ORIENTATIONS = ["Front", "Back", "Left", "Right", "Top", "Bottom",
                "Isometric"]


def dimension_at(window, pos):
    """``(chip rect, sketch, row index)`` of the Smart Dimension value
    under *pos*, else None."""
    for hit in getattr(window, "_dims3d_hits", []):
        rect = hit[0]
        if rect.adjusted(-3, -3, 3, 3).contains(pos.x(), pos.y()):
            return hit[:3]
    return None


def relation_at(window, pos):
    """``(mark rect, sketch, row index)`` of the relation mark under
    *pos*, else None."""
    for hit in getattr(window, "_relation_hits", []):
        if hit[0].adjusted(-2, -2, 2, 2).contains(pos.x(), pos.y()):
            return hit
    return None


def part_at(window, pos):
    """The part (a child of the scope) drawn under *pos*, else None."""
    from . import anchors, meshedit_ui
    view = window.view3d
    eye, right, up, forward = view._camera()

    def projector(v):
        return view._project(eye, right, up, forward, v)
    best, best_depth = None, None
    try:
        parts = meshedit_ui._parts(window)
    except Exception:                    # never break the menu
        return None
    for node, tris in parts:
        index, point = anchors.pick(tris, projector, pos.x(), pos.y())
        if index is None:
            continue
        depth = projector(point)[2]
        if best_depth is None or depth < best_depth:
            best, best_depth = node, depth
    return best


def set_driven(window, cont, index, on):
    """The dimension's Driven tick: it only measures, or drives again."""
    from . import sketch_constraints as sc
    try:
        sc.set_driven(window.model, cont, index, on)
    except ValueError as exc:
        window.view3d.flash(str(exc))
    window.view3d.update()


def delete_dimension(window, cont, index):
    from . import sketch_constraints as sc
    sc.remove(window.model, cont, index)
    window.view3d.update()


def feature_label_at(window, pos):
    """(fillet node, "edges" / "faces", row index) of the R / C label
    under *pos*, or None."""
    from PyQt5.QtCore import QPointF
    for rect, ref in getattr(window.view3d, "label_hits", None) or []:
        if rect.adjusted(-3, -3, 3, 3).contains(QPointF(pos)):
            node = window.model.find(ref[0])
            if node is not None:
                return node, ref[1], ref[2]
    return None


EDGE_PX = 14          # how near a right-click must be to a rounded edge


def fillet_edge_at(window, pos, part=None):
    """(fillet, "edges", row) of the rounded edge nearest *pos* on
    screen within EDGE_PX, else None — so a right-click ON the edge, not
    only on its small R10 tag, can take that one edge out (2026-12-12,
    the user: the part's Delete took every R10 away)."""
    from . import anchors, mesh
    view = window.view3d
    eye, right, up, forward = view._camera()
    env = anchors.doc_env(window.model)
    iso = window.builder.isolated_component() if hasattr(
        window.builder, "isolated_component") else None
    roots = [part] if part is not None else [window.model.root]
    seen, best, best_d = set(), None, EDGE_PX
    for root in roots:
        nodes = list(root.walk())
        n = root.parent
        while n is not None:              # a fillet wrapped round it
            nodes.append(n)
            n = n.parent
        for node in nodes:
            if node.type != "fillet" or node.id in seen:
                continue
            seen.add(node.id)
            try:
                m = mesh.ancestor_matrix(node, env, stop=iso)
            except Exception:
                continue

            def world(p):
                return tuple(m[i][0] * p[0] + m[i][1] * p[1] +
                             m[i][2] * p[2] + m[i][3] for i in range(3))
            for k, e in enumerate(node.params.get("edges") or []):
                if len(e) < 6:
                    continue
                a = view._project(eye, right, up, forward,
                                  world([float(v) for v in e[:3]]))
                b = view._project(eye, right, up, forward,
                                  world([float(v) for v in e[3:6]]))
                if a is None or b is None:
                    continue
                d = _segment_px(pos.x(), pos.y(), a, b)
                if d < best_d:
                    best, best_d = (node, "edges", k), d
    return best


def _segment_px(x, y, a, b):
    ax, ay, bx, by = a[0], a[1], b[0], b[1]
    dx, dy = bx - ax, by - ay
    t = 0.0 if dx == dy == 0 else max(0.0, min(1.0, (
        (x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)))
    return ((x - ax - t * dx) ** 2 + (y - ay - t * dy) ** 2) ** 0.5


def remove_fillet_row(window, node, key, index):
    """Take one edge / face out of a fillet; the last one gone, the
    fillet goes and the part is left unrounded."""
    rows = [list(r) for r in node.params.get(key) or []]
    if not 0 <= index < len(rows):
        return
    del rows[index]
    other = "faces" if key == "edges" else "edges"
    if not rows and not node.params.get(other):
        delete_fillet(window, node)
        return
    window.model.set_param(node, key, rows)


def delete_fillet(window, node):
    """The fillet removed, what it rounded kept as it was (one undo)."""
    if node.parent is not None:
        window.model.ungroup(node)
        window.statusBar().showMessage(
            language.tr("Fillet deleted — the edges are sharp again."),
            5000)


def fillet_menu(window, menu, node, key, index):
    """The right-click on a fillet's R10 / chamfer's C2 label (2026-12-12,
    the user: a Smart Dimension has Delete dimension, a fillet's label had
    nothing)."""
    from . import icons
    tr = language.tr
    chamfer = node.params.get("kind") == "chamfer"
    what = tr("Chamfer") if chamfer else tr("Fillet")

    def edit():
        from . import fillet_pick
        window.builder.active_tree().select_nodes([node])
        fillet_pick.start(window, node)
    size = ("C%g" if chamfer else "R%g") % float(
        node.params.get("radius", 0) or 0)
    count = len(node.params.get("edges") or []) + \
        len(node.params.get("faces") or [])
    menu.addSection(f"{node.name} — {size}")
    # "this one" first: the user read "Delete Fillet" as THIS fillet and
    # lost all six R10s of the feature (2026-12-12)
    menu.addAction(icons.icon("mdi.minus-circle-outline"),
                   tr("Remove this {size} only").format(size=size),
                   lambda: remove_fillet_row(window, node, key, index))
    menu.addAction(icons.icon("mdi.pencil"),
                   tr("Edit {what} (size, edges)…").format(what=what),
                   edit)
    menu.addAction(icons.icon("mdi.delete"),
                   tr("Delete all {n} {size} of “{name}”").format(
                       n=count, size=size, name=node.name)
                   if count > 1 else
                   tr("Delete {what} (keep the part)").format(what=what),
                   lambda: delete_fillet(window, node))


def context_menu(window, pos):
    """Right-click (a click, not a drag) in the 3D view."""
    from PyQt5.QtWidgets import QMenu
    from . import icons, round_ui, sketch_dims3d
    view = window.view3d
    tool = getattr(view, "edit_tool", None)
    if tool is not None and type(tool).__name__ == "DragFeature":
        # the extrude's arrow: SolidWorks' right-click OK / Cancel (a
        # right click did nothing, and the user did not know how to go on)
        menu = QMenu(view)
        menu.addAction(icons.icon("mdi.check"), language.tr("OK — keep it"),
                       tool.ok)
        menu.addAction(icons.icon("mdi.close"), language.tr("Cancel"),
                       tool.cancel)
        menu.exec_(view.mapToGlobal(pos))
        return menu
    if tool is not None:
        return None
    if getattr(view, "_pick_cb", None) is not None:
        view.cancel_pick()
    tr = language.tr
    menu = QMenu(view)
    # SolidWorks puts Select first: back to the plain pointer, leaving
    # any tool, pick or sketch command
    from . import stop_tool
    menu.addAction(icons.icon("mdi.cursor-default-outline"), tr("Select"),
                   lambda: stop_tool.stop(window))
    menu.addSeparator()
    dim = dimension_at(window, pos)
    feature = feature_label_at(window, pos)
    if feature is not None and dim is None:
        fillet_menu(window, menu, *feature)
    elif dim is not None:
        rect, cont, index = dim
        menu.addSection(tr("Smart Dimension"))
        menu.addAction(icons.icon("mdi.pencil"), tr("Edit value…"),
                       lambda: sketch_dims3d.edit(window, rect, cont, index))
        from . import sketch_constraints as sc
        try:
            row = sc.rows(cont)[index]
        except IndexError:
            row = {}
        if row.get("driven"):
            # a driven dimension (value in brackets) only measures; this
            # turns it back into one the sketch must obey
            menu.addAction(
                icons.icon("mdi.lock-outline"),
                tr("Make driving (the sketch follows this value)"),
                lambda: set_driven(window, cont, index, False))
        else:
            menu.addAction(
                icons.icon("mdi.ruler"),
                tr("Make driven (only measures)"),
                lambda: set_driven(window, cont, index, True))
        menu.addAction(icons.icon("mdi.delete"), tr("Delete dimension"),
                       lambda: delete_dimension(window, cont, index))
    elif relation_at(window, pos) is not None:
        _rect, cont, index = relation_at(window, pos)
        menu.addSection(tr("Relation"))
        menu.addAction(icons.icon("mdi.delete"), tr("Delete constraint"),
                       lambda: delete_dimension(window, cont, index))
    else:
        node = part_at(window, pos)
        tree = window.builder.active_tree()
        edge = fillet_edge_at(window, pos) if node is not None else None
        if edge is not None:
            # the rounded edge under the mouse first: its own Remove, so
            # the part's Delete below is not taken for it
            fillet_menu(window, menu, *edge)
            menu.addSeparator()
        if node is not None:
            tree.select_nodes([node])
            menu.addSection(node.name or tr("Part"))
            from . import normal_to
            menu.addAction(normal_to.action(window))
            menu.addAction(icons.icon("mdi.draw"), tr("Sketch on a face"),
                           lambda: _sketch_on_face(window))
            menu.addSeparator()
        for op, kind, label, glyph in round_ui.ACTIONS:
            menu.addAction(icons.icon(glyph), tr(label),
                           lambda o=op, k=kind: round_ui.start(window, o, k))
        menu.addAction(icons.icon("mdi.vector-polyline-edit"),
                       tr("Edit vertices (Edit Mode)"),
                       lambda: window.set_edit_mode(True))
        menu.addAction(icons.icon("mdi.ruler"), tr("Measure"),
                       lambda: _measure(window))
        if node is not None:
            menu.addSeparator()
            menu.addAction(icons.icon("mdi.eye-off"), tr("Hide"),
                           lambda: window.model.set_visible(node, False))
            menu.addAction(icons.icon("mdi.delete"),
                           tr("Delete “{name}” (the whole part)").format(
                               name=node.name),
                           lambda: _delete(window, node))
    menu.addSeparator()
    from . import viewnav
    menu.addAction(icons.icon("mdi.fit-to-page-outline"), tr("Zoom to Fit"),
                   lambda: _fit(view))
    menu.addAction(icons.icon("mdi.magnify-scan"), tr("Zoom to Selection"),
                   lambda: viewnav.focus_3d(view))
    views = menu.addMenu(icons.icon("mdi.cube-scan"),
                         tr("View Orientation"))
    for name in ORIENTATIONS:
        views.addAction(tr(name), lambda n=name: view.set_view(n))
    menu.exec_(view.mapToGlobal(pos))
    return menu


def _fit(view):
    view.fit()
    view.user_moved = True
    view.update()


def _sketch_on_face(window):
    from . import face_sketch
    face_sketch.start(window)


def _measure(window):
    from . import measure3d
    measure3d.start(window)


def _delete(window, node):
    from . import delete_ui
    delete_ui.delete_nodes(window, window.model, [node])
