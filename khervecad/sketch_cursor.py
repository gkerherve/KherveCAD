# KherveCAD — the sketch tools' mouse pointers
# Copyright (C) 2026 Gwilherm Kerherve
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License v3 or later.
"""SolidWorks' sketch pointers (2026-12-11, the user: "when he's in
sketch mode, he's got a pen"): a pencil whose tip is the click point,
with a small picture of what the tool draws beside it — a line, a
rectangle, a circle, an arc — and, for Smart Dimension and the
relations, an arrow with a dimension / relation mark. Painted once per
kind and cached; `for_tool` maps a 2D scene tool or a 3D sketch mode to
one, None for Select."""

_CACHE = {}

#: tool name -> the glyph drawn beside the pencil
_GLYPH = {
    "line": "line", "polyline": "line", "construction_line": "line",
    "slot": "slot", "rect": "rect", "rect_center": "rect",
    "rect_3pt": "rect", "circle": "circle", "circle_2pt": "circle",
    "circle_3pt": "circle", "circle_tangent": "circle",
    "ellipse": "circle", "arc_center": "arc", "arc_3pt": "arc",
    "arc_tangent": "arc", "polygon": "poly", "poly_reg": "poly",
    "star": "poly", "spline": "spline", "bspline": "spline",
    "conic": "spline", "point": "point", "text": "text",
}


def kind_of(tool):
    """'pencil:<glyph>', 'dimension', 'relation' or None (an arrow)."""
    t = str(tool or "")
    if not t or t in ("select", "pan"):
        return None
    if t in ("dimension", "con_dimension", "con_distance", "con_hdistance",
             "con_vdistance", "con_length", "con_radius", "con_diameter",
             "con_angle", "con_point_line", "measure"):
        return "dimension"
    if t.startswith("con_"):
        return "relation"
    if t.startswith("sk_"):
        return None                       # trim / mirror...: the cross
    return "pencil:" + _GLYPH.get(t, "")


def for_tool(tool):
    """The QCursor for *tool*, or None to keep the ordinary one."""
    kind = kind_of(tool)
    if kind is None:
        return None
    if kind not in _CACHE:
        try:
            _CACHE[kind] = _paint(kind)
        except Exception:
            _CACHE[kind] = None
    return _CACHE[kind]


def apply(widget, tool, fallback=None):
    """Put the tool's pointer on *widget* (the 2D view or the 3D view),
    else *fallback* (a Qt.CursorShape) or the arrow."""
    from PyQt5.QtCore import Qt
    cur = for_tool(tool)
    if cur is not None:
        widget.setCursor(cur)
    else:
        widget.setCursor(fallback if fallback is not None
                         else Qt.ArrowCursor)


def _paint(kind):
    from PyQt5.QtCore import QPointF, QRectF, Qt
    from PyQt5.QtGui import (QColor, QCursor, QPainter, QPainterPath,
                             QPen, QPixmap, QPolygonF)
    size = 32
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    ink = QColor(20, 20, 20)
    blue = QColor(0, 110, 200)
    if kind.startswith("pencil"):
        # the pencil, tip at (1, 1), body up-right at 45 degrees
        body = QPolygonF([QPointF(1, 1), QPointF(6, 3.5), QPointF(17, 14.5),
                          QPointF(14.5, 17), QPointF(3.5, 6)])
        p.setPen(QPen(Qt.white, 3))
        p.drawPolygon(body)
        p.setPen(QPen(ink, 1))
        p.setBrush(QColor(250, 205, 70))
        p.drawPolygon(body)
        p.setBrush(QColor(235, 200, 160))          # the sharpened wood
        p.drawPolygon(QPolygonF([QPointF(1, 1), QPointF(6, 3.5),
                                 QPointF(3.5, 6)]))
        p.setBrush(ink)                             # the lead
        p.drawPolygon(QPolygonF([QPointF(1, 1), QPointF(3, 2),
                                 QPointF(2, 3)]))
        p.setBrush(QColor(230, 120, 140))           # the eraser end
        p.drawPolygon(QPolygonF([QPointF(17, 14.5), QPointF(19, 16.5),
                                 QPointF(16.5, 19), QPointF(14.5, 17)]))
        g = kind.split(":", 1)[1]
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(Qt.white, 3.2))
        for pen in (QPen(Qt.white, 3.2), QPen(blue, 1.4)):
            p.setPen(pen)
            _glyph(p, g, QRectF(19, 19, 11, 11), QPointF, QPainterPath,
                   QPolygonF)
        hot = (1, 1)
    else:
        # an arrow pointer with a mark beside it
        arrow = QPolygonF([QPointF(1, 1), QPointF(1, 17), QPointF(5, 13),
                           QPointF(8, 20), QPointF(10.5, 19),
                           QPointF(7.5, 12.5), QPointF(13, 12.5)])
        p.setPen(QPen(Qt.white, 1.5))
        p.setBrush(ink)
        p.drawPolygon(arrow)
        for pen in (QPen(Qt.white, 3.2), QPen(blue, 1.4)):
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            if kind == "dimension":
                p.drawLine(QPointF(16, 26), QPointF(30, 26))
                p.drawLine(QPointF(16, 22), QPointF(16, 30))
                p.drawLine(QPointF(30, 22), QPointF(30, 30))
                p.drawLine(QPointF(16, 26), QPointF(19, 24))
                p.drawLine(QPointF(16, 26), QPointF(19, 28))
                p.drawLine(QPointF(30, 26), QPointF(27, 24))
                p.drawLine(QPointF(30, 26), QPointF(27, 28))
            else:                       # a relation: two linked rings
                p.drawEllipse(QPointF(20, 25), 3.5, 3.5)
                p.drawEllipse(QPointF(26, 25), 3.5, 3.5)
        hot = (1, 1)
    p.end()
    return QCursor(pm, *hot)


def _glyph(p, g, r, QPointF, QPainterPath, QPolygonF):
    x0, y0, w, h = r.x(), r.y(), r.width(), r.height()
    if g == "line":
        p.drawLine(QPointF(x0, y0 + h), QPointF(x0 + w, y0))
    elif g == "rect":
        p.drawRect(r.adjusted(0, 2, 0, -1))
    elif g == "circle":
        p.drawEllipse(r)
    elif g == "arc":
        p.drawArc(r.adjusted(0, 0, 0, h), 0, 180 * 16)
    elif g == "slot":
        path = QPainterPath()
        path.addRoundedRect(r.adjusted(0, 3, 0, -3), 2.5, 2.5)
        p.drawPath(path)
    elif g == "poly":
        cx, cy = x0 + w / 2.0, y0 + h / 2.0
        import math
        p.drawPolygon(QPolygonF([QPointF(cx + w / 2.0 * math.cos(a),
                                         cy + h / 2.0 * math.sin(a))
                                 for a in [math.pi / 3 * i
                                           for i in range(6)]]))
    elif g == "spline":
        path = QPainterPath(QPointF(x0, y0 + h))
        path.cubicTo(QPointF(x0 + w * 0.3, y0 - h * 0.2),
                     QPointF(x0 + w * 0.7, y0 + h * 1.2),
                     QPointF(x0 + w, y0))
        p.drawPath(path)
    elif g == "point":
        p.drawEllipse(QPointF(x0 + w / 2.0, y0 + h / 2.0), 1.5, 1.5)
    elif g == "text":
        p.drawLine(QPointF(x0, y0 + 1), QPointF(x0 + w, y0 + 1))
        p.drawLine(QPointF(x0 + w / 2.0, y0 + 1),
                   QPointF(x0 + w / 2.0, y0 + h))
