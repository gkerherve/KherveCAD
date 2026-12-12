"""Picking the edges of a fillet by clicking them in the 3D view.

`start(window, node)` arms the 3D view's pick mode on the fillet's own
part (the mesh of its children, in the frame the view shows) and keeps
it armed: every click on an edge adds that edge to the node, a click on
a face adds every crease edge bounding that face, Esc or a right click
finishes. The picked edge is stored in the part's LOCAL frame — the
one the fillet's children live in — so the fillet survives moving,
rotating or placing the part: the world mesh the view shows and the
local mesh the fillet computes on are the same tessellation in the same
order, so a picked world vertex maps to its local twin by index.

Copyright (C) 2026 Gwilherm Kerherve

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.
"""

from . import fillet, mesh, units


def _vkey(v):
    return (round(v[0], 5), round(v[1], 5), round(v[2], 5))


def meshes(window, node):
    """``(world_tris, local_tris)`` of the fillet's children as the
    view shows them and as the fillet computes on them — same length
    and order — or ``(None, None)`` when they cannot be matched."""
    from . import bake
    root = window._render_scope()[0]
    iso = root if root is not window.model.root else None
    fn = window.model.effective_fn()
    env = bake._codegen_env(node)
    mesh._set_fn(fn)
    try:
        local = [t for t, _c, _s in
                 mesh._children_mesh(node, env, None, frozenset(), False)]
    finally:
        mesh._set_fn(None)
    if not local:
        return None, None
    # the world copy is the SAME uncut triangles placed where the view
    # shows the part: the fillet's own (cut) mesh has other triangles
    # once a first edge or face is rounded, so a second pick could not
    # match them up and refused to start
    with window._isolated_frame(iso):
        m = mesh.ancestor_matrix(node, env, stop=iso)
        m = mesh.mat_mul(m, mesh.node_matrix(node, env))
    world = [tuple(_apply(m, v) for v in t) for t in local]
    return world, local


def _apply(m, v):
    x, y, z = v[0], v[1], v[2]
    return (m[0][0] * x + m[0][1] * y + m[0][2] * z + m[0][3],
            m[1][0] * x + m[1][1] * y + m[1][2] * z + m[1][3],
            m[2][0] * x + m[2][1] * y + m[2][2] * z + m[2][3])


def seeds_from_pick(desc, world, local) -> list:
    """The edge seeds (6-number rows, local frame) a pick means: the
    clicked edge, or every crease edge bounding the clicked face."""
    w2l = {}
    for wt, lt in zip(world, local):
        for wv, lv in zip(wt, lt):
            w2l[_vkey(wv)] = lv
    if desc.get("kind") == "edge":
        a, b = desc["seg"]
        la, lb = w2l.get(_vkey(a)), w2l.get(_vkey(b))
        if la is None or lb is None:
            return []
        return [[round(v, 4) for v in (*la, *lb)]]
    if desc.get("kind") == "face":
        index_of = {}
        for i, wt in enumerate(world):
            index_of[tuple(_vkey(v) for v in wt)] = i
        face = set()
        for wt in desc.get("tris", ()):
            i = index_of.get(tuple(_vkey(v) for v in wt))
            if i is not None:
                face.add(i)
        if not face:
            return []
        # crease edges with exactly one side on the face
        tri_of = {}
        for i, lt in enumerate(local):
            keys = [_vkey(v) for v in lt]
            for k in range(3):
                tri_of[(keys[k], keys[(k + 1) % 3])] = i
        seeds = []
        for e in fillet.crease_edges(local):
            ka, kb = _vkey(e.a), _vkey(e.b)
            sides = [tri_of.get((ka, kb)), tri_of.get((kb, ka))]
            if sum(1 for s in sides if s in face) == 1:
                seeds.append([round(v, 4) for v in (*e.a, *e.b)])
        return seeds
    return []


def face_from_pick(desc, world, local):
    """A face click as a fillet `faces` row [x, y, z, nx, ny, nz] in the
    local frame — the FACE is kept, so its edges (holes cut later
    included) are found again on every rebuild. None if not a face."""
    if desc.get("kind") != "face" or not desc.get("tris"):
        return None
    w2l = {}
    for wt, lt in zip(world, local):
        for wv, lv in zip(wt, lt):
            w2l[_vkey(wv)] = lv
    tri = [w2l.get(_vkey(v)) for v in desc["tris"][0]]
    if any(v is None for v in tri):
        return None
    a, b, c = tri
    n = fillet._unit(fillet._cross(fillet._sub(b, a), fillet._sub(c, a)))
    centre = [(a[i] + b[i] + c[i]) / 3.0 for i in range(3)]
    return [round(v, 4) for v in centre] + [round(v, 6) for v in n]


def _boundary(tris):
    """A face's outline: the triangle sides used once, as segments."""
    seen = {}
    for t in tris:
        for k in range(3):
            a, b = t[k], t[(k + 1) % 3]
            key = frozenset((_vkey(a), _vkey(b)))
            seen[key] = None if key in seen else [list(a), list(b)]
    return [s for s in seen.values() if s is not None]


def start(window, node) -> bool:
    """Arm the pick for *node* (a fillet). Returns False when the part
    has nothing to pick on.

    Clicks are kept PENDING — drawn on the part, counted in the banner —
    and written to the fillet once, at Done / Esc / right-click: each
    click used to rebuild the whole fillet, frozen seconds a click on the
    thimble's 30k triangles (2026-12-11, the user: "a lot of loading when
    you do fillet")."""
    world, local = meshes(window, node)
    if world is None:
        window.statusBar().showMessage(
            f"{node.name}: nothing to pick edges on yet — put a solid "
            "inside it first.", 6000)
        return False
    view = window.view3d
    model = window.model
    pending = {"edges": [], "faces": [], "lines": []}
    creases = []                           # the pick mesh's, made once

    def count():
        return len(node.params.get("edges") or []) + \
            len(node.params.get("faces") or []) + \
            len(pending["edges"]) + len(pending["faces"])

    def banner():
        n = count()
        picked = f" · {n} picked" if n else ""
        return (f"Fillet: click an edge to round it (a face rounds all "
                f"its edges){picked} · Done, Esc or right-click to apply")

    def labeler(desc, _key):
        return ("Edge — click to fillet" if desc.get("kind") == "edge"
                else "Face — click to fillet every edge round it")

    def run_of(seg):
        """The whole tangent run through a clicked segment, to draw."""
        try:
            if not creases:
                creases.extend(fillet.crease_edges(world))
            ka, kb = _vkey(seg[0]), _vkey(seg[1])
            for e in creases:
                if {_vkey(e.a), _vkey(e.b)} == {ka, kb}:
                    pts = fillet.chain(creases, e)
                    pts = [list(p) for p in pts["points"]] + (
                        [list(pts["points"][0])] if pts["closed"] else [])
                    return [pts]
        except Exception:                  # drawing only: never fail
            pass
        return [[list(seg[0]), list(seg[1])]]

    def commit():
        if not (pending["edges"] or pending["faces"]):
            return
        faces = [list(r) for r in (node.params.get("faces") or [])]
        edges = [list(r) for r in (node.params.get("edges") or [])]
        if pending["faces"]:
            faces += pending["faces"]
            if not pending["edges"]:
                model.set_param(node, "faces", faces)
                return
            node.params["faces"] = faces   # one rebuild, by the edges
        model.set_param(node, "edges", edges + pending["edges"])
        pending["edges"], pending["faces"] = [], []

    drawn = []                             # (row, lines) still picked

    l2w = {}
    for wt, lt in zip(world, local):
        for wv, lv in zip(wt, lt):
            l2w[_vkey(lv)] = wv

    def lines_of(key, row):
        """World lines of a picked row: drawn when it was clicked, else
        (applied earlier) the tangent run through its local seed."""
        for r, lines in drawn:
            if r is row:
                return lines
        if key == "edges":
            a, b = l2w.get(_vkey(row[:3])), l2w.get(_vkey(row[3:6]))
            if a is not None and b is not None:
                return run_of((a, b))
        return []

    def picked_rows():
        """[(key, row)] of every edge and face: applied, then pending."""
        out = []
        for key in ("edges", "faces"):
            out += [(key, r) for r in (node.params.get(key) or [])]
            out += [(key, r) for r in pending[key]]
        return out

    def ident(key, row):
        return (key, tuple(round(float(v), 4) for v in row))

    def fill_list():
        panel = getattr(window, "_fillet_panel", None)
        if panel is None or not getattr(panel, "lists", None):
            return
        rows, n_edge, n_face = [], 0, 0
        for key, row in picked_rows():
            if key == "edges":
                n_edge += 1
                pts = [p for ln in lines_of(key, row) for p in ln]
                length = sum(
                    sum((float(a[i]) - float(b[i])) ** 2
                        for i in range(3)) ** 0.5
                    for a, b in zip(pts, pts[1:])) if pts else 0.0
                label = f"Edge {n_edge}" + (
                    f"  ·  {length:.1f} {units.symbol(model.unit)}"
                    if length else "")
            else:
                n_face += 1
                label = f"Face {n_face}"
            rows.append((label, ident(key, row)))
        panel.set_picks("picks", rows)

    def remove_picked(data):
        key, values = data
        match = (lambda r: tuple(round(float(v), 4) for v in r) == values)
        take_out(key, match, "edge" if key == "edges" else "face")
        view.pick_lines_hot = []
        arm()

    def show_picked(data):
        view.pick_lines_hot = []
        if data:
            key, values = data
            for k, row in picked_rows():
                if ident(k, row) == data:
                    view.pick_lines_hot = list(lines_of(k, row))
                    break
        view.update()

    def redraw():
        rows = pending["edges"] + pending["faces"]
        pending["lines"] = [ln for r, lines in drawn
                            if any(r is x for x in rows) for ln in lines]
        # every pick, applied or not, stays drawn while the window is open
        pending["lines"] = [ln for k, r in picked_rows()
                            for ln in lines_of(k, r)]
        fill_list()

    def take_out(key, match, what):
        """A second click on a picked edge / face takes it back out
        (SolidWorks) — there was no way to undo a wrong click but
        Cancel."""
        before = len(pending[key])
        pending[key] = [r for r in pending[key] if not match(r)]
        if len(pending[key]) == before:
            rows = [list(r) for r in (node.params.get(key) or [])]
            keep = [r for r in rows if not match(r)]
            if len(keep) < len(rows):
                model.set_param(node, key, keep)
        redraw()
        window.statusBar().showMessage(
            f"That {what} is taken out of the fillet.", 3000)

    def on_pick(desc, _key):
        if desc is None:                     # finished / cancelled
            from . import fillet_panel
            fillet_panel.close(window)
            if pending.get("cancelled"):
                # the window's Cancel: the clicks not applied are dropped,
                # and a fillet left with no edge at all goes away
                pending["edges"], pending["faces"] = [], []
                pending["lines"] = []
                view.pick_lines = []
                if not (node.params.get("edges") or
                        node.params.get("faces")) and \
                        node.parent is not None:
                    model.ungroup(node)
                window.statusBar().showMessage("Fillet cancelled.", 3000)
                return
            commit()
            pending["lines"] = []
            window.statusBar().showMessage(
                f"{node.name}: {count()} edge(s) / face(s) — the exact "
                "render "
                "shows the rounding a moment after each change; "
                "right-click the fillet ▸ Pick edges to add more.",
                8000)
            window.builder.active_tree().select_nodes([node])
            return
        row = face_from_pick(desc, world, local)
        if row is not None:
            faces = [list(r) for r in (node.params.get("faces") or [])] + \
                pending["faces"]
            same = any(all(abs(float(a) - float(b)) < 1e-3
                           for a, b in zip(row[3:], f[3:])) and
                       abs(sum((float(row[i]) - float(f[i])) * float(row[3 + i])
                               for i in range(3))) < 1e-3
                       for f in faces)       # same plane, same way
            if same:
                take_out("faces", lambda f: all(
                    abs(float(a) - float(b)) < 1e-3
                    for a, b in zip(row[3:], f[3:])) and abs(sum(
                        (float(row[i]) - float(f[i])) * float(row[3 + i])
                        for i in range(3))) < 1e-3, "face")
            else:
                pending["faces"].append(row)
                drawn.append((row, _boundary(desc.get("tris") or ())))
                redraw()
            arm()
            return
        seeds = seeds_from_pick(desc, world, local)
        have = [list(r) for r in (node.params.get("edges") or [])] + \
            pending["edges"]
        new = [s for s in seeds if not any(
            all(abs(float(a) - float(b)) < 1e-3 for a, b in zip(s, h))
            for h in have)]
        if new:
            pending["edges"] += new
            lines = run_of(desc["seg"]) if desc.get("seg") else []
            drawn.extend((r, lines) for r in new)
            redraw()
        else:
            take_out("edges", lambda h: any(
                all(abs(float(a) - float(b)) < 1e-3 for a, b in zip(s, h))
                for s in seeds), "edge")
        arm()

    def arm():
        view.start_pick(on_pick, groups=[(node, world)], banner=banner(),
                        ignore_miss=True, keep_nav=True,
                        labeler=labeler)
        view.pick_lines = list(pending["lines"])   # what is picked so far
        view.update()

    arm()
    try:                       # the window: type, sizes, chamfer kind, OK
        from . import fillet_panel

        def cancel():
            pending["cancelled"] = True
            view.cancel_pick()
        fillet_panel.open_panel(window, node, on_ok=view.cancel_pick,
                                on_cancel=cancel,
                                picks=(remove_picked, show_picked))
        redraw()
        arm()
    except Exception:                      # pragma: no cover - UI only
        pass
    return True
