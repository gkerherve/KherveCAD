"""The tree's History view and its fixed folders (2026-10-21, the user
asked for SolidWorks' FeatureManager feel without losing their own tree).

Two ways of drawing the SAME nodes — nothing in the document changes:

- **Structure** (default): the tree as built, each operation holding
  what it acts on (the OpenSCAD program's own shape).
- **History**: SolidWorks' feature list — features in the order they were
  made, numbered by kind ("Extrude 1", "Cut 2"), the 2D shapes a feature
  uses tucked under it like SolidWorks' sketch under its extrude, and
  the user's Groups kept as FOLDERS of their features. A rolled-back
  container shows the rollback bar where its active features end.

History starts with the fixed rows SolidWorks has (Structure shows them
too unless tree/planes is off): **Material** (click to set it on every
part in view), **Front / Top / Right Plane** — each its own row: a
double-click turns the 3D view to it and opens a sketch there, a click
while the Mirror window asks for a plane uses it — and **Origin** (a
click shows / hides the origin axes).

Rows carry the node id, so selection, Properties, the right-click menu
and renaming work as in Structure; only drag and drop is off in History.

Copyright (C) 2026 Gwilherm Kerherve

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.
"""

from . import language

SETTING = "tree/history"
#: role of a fixed row: "origin", "plane:<view2d plane>", "material"
ROLE_FIXED = 0x0100 + 21
#: role holding the text a History row shows (a rename edits the name)
ROLE_SHOWN = 0x0100 + 22

#: (label, view2d plane) — SolidWorks' names and its order
PLANES = [("Front Plane", "Front (XZ)"), ("Top Plane", "Top (XY)"),
          ("Right Plane", "Side (YZ)")]

#: short feature names by node type (anything else: its type label)
FEATURE = {
    "linear_extrude": "Extrude", "rotate_extrude": "Revolve",
    "difference": "Cut", "intersection": "Intersect", "hull": "Hull",
    "minkowski": "Round", "fillet": "Fillet", "bevel": "Bevel",
    "shell": "Shell", "translate": "Move", "rotate": "Rotate",
    "scale": "Scale", "mirror": "Mirror", "pattern": "Pattern",
    "for_loop": "Repeat", "color": "Appearance", "sweep": "Sweep",
    "loft": "Loft", "section_loft": "Loft", "offset": "Offset",
    "push_pull": "Push-pull", "cube": "Box", "sphere": "Sphere",
    "cylinder": "Cylinder",
}
#: shown as folders holding their features
FOLDERS = ("union", "variables")


def enabled():
    try:
        from PyQt5.QtCore import QSettings
        # History by default: SolidWorks' FeatureManager (2026-12-13)
        return QSettings("Kherve", "KherveCAD").value(SETTING, True,
                                                      type=bool)
    except Exception:                          # pragma: no cover
        return False


def planes_shown():
    """Origin / planes / Material over the Structure tree too (on by
    default; the test setup turns it off — older tests read row 0)."""
    try:
        from PyQt5.QtCore import QSettings
        return QSettings("Kherve", "KherveCAD").value(
            "tree/planes", True, type=bool)
    except Exception:                          # pragma: no cover
        return True


def set_enabled(on):
    from PyQt5.QtCore import QSettings
    QSettings("Kherve", "KherveCAD").setValue(SETTING, bool(on))


# ----------------------------------------------------------- fixed rows
def build_fixed(tree):
    """Origin (with the three planes) and Material, at the top."""
    from PyQt5.QtCore import Qt
    from PyQt5.QtWidgets import QTreeWidgetItem
    from . import icons

    def row(parent, text, glyph, role, tip):
        item = QTreeWidgetItem(parent)
        item.setText(0, language.tr(text))
        item.setIcon(0, icons.icon(glyph, "#2f5f99"))
        key = FIXED_ICONS.get(role.split(":")[0])
        if key:
            from . import icons_cad
            painted = icons_cad.icon(key, "SolidWorks")
            if painted is not None:
                item.setIcon(0, painted)
        item.setData(0, ROLE_FIXED, role)
        item.setToolTip(0, language.tr(tip))
        item.setFlags((item.flags() | Qt.ItemIsSelectable)
                      & ~(Qt.ItemIsEditable | Qt.ItemIsDragEnabled
                          | Qt.ItemIsDropEnabled | Qt.ItemIsUserCheckable))
        return item
    # SolidWorks' order, each plane a row of its own (2026-11-13, the
    # user: the planes folded under Origin could not be clicked for a
    # Mirror's plane): Material, Front / Top / Right Plane, Origin
    root = tree.invisibleRootItem()
    if getattr(tree, "history", False):
        # SolidWorks' FeatureManager starts with the part's name
        part = row(root, part_name(tree), "mdi.cube-outline", "part",
                   "The part this history builds")
        font = part.font(0)
        font.setBold(True)
        part.setFont(0, font)
        # SolidWorks' three folders under the part's name (2026-12-13,
        # the user): History, Sensors, Annotations — named, empty for now
        for label, glyph, role, tip in (
                ("History", "mdi.history", "history",
                 "The features in the order they were made: the rows "
                 "below"),
                ("Sensors", "mdi.gauge", "sensors",
                 "Sensors watch a value (mass, a dimension) — none yet"),
                ("Annotations", "mdi.alpha-a-box-outline", "annotations",
                 "Notes and dimensions shown on the part — none yet")):
            row(root, label, glyph, role, tip)
    text = language.tr("Material <{m}>").format(m=material_text(tree))
    mat = row(root, "Material", "mdi.texture-box", "material",
              "Right-click to set the material of every part in view")
    mat.setText(0, text)
    for label, plane in PLANES:
        row(root, label, "mdi.square-outline", "plane:" + plane,
            "Select it and click Sketch, or double-click, to sketch on "
            "this plane; while Mirror asks for a plane, a click uses it")
    row(root, "Origin", "mdi.axis-arrow", "origin",
        "The origin: a click shows or hides its axes in 3D")


def part_name(tree):
    """The Object open in the Part tab, else the document's file name."""
    import os
    active = getattr(tree, "_active", None)
    node = active() if callable(active) else None
    if node is not None and node.name:
        return node.name
    try:
        path = getattr(tree.window(), "_path", None)
    except Exception:
        path = None
    if path:
        return os.path.splitext(os.path.basename(path))[0]
    return language.tr("Part")


def _parts(tree):
    return [n for n in tree._top_nodes() if n.type != "variables"
            and n.type != "assign" and n.type != "scad_use"]


def material_text(tree):
    from . import analysis, massbar
    chosen = tree.model.root.params.get(massbar.KEY)
    if chosen in analysis.MATERIALS:
        return language.tr(chosen)
    found = set()
    for n in _parts(tree):
        found.add(n.params.get("material") if n.type == "color"
                  else None)
    if len(found) == 1:
        m = next(iter(found))
        if m and m != "Default":
            return language.tr(m)
    return language.tr("not specified") if found <= {None, "Default"} \
        else language.tr("mixed")


def fixed_menu(tree, item, pos):
    """Right-click on a fixed row. True when it handled the click."""
    role = item.data(0, ROLE_FIXED) if item is not None else None
    if not role:
        return False
    from PyQt5.QtWidgets import QMenu
    menu = QMenu(tree)
    if role == "material":
        from . import massbar
        from .model import MATERIALS
        massbar.fill_menu(menu, massbar.material_of(tree.model),
                          lambda m: set_physical(tree, m))
        menu.addSeparator()
        looks = menu.addMenu(language.tr("Appearance only"))
        for m in MATERIALS:
            looks.addAction(language.tr(m),
                            lambda _=False, m=m: set_material(tree, m))
    elif role.startswith("plane:"):
        menu.addAction(language.tr("Sketch on this plane"),
                       lambda: sketch_on(tree, role[6:]))
    elif role == "origin":
        view = getattr(tree.window(), "view3d", None)
        if view is None:
            return True
        act = menu.addAction(language.tr("Show origin axes in 3D"))
        act.setCheckable(True)
        act.setChecked(bool(_origin_on(view)))
        act.toggled.connect(lambda on: _axes(tree, on))
    else:
        return True
    menu.exec_(tree.viewport().mapToGlobal(pos))
    return True


def set_physical(tree, material):
    """What the part IS made of: its mass, and the look that goes with
    it (its colour kept). Undefined leaves the look alone."""
    from . import analysis, massbar
    root = tree.model.root
    if material in analysis.MATERIALS:
        root.params[massbar.KEY] = material
    else:
        root.params.pop(massbar.KEY, None)
    tree.model.node_changed.emit(root)
    look = analysis.appearance_of(material)
    if look:
        set_material(tree, look)
    else:
        tree.rebuild()


def set_material(tree, material):
    """Every part in view takes *material* (its colour kept)."""
    parts = _parts(tree)
    if not parts:
        return
    keep = [(n, n.params.get("color", "#c8c8c8"),
             n.params.get("alpha", 1.0)) for n in parts]
    for node, colour, alpha in keep:
        tree.model.set_color([node], colour or "#c8c8c8", alpha,
                             material=material)
    tree.rebuild()                    # the Material row reads it again


def double_clicked(tree, item):
    role = item.data(0, ROLE_FIXED) if item is not None else None
    if not role:
        return False
    if role.startswith("plane:"):
        sketch_on(tree, role[6:])
    return True


def sketch_on(tree, plane):
    """Sketch on a main plane: the 3D view turns square on to it and the
    sketch opens there, as Sketch Mode does (the user: the Origin rows
    "did nothing" — switching the hidden 2D view's plane showed nothing
    in the SolidWorks layout)."""
    win = tree.window()
    tree.plane_picked.emit(plane)
    try:
        from . import normal_to
        normal_to.turn_to(win, plane)
    except Exception:
        pass


def _axes(tree, on):
    view = getattr(tree.window(), "view3d", None)
    if view is not None:
        if getattr(view, "corner_triad", False):
            view.origin_shown = bool(on)     # SolidWorks: the origin
        else:
            view.set_axes(on)
        view.update()


def _origin_on(view):
    return view.origin_shown if getattr(view, "corner_triad", False) \
        else view.axes


def clicked(tree, item):
    """A single click on a fixed row: Origin shows / hides the origin
    axes in 3D, Material opens its list, a plane says what it does."""
    role = item.data(0, ROLE_FIXED) if item is not None else None
    if not role:
        return False
    win = tree.window()
    if role == "origin" and getattr(win, "_deform_state", None):
        from . import curve_deform_panel      # Deform: the point
        if curve_deform_panel.origin_row(win):
            return True
    if role == "origin" and getattr(win, "_plane_tool", None):
        from . import plane_tool              # the origin as a point
        plane_tool.origin_row(win)
        return True
    if role == "origin":
        view = getattr(win, "view3d", None)
        if view is not None:
            _axes(tree, not _origin_on(view))
            if hasattr(win, "statusBar"):
                win.statusBar().showMessage(language.tr(
                    "Origin axes shown in 3D" if _origin_on(view) else
                    "Origin axes hidden"), 3000)
    elif role == "material":
        fixed_menu(tree, item, tree.visualItemRect(item).bottomLeft())
    elif role.startswith("plane:") and getattr(win, "_plane_tool", None):
        from . import plane_tool              # a Plane window's reference
        plane_tool.plane_row(win, role[6:])
    elif role.startswith("plane:") and getattr(win, "_pattern_state",
                                               None):
        from . import pattern_feature          # the Pattern window's axis
        pattern_feature.plane_row(win, role[6:])
    elif role.startswith("plane:") and getattr(win, "_mirror_state",
                                               None):
        from . import mirror_feature          # the Mirror window's plane
        mirror_feature.plane_row(win, role[6:])
    elif role.startswith("plane:") and _new_plane_sketch(win, role[6:]):
        pass                       # a sketch was open: a new one there
    elif role.startswith("plane:") and hasattr(win, "statusBar"):
        win.statusBar().showMessage(language.tr(
            "Click Sketch (or double-click) to sketch on this plane"),
            4000)
    return True


def _new_plane_sketch(win, plane):
    """A plane row clicked while a sketch is open: leave that sketch and
    open a NEW one on the plane, in the 2D sketch (2026-12-11, the
    user's snow globe: Sketch Mode with the revolve still selected
    reopened the revolve's sketch, the Top Plane click did nothing and
    the next Sketch press closed it — the new sketch never came)."""
    from . import sketch_mode
    if not sketch_mode.active(win) or not (
            sketch_mode.sketching(win) or sketch_mode._in_3d(win)):
        return False
    from . import normal_to
    from PyQt5.QtCore import QTimer
    if sketch_mode._in_3d(win):
        win._sketch3d_tool.finish()
    else:
        sketch_mode.finish(win)
    # after finish()'s own turn back (a 0 ms timer)
    QTimer.singleShot(0, lambda: QTimer.singleShot(
        0, lambda: normal_to.turn_to(win, plane)))
    return True


# --------------------------------------------------------------- history
#: names a feature is given by the tool that made it: not shown again
#: beside "Boss-Extrude 2"
_AUTO_NAMES = {"Extrude regions", "Extruded Boss/Base", "Extruded Cut",
               "Revolved Cut", "Revolved Boss/Base", "Revolve", "Mirror",
               "Symmetry", "Circular Pattern", "Linear Pattern",
               "Linear Pattern (Direction 2)"}


def build_history(tree, selected):
    """SolidWorks' feature list: one row a feature, in the order they
    were made, its sketch under it; the user's Groups as folders
    (feature_list.py says what gets no row)."""
    from . import feature_list
    feature_list.stamp(tree.model)
    # a revolve's construction centre line is in its sketch, not a
    # sketch of its own
    tree._axis_lines = {}
    for n in tree._top_nodes():
        for r in n.walk():
            if r.type == "rotate_extrude":
                line = feature_list.axis_line(r)
                if line is not None:
                    tree._axis_lines[r.id] = line
    tree._claimed = {l.id for l in tree._axis_lines.values()}
    counts = {}
    _each(tree, feature_list.ordered(tree._top_nodes()),
          tree.invisibleRootItem(), selected, counts)
    _rollback_bar(tree)


def _each(tree, nodes, parent_item, selected, counts):
    """Rows for *nodes*; an origin's point and two centerlines under ONE
    "Origin n" folder row, as in Structure."""
    from . import sketch_tools2
    for entry in sketch_tools2.tree_rows(nodes):
        if isinstance(entry, tuple):
            tree._origin_folder(
                entry, parent_item, selected,
                build=lambda m, item: _row(tree, m, item, selected, m.name))
        else:
            _features(tree, entry, parent_item, selected, counts)


def _is_2d(node):
    from .model import SHAPE_2D
    return node.category == SHAPE_2D


def _label(node, counts):
    import re
    from .model import NODE_TYPES
    from .interface_names import tree_base
    base = tree_base(node.type) or FEATURE.get(node.type) or language.tr(
        NODE_TYPES[node.type]["label"])
    if node.type == "symmetry":
        base = "Mirror"                # SolidWorks' name for the feature
    if node.type == "fillet" and node.params.get("kind") == "chamfer":
        base = "Chamfer"
    if node.type == "pattern" and isinstance(node.params.get(
            "pattern_feature"), dict):
        base = "CirPattern" if node.params.get("kind") == "polar" \
            else "LPattern"
    if node.type in ("linear_extrude", "rotate_extrude"):
        # SolidWorks calls an extrude that cuts Cut-Extrude (every cut
        # read "Boss-Extrude 2 (Extruded Cut)")
        from . import extrude_panel
        if extrude_panel.is_cut(node):
            base = {"Boss-Extrude": "Cut-Extrude",
                    "Revolve": "Cut-Revolve"}.get(base, base)
    from . import rib_feature
    if rib_feature.is_rib(node):
        base = "Rib"                   # SolidWorks' Rib1, not a boss
    counts[base] = counts.get(base, 0) + 1
    shown = "%s %d" % (language.tr(base), counts[base])
    if base == "Rib" and re.fullmatch(r"Rib\d+", node.name or ""):
        return shown
    plain = NODE_TYPES[node.type]["label"]
    default = any(re.fullmatch(re.escape(p) + r"( \d+)?", node.name or "")
                  for p in (plain, language.tr(plain)))
    if node.name and not default and node.name not in _AUTO_NAMES:
        shown += "  (%s)" % node.name
    return shown


#: SolidWorks-like coloured icons per History row (2026-12-13, the user):
#: the feature's own ribbon drawing (icons_cad), by the row's first word
ROW_ICONS = (("Cut-Extrude", "extruded_cut"), ("Cut-Revolve", "revolved_cut"),
             ("Boss-Extrude", "linear_extrude"), ("Revolve", "rotate_extrude"),
             ("Fillet", "fillet"), ("Chamfer", "sk_chamfer"),
             ("Mirror", "mirror"), ("Rib", "rib"),
             ("CirPattern", "circular_pattern"),
             ("LPattern", "linear_pattern"), ("Pattern", "pattern"),
             ("Sweep", "sweep"), ("Loft", "loft"), ("Shell", "shell"),
             ("Draft", "draft"), ("(-) Sketch", "edit_sketch"),
             ("Sketch", "edit_sketch"))
#: the fixed rows' drawings
FIXED_ICONS = {"plane": "ref_plane_offset", "origin": "ref_axis_planes",
               "material": "mass_properties", "part": "tab_object",
               "history": None, "sensors": None, "annotations": None}


def row_icon(text):
    """The painted icon for a History row's text, or None."""
    from . import icons_cad
    for word, key in ROW_ICONS:
        if text.startswith(word):
            try:
                return icons_cad.icon(key, "SolidWorks")
            except Exception:
                return None
    return None


def _row(tree, node, parent_item, selected, text):
    from PyQt5.QtCore import Qt
    item = tree._new_item(parent_item, node)
    item.setData(0, Qt.UserRole, node.id)
    item.setData(0, ROLE_SHOWN, text)
    tree._decorate(item, node)
    painted = row_icon(text)
    if painted is not None:
        item.setIcon(0, painted)
    item.setText(0, text)
    item.setFlags(item.flags() & ~(Qt.ItemIsDragEnabled
                                   | Qt.ItemIsDropEnabled))
    if node.id in selected:
        item.setSelected(True)
    return item


def _features(tree, node, parent_item, selected, counts):
    """Rows for *node*: what it holds first (earlier features), then the
    node itself with its sketch under it."""
    from . import feature_list
    if node.params.get("hole_wizard") or node.params.get("fill_pattern"):
        _row(tree, node, parent_item, selected, node.name)
        return
    if feature_list.is_sketch_group(node):
        # a sketch nothing uses yet: a Sketch of its own, its shapes in it
        item = _row(tree, node, parent_item, selected,
                    _sketch(node, counts))
        for shape in node.children:
            _row(tree, shape, item, selected, shape.name)
        item.setExpanded(tree._expand_state.get(node.id, False))
        return
    if node.type in FOLDERS or node.type == "assign":
        if node.type == "assign":
            _row(tree, node, parent_item, selected, node.name)
            return
        folder = _row(tree, node, parent_item, selected, node.name)
        _each(tree, feature_list.ordered(node.children), folder, selected,
              counts)
        folder.setExpanded(tree._expand_state.get(node.id, True))
        return
    if tree._is_opaque(node) or node.type == "reference":
        _row(tree, node, parent_item, selected, node.name)
        return
    if _is_2d(node) and node.id in getattr(tree, "_claimed", ()):
        return                         # a revolve's axis: in its sketch
    if _is_2d(node) and not node.children:
        # a sketch shape nobody uses yet: a sketch of its own
        _row(tree, node, parent_item, selected, _sketch(node, counts))
        return
    holder, sketch = (None, [c for c in node.children if _is_2d(c)])
    if node.type in feature_list.EXTRUDES:
        holder, sketch = feature_list.sketch_of(node)
        line = getattr(tree, "_axis_lines", {}).get(node.id)
        if line is not None and line not in sketch:
            sketch = sketch + [line]
    inner = [c for c in node.children if not _is_2d(c)
             and not (node.type in feature_list.EXTRUDES
                      and (c.type == "regions"
                           or feature_list.is_axis_clip(c)))]
    from . import sketch_pattern
    if sketch_pattern.loop_of(node) is node:
        # a Sketch Pattern: ONE row, the shapes it repeats under it — its
        # turn / move is its inside, not an earlier feature (the user)
        sketch = [n for n in node.walk() if n is not node and _is_2d(n)]
        inner = []
    for child in feature_list.ordered(inner):
        _features(tree, child, parent_item, selected, counts)
    item = _row(tree, node, parent_item, selected, _label(node, counts))
    under = item
    if holder is None and sketch and node.type in feature_list.EXTRUDES:
        # shapes straight under the extrude: SolidWorks still shows ONE
        # "Sketch n" row under the feature, the shapes inside it (the
        # first shape stands for the sketch)
        holder, sketch = sketch[0], sketch[1:]
    if holder is not None and (sketch or holder.category == "2d"):
        counts["Sketch"] = counts.get("Sketch", 0) + 1
        # SolidWorks' "(-)" on an under defined sketch; the tooltip says
        # what it is held by and how it can still move (sketch_lock)
        from . import sketch_lock
        try:
            lock = sketch_lock.of(tree.model, holder)
        except Exception:
            lock = None
        under = _row(tree, holder, item, selected,
                     "%s%s %d" % (sketch_lock.marker(lock) if lock else "",
                                  language.tr("Sketch"), counts["Sketch"]))
        if lock:
            tip = sketch_lock.text(lock)
            under.setToolTip(0, tip)
            item.setToolTip(0, tip)
        under.setExpanded(tree._expand_state.get(holder.id, False))
    for shape in sketch:
        _row(tree, shape, under, selected, shape.name)
    if sketch:
        item.setExpanded(tree._expand_state.get(node.id, False))


def _sketch(node, counts):
    counts["Sketch"] = counts.get("Sketch", 0) + 1
    return "%s %d  (%s)" % (language.tr("Sketch"), counts["Sketch"],
                            node.name)


def _rollback_bar(tree):
    """The bar above the first feature that is rolled back (right-click
    a row ▸ Roll back to here)."""
    from PyQt5.QtCore import Qt
    from PyQt5.QtWidgets import QTreeWidgetItem
    from . import suppress
    root = tree.invisibleRootItem()
    at = None
    for i in range(root.childCount()):
        item = root.child(i)
        if item.data(0, ROLE_FIXED):
            continue
        node = tree.model.find(item.data(0, Qt.UserRole)) \
            if hasattr(tree.model, "find") else tree.node_of(item)
        if node is not None and not node.params.get(suppress.KEY) and (
                node.params.get(suppress.ROLLED)
                or suppress.rolled_back(node)):
            at = i
            break
    if at is None:
        at = root.childCount()        # SolidWorks: below the last feature
        tip = ("Rollback bar — right-click a feature ▸ Roll back to "
               "here to see the part as it was before the next one")
    else:
        tip = ("Everything below is rolled back — right-click a row ▸ "
               "Roll forward to bring it back")
    bar = QTreeWidgetItem()
    # SolidWorks' rollback bar: a plain blue line, no words (2026-12-13)
    bar.setText(0, "")
    from PyQt5.QtCore import QSize
    from PyQt5.QtGui import QBrush, QColor
    bar.setBackground(0, QBrush(QColor(40, 110, 200)))
    bar.setSizeHint(0, QSize(10, 3))
    bar.setData(0, ROLE_FIXED, "rollback")
    bar.setToolTip(0, language.tr(tip))
    bar.setFlags(Qt.ItemIsEnabled)
    root.insertChild(at, bar)
