# KherveCAD - easy CAD GUI on the OpenSCAD engine.
# Copyright (C) 2026 Gwilherm Kerherve. GPL-3.0-or-later; see LICENSE.
"""SolidWorks' **Edit Feature** (2026-12-12, the user: the Round
Spacer's cut needed its Draft window again, and only the Drag extrude
button — hard to find — reopened it).

The tree's right-click on a feature (or anything inside it: its sketch,
its Regions, a shape, the Difference a cut put round the part) offers
Edit Feature, which opens that feature's own window on it: the Extruded
Boss / Cut window, Draft, Shell, Fillet, Circular / Linear Pattern.
"""

from __future__ import annotations

#: feature node types and how their window opens
_EXTRUDES = ("linear_extrude", "rotate_extrude")
_WRAPPERS = ("draft", "shell", "fillet")


def _extrude_in(node):
    """The one extrude a cut's tool branch (a sketch group) holds."""
    found = [n for n in node.walk() if n.type in _EXTRUDES]
    return found[0] if len(found) == 1 else None


def feature_of(node):
    """The feature *node* is, or belongs to, or None."""
    from . import pattern_feature
    n = node
    while n is not None:
        if n.type in _EXTRUDES or n.type in _WRAPPERS:
            return n
        if isinstance(n.params.get(pattern_feature.KEY), dict):
            return n
        if n is node and n.type == "difference" and len(n.children) > 1:
            # a cut: the Difference round the part, the tool after it
            for tool in n.children[1:]:
                ext = _extrude_in(tool)
                if ext is not None:
                    return ext
        if n.type == "component":
            return None
        n = n.parent
    return None


def label(feature):
    from . import language
    names = {"linear_extrude": "Extrude", "rotate_extrude": "Revolve",
             "draft": "Draft", "shell": "Shell", "fillet": "Fillet"}
    return language.tr("Edit Feature") + " (" + \
        language.tr(names.get(feature.type, "Pattern")) + ")"


def edit(window, feature) -> bool:
    """Open *feature*'s window on it."""
    from . import pattern_feature
    tree = window.builder.active_tree()
    tree.select_nodes([feature])
    if feature.type in _EXTRUDES:
        from . import drag_feature
        return drag_feature.start(window, feature, panel=True) is not None
    if feature.type == "draft":
        from . import draft_pick
        return bool(draft_pick.start(window, feature))
    if feature.type == "shell":
        from . import shell_pick
        return bool(shell_pick.start(window, feature))
    if feature.type == "fillet":
        from . import fillet_pick
        return bool(fillet_pick.start(window, feature))
    spec = feature.params.get(pattern_feature.KEY)
    if isinstance(spec, dict):
        pattern_feature.start(window, spec.get("kind",
                                               pattern_feature.CIRCULAR))
        return True
    return False


def add(menu, window, nodes):
    """Edit Feature at the top of the tree's right-click menu."""
    if len(nodes) != 1 or not hasattr(window, "view3d"):
        return None
    feature = feature_of(nodes[0])
    if feature is None:
        return None
    from . import icons
    return menu.addAction(icons.icon("mdi.pencil-outline"), label(feature),
                          lambda: edit(window, feature))
