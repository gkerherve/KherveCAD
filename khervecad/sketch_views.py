# KherveCAD - easy CAD GUI on the OpenSCAD engine.
# Copyright (C) 2026 Gwilherm Kerherve. GPL-3.0-or-later; see LICENSE.
"""The view buttons at the end of SolidWorks' Sketch tab (2026-12-13,
the user: "make it exactly like SolidWorks"): Normal To (square on to
the open sketch) and the Isometric / Dimetric / Trimetric views."""

#: (yaw, pitch) of each standard view, as View3D measures them
ANGLES = {"Isometric": (-45.0, 35.264), "Dimetric": (-70.0, 20.7),
          "Trimetric": (-60.0, 23.0)}

TIPS = {
    "sk_normal_to": ("Normal To",
                     "Looks straight at the sketch, framed.",
                     ["Click it while a sketch is open."], ""),
    "view_isometric": ("Isometric", "The model seen from a corner, "
                       "equal angles to the three axes.", [], ""),
    "view_dimetric": ("Dimetric", "The model seen with two axes at "
                      "equal angles.", [], ""),
    "view_trimetric": ("Trimetric", "The model seen with three "
                       "different angles.", [], ""),
}


def normal_to(win):
    """Square on to the open sketch: the 2D sketch framed; with no sketch
    open, the 3D view looks straight at the Front plane."""
    from . import sketch_mode
    if sketch_mode.active(win) and sketch_mode.sketching(win) \
            and win.view2d.isVisible():
        sketch_mode._frame_2d(win)
        return
    win.view3d.set_view("Front")


def show(win, name):
    from . import sketch_mode
    if sketch_mode.active(win) and sketch_mode.sketching(win):
        sketch_mode.finish(win)          # the 3D view, like SolidWorks
    v = win.view3d
    start = dict(yaw=v.yaw, pitch=v.pitch, target=list(v.target),
                 distance=v.distance)
    v.yaw, v.pitch = ANGLES[name]
    v.fit()
    goal = dict(yaw=v.yaw, pitch=v.pitch, target=list(v.target),
                distance=v.distance)
    v.yaw, v.pitch = start["yaw"], start["pitch"]
    v.target, v.distance = start["target"], start["distance"]
    from . import view_anim
    view_anim.glide_3d(v, goal)


def actions(win):
    acts = getattr(win, "_sketch_view_actions", None)
    if acts is not None:
        return acts
    from PyQt5.QtWidgets import QAction
    from . import icons, language, toolbars, tooltips
    tooltips.TIPS.update(TIPS)
    acts = []
    for key, glyph, text, slot in (
            ("sk_normal_to", "mdi.arrow-collapse-down", "Normal To",
             lambda: normal_to(win)),
            ("view_isometric", "mdi.cube-outline", "Isometric",
             lambda: show(win, "Isometric")),
            ("view_dimetric", "mdi.cube-scan", "Dimetric",
             lambda: show(win, "Dimetric")),
            ("view_trimetric", "mdi.cube", "Trimetric",
             lambda: show(win, "Trimetric"))):
        act = QAction(icons.icon(glyph, icons.family_color("measure")),
                      language.tr(text), win)
        act.setData(key)
        toolbars.remember_glyph(act, glyph, "measure")
        tooltips.apply(act, key)
        act.triggered.connect(lambda _=False, f=slot: f())
        acts.append(act)
    win._sketch_view_actions = acts
    return acts
