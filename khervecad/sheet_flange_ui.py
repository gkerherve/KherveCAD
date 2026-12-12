"""Contour Flange and Edge Flange as tool windows (2026-12-12, the user:
the EL bracket 24-WC-46 must be made with the sheet metal tools, by
mouse). SolidWorks' way:

* **Contour Flange** (Base Flange from an open sketch): select the lines
  of a sketch drawn on the Front plane (or one parallel to it), press
  the button: the chain of lines is the sheet's face, with thickness,
  bend radius, width, One side / Mid-plane and Reverse in the window.
* **Edge Flange**: click the edge, then the window — height, angle,
  radius, position (Material Inside / Bend Outside) and **Flange
  profile**: a sketch picked in the tree whose closed outline (drawn on
  any plane parallel to the flange, e.g. Detail A on the Front plane) is
  the flange's own outline, cut where the bend ends.

Every change rebuilds the feature at once from the rows the body had
when the window opened; Cancel puts those rows back.

Copyright (C) 2026 Gwilherm Kerherve

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.
"""

import copy
import math

from . import language, sheet_body, sheet_metal_ops as ops

TOL = 1e-3
_OPEN = {}                       # one window per main window


def _say(win, text):
    from . import sheet_metal_ui as ui
    ui._say(win, text)


def _scope(win):
    root = win._render_scope()[0]
    return root if root is not win.model.root else None


def _lines(nodes):
    """Every sketch line in *nodes* (and inside them), construction
    lines left out."""
    out, seen = [], set()
    for node in nodes:
        for n in node.walk():
            if n.type == "line" and n.id not in seen and \
                    n.params.get("modifier") != "%" and \
                    not n.params.get("bulge"):
                seen.add(n.id)
                out.append(n)
    return out


def world_points(win, line):
    """The two ends of a sketch line in the scope's frame."""
    from . import anchors, mesh
    env = anchors.doc_env(win.model)
    iso = _scope(win)
    with win._isolated_frame(iso):
        m = mesh.ancestor_matrix(line, env, stop=iso)
    p = line.params
    ends = []
    for k in ("1", "2"):
        q = (mesh.rv(p.get("x" + k, 0), env), mesh.rv(p.get("y" + k, 0), env),
             0.0)
        ends.append(tuple(mesh.mat_apply(m, q)) if m else q)
    return ends


def chain(segments):
    """Segments (pairs of 3D points) joined end to end -> the points in
    order and whether the chain closes. ValueError when they branch or
    fall apart."""
    def key(p):
        return tuple(round(c / TOL) for c in p)
    ends = {}
    for i, (a, b) in enumerate(segments):
        for p in (a, b):
            ends.setdefault(key(p), []).append(i)
    if any(len(v) > 2 for v in ends.values()):
        raise ValueError(language.tr(
            "The lines branch: a profile is one chain of lines."))
    starts = [k for k, v in ends.items() if len(v) == 1]
    closed = not starts
    used = set()
    first = 0
    pt = segments[0][0]
    if starts:
        first = ends[starts[0]][0]
        a, b = segments[first]
        pt = a if key(a) == starts[0] else b
    out = [pt]
    i = first
    while i is not None:
        used.add(i)
        a, b = segments[i]
        nxt = b if key(a) == key(pt) else a
        out.append(nxt)
        pt = nxt
        i = next((j for j in ends[key(pt)] if j not in used), None)
    if len(used) != len(segments):
        raise ValueError(language.tr(
            "The lines are not joined end to end."))
    if closed:
        out.pop()
    return out, closed


# ==================================================== Contour Flange
class ContourTool:
    def __init__(self, win, lines):
        self.win, self.model = win, win.model
        self.lines = lines
        pts, closed = chain([world_points(win, ln) for ln in lines])
        if closed:
            raise ValueError(language.tr(
                "A contour flange needs an OPEN chain of lines (a closed "
                "outline is a Base Flange)."))
        ys = [p[1] for p in pts]
        if max(ys) - min(ys) > 1e-3:
            raise ValueError(language.tr(
                "Draw the contour on the Front plane (or a plane parallel "
                "to it): its lines are not all at one Y."))
        self.y = sum(ys) / len(ys)
        self.pts = [(p[0], p[2]) for p in pts]
        self.opts = dict(thickness=2.0, radius=2.0, width=60.0,
                         direction="one", reverse=False)
        self.body = self.place = None
        self.panel = None

    def open(self):
        from .tool_panel import ToolPanel
        panel = ToolPanel(self.win.view3d, language.tr("Contour Flange"),
                          on_ok=self.ok, on_cancel=self.cancel)
        self.panel = panel
        panel.hint(language.tr(
            "The selected lines are the sheet's face. Set the thickness, "
            "bend radius and width; Reverse puts the sheet on the other "
            "side of the lines."))
        panel.selection("profile", language.tr("Profile"), language.tr(
            "{n} line(s), {m} bend(s)").format(
                n=len(self.lines), m=max(0, len(self.pts) - 2)))
        panel.number("thickness", language.tr("Thickness"), 2.0,
                     lambda v: self.set("thickness", v), minimum=0.01)
        panel.number("radius", language.tr("Bend radius"), 2.0,
                     lambda v: self.set("radius", v), minimum=0.0)
        panel.number("width", language.tr("Width"), 60.0,
                     lambda v: self.set("width", v), minimum=0.1)
        panel.choice("direction", language.tr("Direction"),
                     [("one", language.tr("One side")),
                      ("mid", language.tr("Mid-plane"))], "one",
                     lambda v: self.set("direction", v))
        panel.check("reverse", language.tr("Reverse (thickness side)"),
                    False, lambda v: self.set("reverse", bool(v)))
        panel.finish()
        panel.open()
        _OPEN[id(self.win)] = self
        self.apply()

    def set(self, key, value):
        self.opts[key] = value
        self.apply()

    def apply(self):
        o, model = self.opts, self.model
        pts = list(reversed(self.pts)) if o["reverse"] else list(self.pts)
        if self.body is None:
            parent = self.win.builder.isolated_component()
            self.body = ops.insert_contour(model, pts, o["width"],
                                           parent=parent,
                                           name="Contour-Flange1")
            self.place = model.wrap_nodes([self.body], "translate")
            if self.place is not None:
                model.rename(self.place, "Contour flange position")
        else:
            model.set_param(self.body, "contour",
                            [[float(p[0]), float(p[1])] for p in pts])
        model.set_param(self.body, "width", float(o["width"]))
        model.set_param(self.body, "thickness", float(o["thickness"]))
        model.set_param(self.body, "radius", float(o["radius"]))
        if self.place is not None:
            y = self.y - (o["width"] / 2.0 if o["direction"] == "mid"
                          else 0.0)
            model.set_param(self.place, "y", round(y, 6))
        errors = ops.built(model, self.body).errors
        self.panel.set_ok_enabled(not errors)
        if errors:
            _say(self.win, "Sheet metal: " + errors[0])

    def _close(self):
        _OPEN.pop(id(self.win), None)
        if self.panel is not None:
            self.panel.hide()
            self.panel.deleteLater()

    def ok(self, *_a):
        self._close()
        for ln in self.lines:                # the sketch is in the body
            ln.visible = False
            self.model.node_changed.emit(ln)
        if self.body is not None:
            parent = self.win.builder.isolated_component()
            if parent is None:
                self.win._geometry_created_in_main(self.place or self.body)
            self.win.builder.active_tree().select_nodes([self.body])
            from . import sheet_metal_ui as ui
            ui.report(self.win, self.body)

    def cancel(self, *_a):
        self._close()
        if self.place is not None:
            self.model.remove_node(self.place)
        elif self.body is not None:
            self.model.remove_node(self.body)
        self.body = self.place = None


def contour(win, nodes):
    old = _OPEN.get(id(win))
    if old is not None:
        old.cancel()
    lines = _lines(nodes)
    if not lines:
        return None
    tool = ContourTool(win, lines)
    tool.open()
    return tool


# ======================================================= Edge Flange
KEYS = ("flanges", "profiles", "pholes")
POSITIONS = [(0, "Material Inside"), (1, "Bend Outside")]


def profile_points(model, body, panel_no, world, matrix):
    """World points of a sketch outline -> the flange's profile frame (x
    along its edge from the start, y away from where the bend ends)."""
    from .sheet_jog_ui import _local
    built = ops.built(model, body)
    pan = built.panels[panel_no] if 0 <= panel_no < len(built.panels) \
        else None
    if pan is None:
        raise ValueError(language.tr("The flange is not made yet."))
    f = pan.frame
    out = []
    for p in world:
        q = sheet_body._sub(_local(matrix, p), f.o)
        out.append((round(-sheet_body._dot(q, f.u), 4),
                    round(sheet_body._dot(q, f.v), 4)))
    return out


def outline_world(win, nodes):
    """The closed outline the picked sketch draws, as world points."""
    lines = _lines(nodes)
    if lines:
        pts, closed = chain([world_points(win, ln) for ln in lines])
        if not closed:
            raise ValueError(language.tr(
                "The profile's lines do not close: join the last line to "
                "the first."))
        return pts
    from . import anchors, mesh
    env = anchors.doc_env(win.model)
    iso = _scope(win)
    for node in nodes:
        for n in node.walk():
            pts = ops.outline_of(n, env) if n.type in (
                "rect", "polygon") else None
            if pts:
                with win._isolated_frame(iso):
                    m = mesh.ancestor_matrix(n, env, stop=iso)
                return [tuple(mesh.mat_apply(m, (p[0], p[1], 0.0)))
                        if m else (p[0], p[1], 0.0) for p in pts]
    raise ValueError(language.tr(
        "Pick a sketch whose lines close an outline (the flange's "
        "shape)."))


class FlangeTool:
    def __init__(self, win, body, edge):
        self.win, self.model, self.body = win, win.model, body
        self.edge = edge                      # (panel, edge)
        self.saved = {k: copy.deepcopy(body.params.get(k) or [])
                      for k in KEYS}
        r = sheet_body._num(body.params.get("radius", 2.0),
                            ops._env(self.model), 2.0)
        self.opts = dict(height=20.0, angle=90.0, radius=0.0,
                         position=0, profile=None)
        self.r0 = r
        self.profile_nodes = []
        self.panel_no = None
        self.panel = None
        self.slot = None

    def open(self):
        from .tool_panel import ToolPanel
        panel = ToolPanel(self.win.view3d, language.tr("Edge Flange"),
                          on_ok=self.ok, on_cancel=self.cancel)
        self.panel = panel
        panel.hint(language.tr(
            "Height is to the outside of the bend. For a flange of any "
            "shape, click Flange profile, then the sketch of its outline "
            "in the tree."))
        panel.selection("edge", language.tr("Edge"), language.tr(
            "Panel {p}, edge {e}").format(p=self.edge[0], e=self.edge[1]))
        panel.number("height", language.tr("Height"), 20.0,
                     lambda v: self.set("height", v), minimum=0.1)
        panel.number("angle", language.tr("Angle"), 90.0,
                     lambda v: self.set("angle", v), suffix=" °",
                     minimum=-179.0, maximum=179.0, step=5.0)
        panel.number("radius", language.tr("Bend radius (0 = the body's)"),
                     0.0, lambda v: self.set("radius", v), minimum=0.0)
        panel.choice("position", language.tr("Flange position"),
                     [(v, language.tr(t)) for v, t in POSITIONS], 0,
                     lambda v: self.set("position", v))
        panel.selection("profile", language.tr("Flange profile"),
                        language.tr("Rectangle (click, then a sketch in "
                                    "the tree)"),
                        on_activate=lambda k: self.listen())
        panel.finish()
        panel.open()
        _OPEN[id(self.win)] = self
        self.apply()

    def set(self, key, value):
        self.opts[key] = value
        self.apply()

    # --------------------------------------------------- the profile
    def _trees(self):
        b = self.win.builder
        return [t for t in (getattr(b, "tree", None),
                            getattr(getattr(b, "object_tab", None), "tree",
                                    None)) if t is not None]

    def listen(self):
        """The next sketch picked in the tree is the flange's profile."""
        self.panel.set_active("profile")
        nodes = self.win.builder.active_tree().selected_nodes()
        if nodes and nodes != [self.body] and _usable(nodes):
            self.take(nodes)
            return
        if self.slot is None:
            self.slot = self.take
            for t in self._trees():
                t.selection_changed.connect(self.slot)

    def _unlisten(self):
        if self.slot is not None:
            for t in self._trees():
                try:
                    t.selection_changed.disconnect(self.slot)
                except (TypeError, RuntimeError):
                    pass
            self.slot = None

    def take(self, nodes):
        if not nodes or not _usable(nodes):
            return
        try:
            world = outline_world(self.win, nodes)
        except ValueError as exc:
            _say(self.win, str(exc))
            return
        self._unlisten()
        self.profile_nodes = list(nodes)
        self.world = world
        self.opts["profile"] = True
        self.panel.set_active(None)
        self.panel.boxes["profile"].set_text(", ".join(
            n.name for n in nodes))
        self.apply()

    # --------------------------------------------------- the flange
    def apply(self):
        model, body, o = self.model, self.body, self.opts
        for k in KEYS:                       # from where it stood
            model.set_param(body, k, copy.deepcopy(self.saved[k]))
        rows = [list(r) for r in self.saved["flanges"]]
        index = len(rows)
        self.panel_no = len(ops.built(model, body).panels)
        row = [int(self.edge[0]), int(self.edge[1]), float(o["height"]),
               float(o["angle"]), float(o["radius"]), 0.0, 0.0, 0,
               int(o["position"])]
        try:
            ops._set(model, body, "flanges", rows + [row])
            if o["profile"]:
                from . import bake, mesh
                iso = _scope(self.win)
                with self.win._isolated_frame(iso):
                    matrix = mesh.ancestor_matrix(
                        body, bake._codegen_env(body), stop=iso)
                pts = profile_points(model, body, self.panel_no,
                                     self.world, matrix)
                prof = [list(r) for r in self.saved["profiles"]
                        if r and int(r[0]) != index]
                ops._set(model, body, "profiles", prof + [
                    [index] + [c for p in pts for c in p]])
        except ValueError as exc:
            self.panel.set_ok_enabled(False)
            _say(self.win, str(exc))
            return
        self.panel.set_ok_enabled(True)

    def _close(self):
        self._unlisten()
        _OPEN.pop(id(self.win), None)
        if self.panel is not None:
            self.panel.hide()
            self.panel.deleteLater()

    def ok(self, *_a):
        self._close()
        for node in self.profile_nodes:     # the sketch is in the flange
            if node.visible:
                node.visible = False
                self.model.node_changed.emit(node)
        self.win.builder.active_tree().select_nodes([self.body])
        from . import sheet_metal_ui as ui
        ui.report(self.win, self.body)

    def cancel(self, *_a):
        self._close()
        for k in KEYS:
            self.model.set_param(self.body, k, copy.deepcopy(self.saved[k]))


def _usable(nodes):
    return any(n.type in ("line", "polygon", "rect") or
               any(c.type in ("line", "polygon", "rect") for c in n.walk())
               for n in nodes)


def edge_flange(win, body, edge):
    old = _OPEN.get(id(win))
    if old is not None:
        old.cancel()
    tool = FlangeTool(win, body, edge)
    tool.open()
    return tool
