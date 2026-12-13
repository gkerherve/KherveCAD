# KherveCAD - easy CAD GUI on the OpenSCAD engine.
# Copyright (C) 2026 Gwilherm Kerherve. GPL-3.0-or-later; see LICENSE.
"""SolidWorks' Line / Circle PropertyManager in the Properties panel
(2026-12-13, the user: "we have a property per item on the tree... add
what SolidWorks shows"): under a sketch shape's own fields, EXISTING
RELATIONS (the rows naming this shape, each deletable) and ADD
RELATIONS (Horizontal, Vertical, Fix — what fits the shape)."""

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (QGroupBox, QHBoxLayout, QListWidget,
                             QListWidgetItem, QPushButton, QVBoxLayout)

from . import language
from . import sketch_constraints as sc


def _index(node):
    parent = node.parent
    if parent is None:
        return None
    try:
        return parent.children.index(node)
    except ValueError:
        return None


def related(node):
    """[(row index, row)] of the container's rows naming *node*."""
    i = _index(node)
    if i is None:
        return []
    out = []
    for k, row in enumerate(sc.rows(node.parent)):
        if any(str(r).split(".")[0] == str(i) for r in row.get("refs", ())):
            out.append((k, row))
    return out


def offers(node):
    """[(label, kind, refs)] SolidWorks' Add Relations for *node*."""
    i = _index(node)
    if i is None:
        return []
    if node.type == "line" and not node.params.get("bulge"):
        return [("Horizontal", "horizontal", ["%d.l" % i]),
                ("Vertical", "vertical", ["%d.l" % i]),
                ("Fix", "fix", ["%d.p1" % i, "%d.p2" % i])]
    if node.type == "circle":
        return [("Fix", "fix", ["%d.c" % i])]
    return []


def build(panel, layout, model, node):
    """Add the two boxes to *layout* (the Properties panel's)."""
    if node is None or node.category != "2d" or node.parent is None:
        return
    from . import relations_window
    box = QGroupBox(language.tr("Existing Relations"))
    v = QVBoxLayout(box)
    lst = QListWidget(box)
    lst.setMaximumHeight(90)
    for k, row in related(node):
        label, ents, value = relations_window.describe(node.parent, row)
        it = QListWidgetItem(" ".join(t for t in (label, value) if t))
        it.setData(Qt.UserRole, k)
        it.setToolTip(ents)
        lst.addItem(it)
    v.addWidget(lst)
    delete = QPushButton(language.tr("Delete"), box)
    delete.setEnabled(lst.count() > 0)

    def drop():
        it = lst.currentItem() or (lst.item(0) if lst.count() else None)
        if it is None:
            return
        sc.remove(model, node.parent, it.data(Qt.UserRole))
    delete.clicked.connect(drop)
    v.addWidget(delete)
    # SolidWorks puts the relations FIRST, under the title, then the
    # shape's own fields (its Options and Parameters)
    layout.insertWidget(1, box)
    choices = offers(node)
    if not choices:
        return
    add = QGroupBox(language.tr("Add Relations"))
    h = QHBoxLayout(add)
    for label, kind, refs in choices:
        b = QPushButton(language.tr(label), add)

        def go(_=False, kind=kind, refs=refs):
            try:
                if kind == "fix":
                    for r in refs:
                        sc.add(model, node.parent, "fix", [r])
                else:
                    sc.add(model, node.parent, kind, refs)
            except Exception as exc:
                win = panel.window()
                if hasattr(win, "statusBar"):
                    win.statusBar().showMessage(str(exc), 6000)
        b.clicked.connect(go)
        h.addWidget(b)
    layout.insertWidget(2, add)
