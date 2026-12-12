# KherveCAD - easy CAD GUI on the OpenSCAD engine
# Copyright (C) 2026 KherveTools
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License v3 or later.
"""Change the regions of an extrude that is already made (2026-12-12,
the user's EL bracket by mouse: the tab's extrude had left out the
corner where the bend met the flat, and its Edit window's Profiles box
showed "2 region(s)" but took no click — SolidWorks' Edit Feature lets
the Selected Contours be picked again).

A click on the Profiles box shows every region of the extrude's sketch
numbered, the picked ones filled; a click on a region keeps or drops it
and the extrude follows at once (its Regions' `seeds` / `inside`, one
undo step a click). Esc, a right-click or the box again ends it."""


def regions_of(ext):
    return next((c for c in ext.children if c.type == "regions"), None)


def faces_and_picks(reg):
    """(face list, picked indices) of the Regions *reg*."""
    from . import regions2d
    _cs, face_list, picked = regions2d._cs(reg)
    return face_list, set(picked)


def toggle(model, reg, face_list, picked, key):
    """Keep or drop face *key*; writes the Regions' picks. False when it
    would leave nothing to extrude."""
    from . import sketch_regions as sr
    new = set(picked) ^ {key}
    if not new:
        return False
    picked.clear()
    picked.update(new)
    model.set_param(reg, "seeds",
                    [sr.seed(face_list[i][0]) for i in sorted(new)])
    model.set_param(reg, "inside", [face_list[i][2] for i in sorted(new)])
    return True


def active(window):
    return getattr(window, "_profile_pick", None) is not None


def stop(window):
    state = getattr(window, "_profile_pick", None)
    if state is None:
        return
    window._profile_pick = None
    from . import region_show
    try:
        region_show.stop(window)
        window.view3d.pick_lines = []
        window.view3d.cancel_pick()
    except RuntimeError:                       # pragma: no cover
        pass


def start(window, ext, on_change=None):
    """Pick the regions of *ext* (a linear_extrude holding a Regions)
    again. True when it started."""
    from . import mesh, region_show
    from . import sketch_regions as sr
    from .fillet_pick import _apply
    reg = regions_of(ext)
    if reg is None:
        window.statusBar().showMessage(
            "This extrude was made from whole shapes, not regions: "
            "nothing to pick.", 6000)
        return False
    stop(window)
    face_list, picked = faces_and_picks(reg)
    if not face_list:
        return False
    scope = window._render_scope()[0]
    iso = scope if scope is not window.model.root else None
    with window._isolated_frame(iso):
        mat = mesh.ancestor_matrix(reg, {}, stop=iso)
        mat = mesh.mat_mul(mat, mesh.node_matrix(reg, {}))
    groups = [(i, sr._slab_tris(cs, mat)) for i, (cs, *_l) in
              enumerate(face_list)]
    lift = 0.05
    lines, shown = [], []
    for k, (cs, loops, *_m) in enumerate(face_list):
        world = []
        for loop in loops:
            pts = [_apply(mat, (x, y, lift)) for x, y in loop]
            lines.append(pts + pts[:1])
            world.append(pts)
        at = sr.seed(cs)
        if at:
            shown.append((world, _apply(mat, (at[0], at[1], lift)), k + 1))
    view = window.view3d
    window._profile_pick = {"ext": ext, "reg": reg}
    region_show.start(window, shown)
    region_show.set_picked(window, picked)

    def banner():
        return ("Profiles: click a region to keep or drop it (%s) · Esc "
                "or right-click ends" % region_show.label(
                    picked, len(face_list)))

    def on_pick(desc, key):
        if getattr(window, "_profile_pick", None) is None:
            return
        if desc is None:                       # Esc, right-click
            window._profile_pick = None
            region_show.stop(window)
            view.pick_lines = []
            if on_change is not None:
                on_change()
            return
        if key is not None and not toggle(window.model, reg, face_list,
                                          picked, key):
            window.statusBar().showMessage(
                "Keep one region at least.", 4000)
        region_show.set_picked(window, picked)
        if on_change is not None:
            on_change()
        arm()

    def arm():
        view.pick_lines = lines
        view.start_pick(on_pick, groups=groups, banner=banner(),
                        done=False, labeler=lambda _d, k: "Region %d — "
                        "click to %s" % (k + 1, "drop" if k in picked
                                         else "keep"))
    arm()
    return True
