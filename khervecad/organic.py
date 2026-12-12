"""Organic modelling nodes: capsule, ellipsoid, rounded box, live
symmetry and posable joints.

Characters are soft, symmetric and posable — nothing a cube and a
difference() hand you. Before these, a limb was a hand-written chain
of ``hull() { scaled sphere; scaled sphere }`` blocks, a mirrored half
had to be kept in step by hand, and bending an elbow meant recomputing
every coordinate below it.

- **capsule** — a rod with round ends between two points (limbs,
  fingers, handles);
- **ellipsoid** — a sphere with three radii (heads, bodies, eyes);
- **rounded box** — a box with a fillet radius on every edge;
- **symmetry** — its children plus their mirror image across a plane,
  so one edited half updates both;
- **joint** — rotates its children about a pivot. Joints nest (a hand
  in a forearm in an upper arm), so the tree *is* the armature, and a
  pose is a handful of angles (`set_pose`).

Each compiles to one call of a small ``kcad_*`` helper module, and a
program that uses one starts with that module's definition — so an
exported .scad is still plain, standalone OpenSCAD, and the importer,
which knows the ``kcad_*`` names, rebuilds the very same node: a
lossless round trip with no pattern guessing.

No package imports at module level: model.py imports this from its
bottom to register the types, so whatever needs the tree, the
tessellator or the parser is imported when called. It also aggregates
bake.py (polyhedron and the baked-mesh nodes), which keeps the same
rule, so model, mesh and the parser each hook in exactly once.

Copyright (C) 2026 Gwilherm Kerherve

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.
"""

from __future__ import annotations

import functools
import math
import os

from . import bake
from . import features, pattern, scadfiles, scadlang, sheetmetal

#: model.SHAPE_3D / model.OPERATION (not imported: see the docstring)
SHAPE_3D = "3d"
OPERATION = "op"


def _xyz(prefix="", label=""):
    return [(f"{prefix}{a}", f"{label}{a.upper()}", "float", -1e6, 1e6)
            for a in "xyz"]


NODE_TYPES = {
    "capsule": dict(
        label="Capsule", category=SHAPE_3D, icon="mdi.pill",
        params=dict(x1=0.0, y1=0.0, z1=0.0, x2=0.0, y2=0.0, z2=30.0,
                    radius=6.0, segments=32),
        schema=[("x1", "Start X", "float", -1e6, 1e6),
                ("y1", "Start Y", "float", -1e6, 1e6),
                ("z1", "Start Z", "float", -1e6, 1e6),
                ("x2", "End X", "float", -1e6, 1e6),
                ("y2", "End Y", "float", -1e6, 1e6),
                ("z2", "End Z", "float", -1e6, 1e6),
                ("radius", "Radius", "float", 0.01, 1e6),
                ("segments", "Segments ($fn)", "int", 4, 512)]),
    "ellipsoid": dict(
        label="Ellipsoid", category=SHAPE_3D, icon="mdi.egg-outline",
        params=dict(x=0.0, y=0.0, z=0.0, rx=15.0, ry=10.0, rz=8.0,
                    segments=48),
        schema=_xyz(label="Centre ")
        + [("rx", "Radius X", "float", 0.01, 1e6),
           ("ry", "Radius Y", "float", 0.01, 1e6),
           ("rz", "Radius Z", "float", 0.01, 1e6),
           ("segments", "Segments ($fn)", "int", 4, 512)]),
    "rounded_box": dict(
        label="Rounded box", category=SHAPE_3D,
        icon="mdi.dice-6-outline",
        params=dict(x=0.0, y=0.0, z=0.0, width=30.0, depth=20.0,
                    height=10.0, radius=3.0, center=True, segments=32),
        schema=_xyz()
        + [("width", "Width (X)", "float", 0.01, 1e6),
           ("depth", "Depth (Y)", "float", 0.01, 1e6),
           ("height", "Height (Z)", "float", 0.01, 1e6),
           ("radius", "Edge radius", "float", 0.0, 1e6),
           ("center", "Center", "bool", None, None),
           ("segments", "Segments ($fn)", "int", 4, 512)]),
    "symmetry": dict(
        label="Symmetry (mirror copy)", category=OPERATION,
        icon="mdi.mirror",
        params=dict(x=1.0, y=0.0, z=0.0, cx=0.0, cy=0.0, cz=0.0),
        schema=[("x", "Plane normal X", "float", -1.0, 1.0),
                ("y", "Plane normal Y", "float", -1.0, 1.0),
                ("z", "Plane normal Z", "float", -1.0, 1.0)]
        + _xyz("c", "Plane point ")),
    "joint": dict(
        label="Joint (pivot)", category=OPERATION, icon="mdi.axis-arrow",
        params=dict(px=0.0, py=0.0, pz=0.0, rx=0.0, ry=0.0, rz=0.0,
                    min_angle=-180.0, max_angle=180.0),
        schema=_xyz("p", "Pivot ")
        + [("rx", "Bend X°", "float", -360.0, 360.0),
           ("ry", "Bend Y°", "float", -360.0, 360.0),
           ("rz", "Bend Z°", "float", -360.0, 360.0),
           ("min_angle", "Min angle°", "float", -360.0, 360.0),
           ("max_angle", "Max angle°", "float", -360.0, 360.0)]),
}

NODE_TYPES["paint"] = dict(
    label="Paint from photo", category=OPERATION, icon="mdi.image-filter-hdr",
    params=dict(image="", plane="Front (XZ)", x=0.0, y=0.0, width=100.0,
                height=0.0, sides="front", image2="", plane2="Side (YZ)",
                x2=0.0, y2=0.0, width2=100.0, height2=0.0, region=[]),
    schema=[("image", "Picture file", "str", None, None),
            ("plane", "Projected onto", "choice",
             ["Top (XY)", "Front (XZ)", "Side (YZ)"], None),
            ("sides", "Paint", "choice", ["front", "both"], None),
            ("x", "Lower-left, along the plane (mm)", "float", -1e6, 1e6),
            ("y", "Lower-left, up the plane (mm)", "float", -1e6, 1e6),
            ("width", "Width (mm)", "float", 0.01, 1e6),
            ("height", "Height (mm, 0 = from the picture)", "float",
             0.0, 1e6),
            ("image2", "Second picture (blended by facing)", "str",
             None, None),
            ("plane2", "Second picture's plane", "choice",
             ["Top (XY)", "Front (XZ)", "Side (YZ)"], None),
            ("x2", "Second: lower-left along (mm)", "float", -1e6, 1e6),
            ("y2", "Second: lower-left up (mm)", "float", -1e6, 1e6),
            ("width2", "Second: width (mm)", "float", 0.01, 1e6),
            ("height2", "Second: height (mm, 0 = aspect)", "float",
             0.0, 1e6),
            ("region", "Only faces inside (two corners, mm)", "rows",
             ["X", "Y", "Z"], None)])

#: this module's own types; bake.py's join the registry below
_OWN = frozenset(NODE_TYPES)
NODE_TYPES.update(bake.NODE_TYPES)
NODE_TYPES.update(pattern.NODE_TYPES)
NODE_TYPES.update(sheetmetal.NODE_TYPES)
NODE_TYPES.update(scadlang.NODE_TYPES)
NODE_TYPES.update(scadfiles.NODE_TYPES)
NODE_TYPES.update(features.NODE_TYPES)
TYPES = frozenset(NODE_TYPES)
LEAVES = frozenset({"capsule", "ellipsoid", "rounded_box"}) | bake.LEAVES
LEAVES = LEAVES | sheetmetal.LEAVES | scadlang.LEAVES | scadfiles.LEAVES
LEAVES = LEAVES | features.LEAVES
WRAPPERS = frozenset({"symmetry", "joint", "paint"}) | bake.WRAPPERS
WRAPPERS = WRAPPERS | pattern.WRAPPERS | scadlang.WRAPPERS
WRAPPERS = WRAPPERS | features.WRAPPERS

#: helper module per type, emitted in this order above the program
_ORDER = ("capsule", "ellipsoid", "rounded_box", "symmetry", "joint",
          "paint")
HELPERS = {
    "capsule": """\
module kcad_capsule(a = [0, 0, 0], b = [0, 0, 1], r = 1) {
    hull() {
        translate(a) sphere(r = r);
        translate(b) sphere(r = r);
    }
}""",
    "ellipsoid": """\
module kcad_ellipsoid(c = [0, 0, 0], r = [1, 1, 1]) {
    translate(c) scale(r) sphere(r = 1);
}""",
    "rounded_box": """\
module kcad_rounded_box(p = [0, 0, 0], size = [1, 1, 1], r = 0,
                        center = false) {
    rr = max(min(r, size[0] / 2, size[1] / 2, size[2] / 2), 0);
    translate(center ? p - size / 2 : p)
        if (rr <= 0) cube(size);
        else hull() for (i = [0, 1], j = [0, 1], k = [0, 1])
            translate([rr + i * (size[0] - 2 * rr),
                       rr + j * (size[1] - 2 * rr),
                       rr + k * (size[2] - 2 * rr)])
                sphere(r = rr);
}""",
    "symmetry": """\
module kcad_symmetry(n = [1, 0, 0], c = [0, 0, 0]) {
    children();
    translate(c) mirror(n) translate(-c) children();
}""",
    # a linear extrude turned to go down -Z (its `reverse` param)
    "extrude_reverse": """\
module kcad_extrude_reverse(height = 10, twist = 0, scale = 1,
                            center = false, slices = undef, lead = 0) {
    mirror([0, 0, 1]) translate([0, 0, -lead])
        linear_extrude(height = height + lead, twist = twist,
                       scale = scale, center = center,
                       slices = slices) children();
}""",
    # a linear extrude going both ways (its `height2`, Direction 2)
    "extrude_two": """\
module kcad_extrude_two(height = 10, height2 = 0, twist = 0, scale = 1,
                        slices = undef) {
    translate([0, 0, -height2])
        linear_extrude(height = height + height2, twist = twist,
                       scale = scale, slices = slices) children();
}""",
    # a rotate about a pivot (the rotate node's px / py / pz)
    "rotate_pivot": """\
module kcad_rotate(a = [0, 0, 0], pivot = [0, 0, 0]) {
    translate(pivot) rotate(a) translate(-pivot) children();
}""",
    "joint": """\
module kcad_joint(pivot = [0, 0, 0], a = [0, 0, 0], limits = [-180, 180]) {
    translate(pivot) rotate(a) translate(-pivot) children();
}""",
    # OpenSCAD has no textures either: the photo paints the preview's
    # faces, and this keeps the placement so the node re-imports
    "paint": """\
module kcad_paint(image = "", plane = "Front (XZ)", x = 0, y = 0,
                  width = 100, height = 0, sides = "front", image2 = "",
                  plane2 = "Side (YZ)", x2 = 0, y2 = 0, width2 = 100,
                  height2 = 0, region = []) {
    children();
}""",
    # OpenSCAD has no materials: this renders its children unchanged
    # and exists so a colour's material survives export and import
    "material": """\
module kcad_material(name = "") {
    children();
}""",
}


def register(node_types: dict, container_types: set):
    """Add the organic types to model's registry (called once, from the
    bottom of model.py). *container_types* is updated in place because
    other modules hold a reference to that very set."""
    node_types.update(NODE_TYPES)
    container_types.update(WRAPPERS)


def child_scope(node, env):
    """The variables *node*'s children see, for the node types that bind
    some (a let, an intersection_for); None for every other type."""
    if node.type in ("let", "intersection_for"):
        return scadlang.scope(node, env)
    return None


def preamble(root) -> list:
    """Source lines defining the helper modules *root*'s tree uses."""
    used = {n.type for n in root.walk() if n.type in _OWN}
    lines = []
    for t in _ORDER:
        if t in used:
            lines.extend(HELPERS[t].split("\n"))
    from .model import has_pivot
    if any(n.type == "rotate" and has_pivot(n.params)
           for n in root.walk()):
        lines.extend(HELPERS["rotate_pivot"].split("\n"))
    if any(n.type == "linear_extrude" and n.params.get("reverse")
           for n in root.walk()):
        lines.extend(HELPERS["extrude_reverse"].split("\n"))
    from .model import _two_way, cut_lead
    if any(n.type == "linear_extrude" and
           (_two_way(n.params) or
            (cut_lead(n) and not n.params.get("reverse")))
           for n in root.walk()):
        lines.extend(HELPERS["extrude_two"].split("\n"))
    from . import extrude_draft
    if extrude_draft.used(root):
        lines.extend(extrude_draft.HELPER.split("\n"))
    if any(n.type == "color" and
           str(n.params.get("material") or "Default") != "Default"
           for n in root.walk()):
        lines.extend(HELPERS["material"].split("\n"))
    from . import sketch_modify
    if sketch_modify.uses(root):
        lines.extend(sketch_modify.HELPER.split("\n"))
    from . import sketch_arc
    if sketch_arc.uses(root):
        lines.extend(sketch_arc.HELPER.split("\n"))
    from . import sketch_constraints
    if sketch_constraints.uses(root):
        lines.extend(sketch_constraints.HELPER.split("\n"))
    from . import suppress
    if suppress.uses(root):
        lines.extend(suppress.HELPER.split("\n"))
    lines.extend(bake.preamble(root))
    lines.extend(pattern.preamble(root))
    lines.extend(sheetmetal.preamble(root))
    lines.extend(features.preamble(root))
    if not lines:
        return []
    return (["// KherveCAD helper modules (organic and mesh nodes)"]
            + lines + [""])


# ---------------------------------------------------------------- codegen

def statement(node, fmt, fn) -> str:
    """The node's one OpenSCAD statement (head only, for wrappers).
    *fmt* and *fn* are model's formatter and effective-$fn helpers."""
    if node.type in bake.TYPES:
        return bake.statement(node, fmt, fn)
    if node.type in pattern.TYPES:
        return pattern.statement(node, fmt, fn)
    if node.type in sheetmetal.TYPES:
        return sheetmetal.statement(node, fmt, fn)
    if node.type in scadlang.TYPES:
        return scadlang.statement(node, fmt, fn)
    if node.type in scadfiles.TYPES:
        return scadfiles.statement(node, fmt, fn)
    if node.type in features.TYPES:
        return features.statement(node, fmt, fn)
    p = node.params
    t = node.type

    def vec(*keys):
        return "[" + ", ".join(fmt(p[k]) for k in keys) + "]"
    if t == "capsule":
        return (f"kcad_capsule(a = {vec('x1', 'y1', 'z1')}, "
                f"b = {vec('x2', 'y2', 'z2')}, r = {fmt(p['radius'])}, "
                f"$fn = {fmt(fn(p))})")
    if t == "ellipsoid":
        return (f"kcad_ellipsoid(c = {vec('x', 'y', 'z')}, "
                f"r = {vec('rx', 'ry', 'rz')}, $fn = {fmt(fn(p))})")
    if t == "rounded_box":
        return (f"kcad_rounded_box(p = {vec('x', 'y', 'z')}, "
                f"size = {vec('width', 'depth', 'height')}, "
                f"r = {fmt(p['radius'])}, "
                f"center = {fmt(bool(p.get('center', True)))}, "
                f"$fn = {fmt(fn(p))})")
    if t == "symmetry":
        return (f"kcad_symmetry(n = {vec('x', 'y', 'z')}, "
                f"c = {vec('cx', 'cy', 'cz')})")
    if t == "joint":
        return (f"kcad_joint(pivot = {vec('px', 'py', 'pz')}, "
                f"a = {vec('rx', 'ry', 'rz')}, "
                f"limits = [{fmt(p['min_angle'])}, "
                f"{fmt(p['max_angle'])}])")
    if t == "paint":
        from .model import scad_str
        return (f"kcad_paint(image = {scad_str(str(p.get('image', '')))}, "
                f"plane = {scad_str(str(p.get('plane', 'Front (XZ)')))}, "
                f"x = {fmt(p.get('x', 0.0))}, y = {fmt(p.get('y', 0.0))}, "
                f"width = {fmt(p.get('width', 100.0))}, "
                f"height = {fmt(p.get('height', 0.0))}, "
                f"sides = {scad_str(str(p.get('sides', 'front')))}"
                + (f", image2 = {scad_str(str(p.get('image2', '')))}, "
                   f"plane2 = {scad_str(str(p.get('plane2', 'Side (YZ)')))}, "
                   f"x2 = {fmt(p.get('x2', 0.0))}, y2 = {fmt(p.get('y2', 0.0))}, "
                   f"width2 = {fmt(p.get('width2', 100.0))}, "
                   f"height2 = {fmt(p.get('height2', 0.0))}"
                   if str(p.get("image2", "")).strip() else "")
                + (", region = [" + ", ".join(
                    "[" + ", ".join(fmt(v) for v in r) + "]"
                    for r in p.get("region") or []
                    if isinstance(r, list) and len(r) == 3) + "]"
                   if p.get("region") else "")
                + ")")
    raise ValueError(f"not an organic type: {t}")   # pragma: no cover


# ------------------------------------------------------------ import

def _vec3(value, default):
    from .scadparse import _num
    if not isinstance(value, list):
        if value is None:
            return list(default)
        value = [value] * 3                  # a scalar means all three
    value = list(value) + list(default[len(value):])
    return [_num(v, d) for v, d in zip(value[:3], default)]


def _segments(named, default):
    from .scadparse import _num
    try:
        return max(int(_num(named.get("$fn", default), default)), 3)
    except (TypeError, ValueError):
        return default


def _b_capsule(parser, positional, named):
    from .model import CadNode
    from .scadparse import _num
    a = _vec3(named.get("a"), (0.0, 0.0, 0.0))
    b = _vec3(named.get("b"), (0.0, 0.0, 30.0))
    return CadNode("capsule", "Capsule", dict(
        x1=a[0], y1=a[1], z1=a[2], x2=b[0], y2=b[1], z2=b[2],
        radius=_num(named.get("r", 6.0), 6.0),
        segments=_segments(named, 32)))


def _b_ellipsoid(parser, positional, named):
    from .model import CadNode
    c = _vec3(named.get("c"), (0.0, 0.0, 0.0))
    r = _vec3(named.get("r"), (15.0, 10.0, 8.0))
    return CadNode("ellipsoid", "Ellipsoid", dict(
        x=c[0], y=c[1], z=c[2], rx=r[0], ry=r[1], rz=r[2],
        segments=_segments(named, 48)))


def _b_rounded_box(parser, positional, named):
    from .model import CadNode
    from .scadparse import _num
    at = _vec3(named.get("p"), (0.0, 0.0, 0.0))
    size = _vec3(named.get("size"), (30.0, 20.0, 10.0))
    return CadNode("rounded_box", "Rounded box", dict(
        x=at[0], y=at[1], z=at[2],
        width=size[0], depth=size[1], height=size[2],
        radius=_num(named.get("r", 3.0), 3.0),
        center=_flag(parser, named.get("center", False)),
        segments=_segments(named, 32)))


def _b_symmetry(parser, positional, named):
    from .model import CadNode
    n = _vec3(named.get("n"), (1.0, 0.0, 0.0))
    c = _vec3(named.get("c"), (0.0, 0.0, 0.0))
    return CadNode("symmetry", "Symmetry", dict(
        x=n[0], y=n[1], z=n[2], cx=c[0], cy=c[1], cz=c[2]))


def _b_joint(parser, positional, named):
    from .model import CadNode
    from .scadparse import _num
    pivot = _vec3(named.get("pivot"), (0.0, 0.0, 0.0))
    a = _vec3(named.get("a"), (0.0, 0.0, 0.0))
    limits = named.get("limits")
    lo, hi = (limits + [180.0])[:2] if isinstance(limits, list) \
        else (-180.0, 180.0)
    return CadNode("joint", "Joint", dict(
        px=pivot[0], py=pivot[1], pz=pivot[2], rx=a[0], ry=a[1], rz=a[2],
        min_angle=_num(lo, -180.0), max_angle=_num(hi, 180.0)))


def _b_extrude_two(parser, positional, named):
    from .model import CadNode, NODE_TYPES
    from .scadparse import _num
    d = NODE_TYPES["linear_extrude"]["params"]
    return CadNode("linear_extrude", "Linear extrude", dict(
        height=_num(named.get("height", d["height"]), d["height"]),
        twist=_num(named.get("twist", 0.0), 0.0),
        scale=_num(named.get("scale", 1.0), 1.0), center=False,
        segments=_num(named.get("slices", 0), 0),
        height2=_num(named.get("height2", 0.0), 0.0)))


def _b_extrude_reverse(parser, positional, named):
    from .model import CadNode, NODE_TYPES
    from .scadparse import _num
    d = NODE_TYPES["linear_extrude"]["params"]
    centre = named.get("center", False)
    return CadNode("linear_extrude", "Linear extrude", dict(
        height=_num(named.get("height", d["height"]), d["height"]),
        twist=_num(named.get("twist", 0.0), 0.0),
        scale=_num(named.get("scale", 1.0), 1.0),
        center=bool(centre) and centre != "false",
        segments=_num(named.get("slices", 0), 0), reverse=True))


def _b_rotate_pivot(parser, positional, named):
    from .model import CadNode
    a = _vec3(named.get("a", positional[0] if positional else None),
              (0.0, 0.0, 0.0))
    pivot = _vec3(named.get("pivot", positional[1] if len(positional) > 1
                            else None), (0.0, 0.0, 0.0))
    return CadNode("rotate", "Rotate", dict(
        x=a[0], y=a[1], z=a[2], px=pivot[0], py=pivot[1], pz=pivot[2]))


def _b_paint(parser, positional, named):
    from . import paint as paint_mod
    from .model import CadNode
    from .scadparse import _num
    plane = str(named.get("plane", DEFAULT_PAINT_PLANE))
    if plane not in paint_mod.PLANES:
        plane = DEFAULT_PAINT_PLANE
    sides = str(named.get("sides", "front"))
    plane2 = str(named.get("plane2", "Side (YZ)"))
    if plane2 not in paint_mod.PLANES:
        plane2 = "Side (YZ)"
    return CadNode("paint", "Paint", dict(
        image=str(named.get("image", positional[0] if positional else "")),
        plane=plane, x=_num(named.get("x", 0.0)), y=_num(named.get("y", 0.0)),
        width=_num(named.get("width", 100.0), 100.0),
        height=_num(named.get("height", 0.0)),
        sides=sides if sides in paint_mod.SIDES else "front",
        image2=str(named.get("image2", "")), plane2=plane2,
        x2=_num(named.get("x2", 0.0)), y2=_num(named.get("y2", 0.0)),
        width2=_num(named.get("width2", 100.0), 100.0),
        height2=_num(named.get("height2", 0.0)),
        region=[[_num(v) for v in row] for row in named.get("region", [])
                if isinstance(row, list) and len(row) == 3]
        if isinstance(named.get("region"), list) else []))


DEFAULT_PAINT_PLANE = "Front (XZ)"

#: parser builders, merged into scadparse._BUILDERS
BUILDERS = {
    "kcad_paint": _b_paint,
    "kcad_capsule": _b_capsule, "kcad_ellipsoid": _b_ellipsoid,
    "kcad_rounded_box": _b_rounded_box, "kcad_symmetry": _b_symmetry,
    "kcad_joint": _b_joint,
    "kcad_rotate": _b_rotate_pivot,
    "kcad_extrude_reverse": _b_extrude_reverse,
    "kcad_extrude_two": _b_extrude_two,
}
from . import extrude_draft as _extrude_draft  # noqa: E402
BUILDERS["kcad_drafted_extrude"] = _extrude_draft.build
BUILDERS.update(bake.BUILDERS)
BUILDERS.update(pattern.BUILDERS)
BUILDERS.update(sheetmetal.BUILDERS)
BUILDERS.update(scadlang.BUILDERS)
BUILDERS.update(scadfiles.BUILDERS)
BUILDERS.update(features.BUILDERS)


def _b_material(parser, positional, named):
    """kcad_material("Metal") color(...) { ... } parses as a colour
    wrapper around the colour node; fold_material merges the two."""
    from .model import MATERIALS, CadNode
    name = str(named.get("name", positional[0] if positional
                         else "Default"))
    if name not in MATERIALS:
        parser.warn(f"unknown material {name!r} — kept as Default")
        name = "Default"
    node = CadNode("color", "Color", dict(color="#c8c8c8", alpha=1.0,
                                          material=name))
    node._kcad_material = True        # this parse only; not persisted
    return node


BUILDERS["kcad_material"] = _b_material


def fold_material(node):
    """Fold a parsed kcad_material wrapper into the colour node it
    holds (scadparse._fold_container calls this first). Only the
    wrapper the builder made is folded, so genuinely nested colours
    stay two nodes."""
    if not getattr(node, "_kcad_material", False):
        return None
    if len(node.children) == 1 and node.children[0].type == "color":
        child = node.children[0]
        child.params["material"] = node.params.get("material", "Default")
        node.remove(child)
        child.visible = node.visible and child.visible
        return child
    if len(node.children) == 1 and \
            node.children[0].type in ("component", "reference") and \
            str(node.children[0].params.get("color", "")).strip():
        # `kcad_material("Metal") color(c) Part();` — the colour was
        # already folded onto the Object (innermost first); take it back
        # onto this wrapper, or the Object's own colour hides the
        # material and a steel part imports flat grey
        p = node.children[0].params
        node.params["color"], p["color"] = p["color"], ""
        node.params["alpha"], p["alpha"] = p.get("alpha", 1.0), 1.0
        return node             # final: no further colour folding
    return None


# -------------------------------------------------------- validation

def check(node, env):
    """An error message for a broken organic node, else None."""
    from . import expr
    if node.type in bake.TYPES:
        return bake.check(node, env)
    if node.type in pattern.TYPES:
        return pattern.check(node, env)
    if node.type in sheetmetal.TYPES:
        return sheetmetal.check(node, env)
    if node.type in scadlang.TYPES:
        return scadlang.check(node, env)
    if node.type in scadfiles.TYPES:
        return scadfiles.check(node, env)
    if node.type in features.TYPES:
        return features.check(node, env)
    p = node.params
    if node.type == "paint":
        from . import paint as paint_mod
        image = str(p.get("image", "")).strip()
        if not image:
            return "paint: choose a picture file"
        if not os.path.isfile(image):
            return f"paint: picture not found: {image}"
        if paint_mod.load(image) is None:
            return f"paint: cannot read {os.path.basename(image)}"
        if str(p.get("plane", "")) not in paint_mod.PLANES:
            return "paint: the plane must be Top (XY), Front (XZ) or Side (YZ)"
        region = p.get("region") or []
        if region and (len(region) != 2 or any(
                not isinstance(r, list) or len(r) != 3 for r in region)):
            return "paint: 'region' is two corners [x, y, z], or empty"
        image2 = str(p.get("image2", "")).strip()
        if image2 and not os.path.isfile(image2):
            return f"paint: second picture not found: {image2}"
        if image2 and paint_mod.load(image2) is None:
            return f"paint: cannot read {os.path.basename(image2)}"
        return None

    def val(key, default=0.0):
        try:
            return float(expr.resolve(p.get(key, default), env, default))
        except Exception:
            return default
    if node.type == "symmetry":
        if all(abs(val(k)) < 1e-12 for k in ("x", "y", "z")):
            return "the mirror plane's normal is zero — set x, y or z"
    elif node.type == "joint":
        lo, hi = val("min_angle", -180.0), val("max_angle", 180.0)
        if lo > hi:
            return f"min angle {lo:g}° is above max angle {hi:g}°"
        for key in ("rx", "ry", "rz"):
            angle = val(key)
            if not lo - 1e-9 <= angle <= hi + 1e-9:
                return (f"{key} = {angle:g}° is past the joint's limits "
                        f"({lo:g}° to {hi:g}°)")
    return None


# ------------------------------------------------------ tessellation

def _ball(radius, segments):
    """The distinct vertices of a built-in sphere at the origin."""
    from . import mesh
    tris = mesh.sphere_mesh(dict(x=0.0, y=0.0, z=0.0, radius=radius,
                                 segments=segments))
    return list({v for tri in tris for v in tri})


@functools.lru_cache(maxsize=128)
def _capsule_along_z(radius, length, segments):
    from . import geom3d
    ball = _ball(radius, segments)
    pts = list(ball) + [(x, y, z + length) for x, y, z in ball]
    return tuple(geom3d.convex_hull(pts))


def _z_to(d, length):
    """A rotation matrix taking +Z onto the direction *d*."""
    from . import mesh
    if length < 1e-12:
        return mesh.mat_identity()
    ux, uy, uz = (c / length for c in d)
    tilt = math.degrees(math.acos(max(-1.0, min(1.0, uz))))
    turn = math.degrees(math.atan2(uy, ux))
    return mesh.mat_mul(mesh.mat_rotate(0.0, 0.0, turn),
                        mesh.mat_rotate(0.0, tilt, 0.0))


def tess(node, env, color, sel, selected):
    """The built-in tessellation of an organic node, as mesh._tess
    returns it: a list of (triangle, colour, selected)."""
    from . import geom3d, mesh
    if node.type in bake.TYPES:
        return bake.tess(node, env, color, sel, selected)
    if node.type in pattern.TYPES:
        return pattern.tess(node, env, color, sel, selected)
    if node.type in sheetmetal.TYPES:
        return sheetmetal.tess(node, env, color, sel, selected)
    if node.type in scadlang.TYPES:
        return scadlang.tess(node, env, color, sel, selected)
    if node.type in scadfiles.TYPES:
        return scadfiles.tess(node, env, color, sel, selected)
    if node.type in features.TYPES:
        return features.tess(node, env, color, sel, selected)
    t = node.type
    p = mesh.rp(node, env)
    if t in WRAPPERS:
        # Mirror (2026-11-13, the user: original and copy could not be
        # told apart): the Mirror's row lights its COPY only, the
        # original's row the original only — the copy is lit when the
        # Mirror or something above it is selected, never because what
        # it copies is
        mirror_sel = (t == "symmetry" and node.id in sel
                      and not mesh.WHOLE)      # (a mass wants it all)
        kids = mesh._children_mesh(node, env, color, sel,
                                   False if mirror_sel else selected)
        if t == "paint":
            from . import paint as paint_mod
            raw = node.params
            pictures = [(paint_mod.load(str(raw.get("image", ""))),
                         str(raw.get("plane", DEFAULT_PAINT_PLANE)),
                         p.get("x", 0.0), p.get("y", 0.0),
                         p.get("width", 100.0), p.get("height", 0.0))]
            if str(raw.get("image2", "")).strip():
                pictures.append((paint_mod.load(str(raw.get("image2", ""))),
                                 str(raw.get("plane2", "Side (YZ)")),
                                 p.get("x2", 0.0), p.get("y2", 0.0),
                                 p.get("width2", 100.0),
                                 p.get("height2", 0.0)))
            region = [[mesh.rv(v, env) for v in row]
                      for row in raw.get("region") or []
                      if isinstance(row, list) and len(row) == 3]
            return paint_mod.paint_many(kids, pictures,
                                        str(raw.get("sides", "front")),
                                        region if len(region) == 2 else None)
        if t == "joint":
            px, py, pz = p["px"], p["py"], p["pz"]
            m = mesh.mat_mul(mesh.mat_translate(px, py, pz),
                             mesh.mat_mul(mesh.mat_rotate(p["rx"], p["ry"],
                                                          p["rz"]),
                                          mesh.mat_translate(-px, -py,
                                                             -pz)))
            return mesh._transform_colored(m, kids)
        if all(abs(p[k]) < 1e-12 for k in ("x", "y", "z")):
            return kids
        cx, cy, cz = p["cx"], p["cy"], p["cz"]
        m = mesh.mat_mul(mesh.mat_translate(cx, cy, cz),
                         mesh.mat_mul(mesh.mat_mirror(p["x"], p["y"],
                                                      p["z"]),
                                      mesh.mat_translate(-cx, -cy, -cz)))
        # mirroring turns faces inside out; _transform_colored
        # reverses their winding, so the copy stays outward
        return kids + mesh._transform_colored(
            m, [(tri, c, selected) for tri, c, _s in kids])
    n = max(mesh._cap(p["segments"]), 4)
    if t == "ellipsoid":
        unit = mesh.sphere_mesh(dict(x=0.0, y=0.0, z=0.0, radius=1.0,
                                     segments=n))
        cx, cy, cz = p["x"], p["y"], p["z"]
        rx, ry, rz = abs(p["rx"]), abs(p["ry"]), abs(p["rz"])
        tris = [tuple((cx + rx * v[0], cy + ry * v[1], cz + rz * v[2])
                      for v in tri) for tri in unit]
        return mesh._emit(tris, color, selected)
    if t == "capsule":
        r = p["radius"]
        if r <= 0:
            return []
        a = (p["x1"], p["y1"], p["z1"])
        d = tuple(p[f"{k}2"] - p[f"{k}1"] for k in "xyz")
        length = math.sqrt(sum(c * c for c in d))
        # the hull is built once per (radius, length, segments) along +Z and
        # turned into place: a connecting rod moved by a slider re-hulled
        # two spheres on every tick
        local = _capsule_along_z(r, round(length, 9), n)
        m = mesh.mat_mul(mesh.mat_translate(*a), _z_to(d, length))
        return mesh._emit(mesh.transform_mesh(m, local), color, selected)
    if t == "rounded_box":
        w, d, h = abs(p["width"]), abs(p["depth"]), abs(p["height"])
        x0, y0, z0 = p["x"], p["y"], p["z"]
        if p.get("center", True):
            x0, y0, z0 = x0 - w / 2, y0 - d / 2, z0 - h / 2
        r = max(min(p["radius"], w / 2, d / 2, h / 2), 0.0)
        if r <= 1e-9:
            return mesh._emit(mesh.cube_mesh(dict(
                x=x0, y=y0, z=z0, width=w, depth=d, height=h,
                center=False)), color, selected)
        ball = _ball(r, n)
        pts = []
        for cx in (x0 + r, x0 + w - r):
            for cy in (y0 + r, y0 + d - r):
                for cz in (z0 + r, z0 + h - r):
                    pts.extend((cx + x, cy + y, cz + z) for x, y, z in ball)
        return mesh._emit(geom3d.convex_hull(pts), color, selected)
    return []                                     # pragma: no cover


def _flag(parser, value, default=False):
    from .scadparse import flag
    return flag(parser, value, default)
