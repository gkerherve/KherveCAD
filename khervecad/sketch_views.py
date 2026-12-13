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
                       "equal angles to the three axes.",
                       ["Click it: the 3D view turns."], ""),
    "view_dimetric": ("Dimetric", "The model seen with two axes at "
                      "equal angles.", ["Click it: the 3D view turns."], ""),
    "view_trimetric": ("Trimetric", "The model seen with three "
                       "different angles.", ["Click it: the 3D view turns."], ""),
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


def _paint(key):
    """SolidWorks-coloured icons (2026-12-13, the user: "not purple"):
    a pale grey cube with its faces shaded and a blue front for the
    views, a blue arrow onto a grey plane for Normal To."""
    from PyQt5.QtCore import QPointF, Qt
    from PyQt5.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, \
        QPolygonF
    pm = QPixmap(64, 64)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    edge = QPen(QColor(70, 78, 90), 2.2)
    blue = QColor(40, 110, 200)

    def poly(pts, fill):
        p.setPen(edge)
        p.setBrush(fill)
        p.drawPolygon(QPolygonF([QPointF(x, y) for x, y in pts]))
    if key == "sk_normal_to":
        poly([(6, 44), (40, 44), (58, 56), (24, 56)], QColor(205, 210, 218))
        p.setPen(QPen(blue, 5, cap=Qt.RoundCap))
        p.drawLine(32, 6, 32, 38)
        p.setPen(Qt.NoPen)
        p.setBrush(blue)
        p.drawPolygon(QPolygonF([QPointF(22, 30), QPointF(42, 30),
                                 QPointF(32, 46)]))
    else:
        # the cube seen as each view sees it: top, left, right faces
        tilt = {"view_isometric": (14, 14), "view_dimetric": (8, 18),
                "view_trimetric": (10, 20)}[key]
        a, b = tilt
        top = [(32, 6), (58, 6 + a), (32, 6 + 2 * a), (6, 6 + a)]
        left = [(6, 6 + a), (32, 6 + 2 * a), (32, 58), (6, 58 - a)]
        right = [(32, 6 + 2 * a), (58, 6 + a), (58, 58 - a), (32, 58)]
        poly(top, QColor(232, 234, 238))
        poly(left, blue)
        poly(right, QColor(190, 196, 206))
    p.end()
    return QIcon(pm)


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
        act = QAction(_paint(key), language.tr(text), win)
        act.setData(key)
        # "painted": restyle_icons keeps this drawing in every style
        toolbars.remember_glyph(act, "painted", "measure")
        tooltips.apply(act, key)
        act.triggered.connect(lambda _=False, f=slot: f())
        acts.append(act)
    win._sketch_view_actions = acts
    return acts
