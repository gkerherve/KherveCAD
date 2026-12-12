"""The Fillet / Chamfer window beside the 3D view while edges are picked
(2026-12-12, the user: the wheel's chamfer sizes could only be typed
into Properties, and an uneven chamfer could not be made at all).

SolidWorks' FilletXpert / Chamfer PropertyManager in small: the type
(fillet or chamfer), the radius or distance, and for a chamfer its kind
— Equal distance, Distance-distance (`distance2`) or Angle-distance
(`angle`) — with Flip direction. Every change is written to the fillet
node at once (the part updates); OK applies the picked edges as Done /
Esc does, Cancel drops the edges not yet applied.

Copyright (C) 2026 Gwilherm Kerherve

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.
"""

from . import language

EQUAL, TWO, ANGLE = "equal", "distance_distance", "angle_distance"


def chamfer_type(params) -> str:
    if float(params.get("angle") or 0) > 0:
        return ANGLE
    if float(params.get("distance2") or 0) > 0:
        return TWO
    return EQUAL


def open_panel(window, node, on_ok, on_cancel, picks=None):
    """Show the window for the fillet *node*; returns it. *picks* =
    (on_remove, on_current): the "Edges and faces" list of what was
    clicked, filled by `set_picks(panel, "picks", rows)`."""
    from .tool_panel import ToolPanel
    tr = language.tr
    model = window.model
    old = getattr(window, "_fillet_panel", None)
    if old is not None:
        try:
            old.hide()
            old.deleteLater()
        except RuntimeError:                 # pragma: no cover
            pass
    p = node.params
    panel = ToolPanel(window.view3d, tr("Fillet / Chamfer"),
                      on_ok=on_ok, on_cancel=on_cancel)
    panel.hint(tr("Click the edges (a face takes all its edges); click "
                  "one again to take it out. OK applies them."))

    def show_rows():
        chamfer = node.params.get("kind") == "chamfer"
        kind = chamfer_type(node.params) if chamfer else EQUAL
        if chamfer and panel.fields.get("ctype") is not None:
            kind = panel.fields["ctype"].currentData() or kind
        panel.show_row("ctype", chamfer)
        panel.show_row("distance2", chamfer and kind == TWO)
        panel.show_row("angle", chamfer and kind == ANGLE)
        panel.show_row("flip", chamfer and kind != EQUAL)
        caption = panel._rows.get("radius")
        if caption and hasattr(caption[0], "setText"):
            caption[0].setText(tr("Distance:") if chamfer
                               else tr("Radius:"))
        panel.adjustSize()

    def set_kind(value):
        model.set_param(node, "kind", value)
        show_rows()

    def set_ctype(value):
        if value == EQUAL:
            for key, v in (("distance2", 0.0), ("angle", 0.0),
                           ("flip", False)):
                if node.params.get(key):
                    model.set_param(node, key, v)
        elif value == TWO:
            if node.params.get("angle"):
                model.set_param(node, "angle", 0.0)
            if not float(node.params.get("distance2") or 0):
                d2 = float(node.params.get("radius", 2.0))
                model.set_param(node, "distance2", d2)
                panel.set_value("distance2", d2)
        elif value == ANGLE:
            if node.params.get("distance2"):
                model.set_param(node, "distance2", 0.0)
            if not float(node.params.get("angle") or 0):
                model.set_param(node, "angle", 45.0)
                panel.set_value("angle", 45.0)
        show_rows()

    if picks is not None:
        panel.picklist("picks", tr("Edges and faces"), picks[0],
                       picks[1])
    panel.choice("kind", tr("Type:"),
                 [("round", tr("Fillet")), ("chamfer", tr("Chamfer"))],
                 p.get("kind", "round"), set_kind)
    panel.choice("ctype", tr("Chamfer type:"),
                 [(EQUAL, tr("Equal distance")),
                  (TWO, tr("Distance-distance")),
                  (ANGLE, tr("Angle-distance"))],
                 chamfer_type(p), set_ctype)
    panel.number("radius", tr("Radius:"), float(p.get("radius", 2.0)),
                 lambda v: model.set_param(node, "radius", float(v)),
                 minimum=0.01, step=0.5, decimals=3)
    panel.number("distance2", tr("Distance 2:"),
                 float(p.get("distance2") or 0.0),
                 lambda v: model.set_param(node, "distance2", float(v)),
                 minimum=0.0, step=0.5, decimals=3)
    panel.number("angle", tr("Angle:"), float(p.get("angle") or 0.0),
                 lambda v: model.set_param(node, "angle", float(v)),
                 suffix=" °", minimum=0.0, maximum=89.0, step=1.0,
                 decimals=3)
    panel.check("flip", tr("Flip direction"), bool(p.get("flip")),
                lambda on: model.set_param(node, "flip", bool(on)))
    panel.finish()
    window._fillet_panel = panel
    panel.open()
    show_rows()
    return panel


def close(window):
    panel = getattr(window, "_fillet_panel", None)
    window._fillet_panel = None
    if panel is not None:
        try:
            panel.hide()
            panel.deleteLater()
        except RuntimeError:                 # pragma: no cover
            pass
