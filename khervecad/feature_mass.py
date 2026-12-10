# KherveCAD — a parametric CAD GUI on OpenSCAD.
# Copyright (C) 2026 the KherveCAD authors. GPL-3.0-or-later; see LICENSE.
"""Mass by feature: what every boss, cut, chamfer and fillet weighs.

A competition wheel (25-WC-31) came out 50.6 g light on a 2 g tolerance
and nobody could say why — until each feature was weighed by hand: the
hub chamfers removed 39.4 g and the spoke chamfers 10.4 g. Had that
table been on screen BEFORE the answer, the two chamfer rows would have
been the first things checked against the drawing.

The table is made by leaving one feature out at a time (never by
rolling the history, so it works on any tree — a sketch-and-extrude
part or a plain OpenSCAD difference): the part is measured whole, then
again without the feature, and the difference is what the feature adds
or removes. A feature that reshapes what it holds (a fillet, a shell, a
draft) is switched off instead of hidden, so its row is the material
the rounding itself took.

Nothing in the document changes: the switch is put back before the
function returns, no signal is sent and no undo step is made.
"""

from . import suppress

#: wrappers that reshape what they hold: left out by switching them OFF
#: (their contents pass through), where anything else is hidden
MODIFIERS = {"fillet", "bevel", "full_round", "shell", "draft", "push_pull",
             "bisect", "offset", "dome", "wrap", "bend", "twist", "taper",
             "lattice", "sculpt", "displace", "point_deform", "curve_deform",
             "subdivide", "decimate", "remesh", "resize"}
#: never a feature
_SKIP = {"variables", "assign", "masters", "scad_use", "ref_plane",
         "ref_axis", "ref_point", "echo", "assert", "curve"}
#: groups whose FIRST child is the body the others work on
_BODY_FIRST = {"difference", "intersection"}
#: a feature kept whole (its insides are plumbing, not features)
_WHOLE = ("hole_wizard", "fill_pattern", "sketch_pattern")

#: wrappers that only place or paint what they hold
_PLACING = {"translate", "rotate", "scale", "mirror", "color", "multmatrix",
            "union", "render"}

MAX_FEATURES = 60
#: a change under this many mm3 is no feature (rounding of the mesher)
NOISE = 1e-3


def _alive(node):
    return (node.visible and node.type not in _SKIP
            and node.params.get("modifier") != "%"
            and not suppress.is_off(node))


def _kids(node):
    return [c for c in node.children if _alive(c)]


def _label(chain):
    """The name a person gave, looking down the single-child chain."""
    from .model import name_tag
    for n in chain:
        tag = name_tag(n.name)
        if tag:
            return tag
    for n in chain:
        if n.type not in _PLACING:
            return n.name
    return chain[0].name


def candidates(nodes, limit=MAX_FEATURES):
    """[(node, how, label, depth, parent index)] — the features to leave
    out one at a time, breadth first so the big ones come before the
    cap. *how* is "hide" or "off"."""
    out = []
    queue = [(n, 0, None, False) for n in nodes if _alive(n)]
    while queue and len(out) < limit:
        node, depth, parent, body = queue.pop(0)
        chain = [node]
        inner = node
        while True:
            if inner.type in MODIFIERS or any(
                    inner.params.get(k) for k in _WHOLE):
                break
            kids = _kids(inner)
            if len(kids) != 1 or inner.type in _BODY_FIRST:
                break
            inner = kids[0]
            chain.append(inner)
        index = parent
        if not body:
            how = "off" if inner.type in MODIFIERS and inner is node \
                else "hide"
            out.append((node, how, _label(chain), depth, parent))
            index = len(out) - 1
        if any(inner.params.get(k) for k in _WHOLE):
            continue
        kids = _kids(inner)
        if inner.type in MODIFIERS and inner is not node:
            # a rounding inside a moved / coloured chain: its own row
            queue.append((inner, depth + 1, index, False))
            continue
        if inner.type in MODIFIERS:
            for k in kids:
                queue.append((k, depth + 1, index, len(kids) == 1))
            continue
        if len(kids) < 2 and inner.type not in _BODY_FIRST:
            continue
        for i, k in enumerate(kids):
            first = inner.type in _BODY_FIRST and i == 0
            queue.append((k, depth + 1, index, first))
    return out


class _Without:
    """Leave one node out for the length of a ``with``."""

    def __init__(self, node, how):
        self.node, self.how = node, how

    def __enter__(self):
        n = self.node
        if self.how == "off":
            self.old = n.params.get(suppress.KEY, None)
            n.params[suppress.KEY] = True
        else:
            self.old = n.visible
            n.visible = False

    def __exit__(self, *exc):
        n = self.node
        if self.how == "off":
            if self.old is None:
                n.params.pop(suppress.KEY, None)
            else:
                n.params[suppress.KEY] = self.old
        else:
            n.visible = self.old
        return False


def table(nodes, volume, limit=MAX_FEATURES):
    """Rows for the features under *nodes*. *volume()* measures the part
    as it stands (mm3, or any unit — the rows are in the same one).
    Returns (total, rows); a row is {node, label, how, depth, parent,
    volume, share} with volume > 0 for material added, < 0 for material
    removed, sorted largest effect first."""
    total = float(volume())
    rows = []
    cands = candidates(nodes, limit)
    for node, how, label, depth, parent in cands:
        with _Without(node, how):
            try:
                without = float(volume())
            except Exception:
                continue
        delta = total - without
        if abs(delta) <= NOISE:
            continue
        if abs(without) <= NOISE and len(cands) > 1:
            continue             # the whole part: not a feature of it
        rows.append({"node": node, "label": label, "how": how,
                     "depth": depth,
                     "parent": cands[parent][0] if parent is not None
                     else None,
                     "volume": delta,
                     "share": delta / total if total else 0.0})
    rows.sort(key=lambda r: -abs(r["volume"]))
    return total, rows


# ----------------------------------------------------------- the window's
def scope_nodes(window, nodes=None):
    if nodes:
        return list(nodes)
    root = window._render_scope()[0]
    return [n for n in root.children if _alive(n)]


def measure(window, nodes=None, fn=None, limit=MAX_FEATURES):
    """(total volume, rows, approximate) of the scope or of *nodes*, in
    document units cubed. *fn* is the segment count the comparison is
    made at (the same for every row, so facets cancel in a row)."""
    from . import analysis, mesh
    nodes = scope_nodes(window, nodes)
    root = window._render_scope()[0]
    iso = root if root is not window.model.root else None
    ids = {n.id for n in nodes}
    fn = int(fn or max(96, window.model.effective_fn() or 0))

    def volume():
        with window._isolated_frame(iso):
            tris = mesh.selected_world_tris(root, ids, fn=fn)
        if not tris:
            return 0.0
        return analysis.mass_properties(analysis.united(tris))["volume"]
    total, rows = table(nodes, volume, limit)
    approx = any(mesh.approximates(n) for n in nodes)
    return total, rows, approx


def density_of(window, density=None):
    """kg/m3: the one given, else the document material's, else None."""
    if density:
        return float(density)
    from . import analysis, massbar
    material = massbar.material_of(window.model)
    if not material or material == analysis.UNDEFINED:
        return None
    return analysis.MATERIALS.get(material)


def report(window, nodes=None, density=None, tolerance_g=None, fn=None,
           limit=MAX_FEATURES):
    """The table as plain data (the MCP answer and the window's rows)."""
    from . import units
    unit = window.model.unit
    total, rows, approx = measure(window, nodes, fn, limit)
    rho = density_of(window, density)

    def grams(v):
        return None if rho is None else units.mm(v, unit, 3) * rho / 1e6
    out = []
    for r in rows:
        g = grams(r["volume"])
        row = {"node_id": r["node"].id, "feature": r["label"],
               "type": r["node"].type, "depth": r["depth"],
               "parent_id": r["parent"].id if r["parent"] else None,
               "effect": "adds" if r["volume"] > 0 else "removes",
               "volume_mm3": round(units.mm(r["volume"], unit, 3), 2),
               "percent": round(r["share"] * 100, 2)}
        if g is not None:
            row["mass_g"] = round(g, 3)
            if tolerance_g:
                row["times_tolerance"] = round(abs(g) / tolerance_g, 1)
        out.append(row)
    result = {"total_volume_mm3": round(units.mm(total, unit, 3), 2),
              "features": out, "approximate": approx,
              "density_kg_m3": rho}
    if rho is not None:
        result["total_mass_g"] = round(grams(total), 3)
    if tolerance_g and rho is not None:
        risky = [r["feature"] for r in out
                 if abs(r["mass_g"]) > tolerance_g]
        result["check_first"] = risky
        result["note"] = (
            f"{len(risky)} feature(s) each weigh more than the "
            f"±{tolerance_g:g} g tolerance: a misread size on any of them "
            "loses the answer. Check each against the drawing — its "
            "size, where it sits and how many — before giving the mass.")
    if approx:
        result["warning"] = ("The preview only approximates this part "
                             "(an uncut boolean or a rounding it cannot "
                             "show): the rows are a guide, not exact.")
    return result
