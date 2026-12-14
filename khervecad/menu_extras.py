"""SolidWorks menu commands kCAD lacked (2026-12-14, the user: "make
the menus like SolidWorks'"): File ▸ Close / Save All / Make Drawing
from Part / Print / Properties, Edit ▸ Rebuild / Suppress / Unsuppress /
Rollback / Roll Forward / Select All, View ▸ Viewport, Tools ▸
Equations. Each is an action of the CLASSIC menus (so
interface_menus finds it by path) that runs what kCAD already does.

Copyright (C) 2026 Gwilherm Kerherve

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.
"""

from PyQt5.QtGui import QKeySequence
from PyQt5.QtWidgets import QAction

from . import language


def _menu(win, title):
    for act in win.menuBar().actions():
        if act.menu() is not None and \
                act.text().replace("&", "").lower() == title:
            return act.menu()
    return None


def _add(win, menu, text, slot, shortcut=None, tip=""):
    act = QAction(language.tr(text), win)
    if shortcut:
        act.setShortcut(QKeySequence(shortcut))
    if tip:
        act.setStatusTip(language.tr(tip))
        act.setToolTip(language.tr(tip))
    act.triggered.connect(lambda _c=False: slot(win))
    menu.addAction(act)
    return act


def install(win):
    """Add the commands to the classic File / Edit / View / Tools menus
    (before the interface style builds its own bar from them)."""
    f, e, v, t = (_menu(win, n) for n in ("file", "edit", "view", "tools"))
    acts = {}
    if f is not None:
        f.addSeparator()
        acts["close"] = _add(win, f, "Close", close_document,
                             tip="Close the document (asks to save)")
        acts["save_all"] = _add(win, f, "Save All", save_all,
                                tip="Save every open document")
        acts["drawing"] = _add(win, f, "Make Drawing from Part",
                               lambda w: w.open_blueprint(),
                               tip="Open the 2D drawing (Blueprint)")
        acts["print"] = _add(win, f, "Print...", print_view,
                             shortcut="Ctrl+P",
                             tip="Print the 3D view as it is")
        acts["properties"] = _add(win, f, "Properties...", properties,
                                  tip="Title, author, description")
    if e is not None:
        e.addSeparator()
        acts["rebuild"] = _add(win, e, "Rebuild", lambda w: w.force_refresh(),
                               shortcut="Ctrl+B",
                               tip="Rebuild the part and both views")
        acts["suppress"] = _add(win, e, "Suppress", lambda w: _suppress(w, True),
                                tip="Switch the selected features off")
        acts["unsuppress"] = _add(win, e, "Unsuppress",
                                  lambda w: _suppress(w, False),
                                  tip="Switch the selected features on")
        acts["rollback"] = _add(win, e, "Rollback", rollback,
                                tip="Roll the history back to the "
                                    "selected feature")
        acts["roll_forward"] = _add(win, e, "Roll to End", roll_forward,
                                    tip="Every feature on again")
        acts["select_all"] = _add(win, e, "Select All", select_all,
                                  shortcut="Ctrl+A",
                                  tip="Select every part of the tree")
    if v is not None:
        sub = v.addMenu(language.tr("Viewport"))
        acts["single"] = _add(win, sub, "Single View",
                              lambda w: _quad(w, False))
        acts["four"] = _add(win, sub, "Four View",
                            lambda w: _quad(w, True))
    if t is not None:
        acts["equations"] = _add(win, t, "Equations...", equations,
                                 tip="The variables that drive the part")
    win._menu_extras = acts
    return acts


# ------------------------------------------------------------- File
def close_document(win):
    win.new_document()


def save_all(win):
    from .mainwindow import MainWindow
    for w in list(getattr(MainWindow, "_windows", [])) or [win]:
        try:
            if w._dirty or w._path is None:
                w.save_file()
        except RuntimeError:
            pass


def print_view(win):
    from PyQt5.QtPrintSupport import QPrintDialog, QPrinter
    from PyQt5.QtGui import QPainter
    from PyQt5.QtCore import Qt
    printer = QPrinter(QPrinter.HighResolution)
    if QPrintDialog(printer, win).exec_() != QPrintDialog.Accepted:
        return
    v = win.view3d
    img, _ = v.snapshot(1600, 1200, clean=True)
    p = QPainter(printer)
    page = p.viewport()
    size = img.size()
    size.scale(page.size(), Qt.KeepAspectRatio)
    p.setViewport(page.x(), page.y(), size.width(), size.height())
    p.setWindow(img.rect())
    p.drawImage(0, 0, img)
    p.end()


def properties(win):
    """The document's own title / author / description, kept on the
    root (saved with the .kcad and undoable)."""
    from PyQt5.QtWidgets import (QDialog, QDialogButtonBox, QFormLayout,
                                 QLineEdit, QPlainTextEdit)
    root = win.model.root
    props = dict(root.params.get("properties") or {})
    dlg = QDialog(win)
    dlg.setWindowTitle(language.tr("Properties"))
    form = QFormLayout(dlg)
    boxes = {}
    for key, label in (("title", "Title"), ("author", "Author"),
                       ("company", "Company"), ("material", "Material")):
        boxes[key] = QLineEdit(str(props.get(key, "")))
        form.addRow(language.tr(label), boxes[key])
    desc = QPlainTextEdit(str(props.get("description", "")))
    desc.setFixedHeight(90)
    form.addRow(language.tr("Description"), desc)
    bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    form.addRow(bb)
    if dlg.exec_() != QDialog.Accepted:
        return
    new = {k: b.text().strip() for k, b in boxes.items() if b.text().strip()}
    if desc.toPlainText().strip():
        new["description"] = desc.toPlainText().strip()
    root.params["properties"] = new
    win.model.node_changed.emit(root)


# ------------------------------------------------------------- Edit
def _selection(win):
    return list(win.builder.active_tree().selected_nodes())


def _suppress(win, on):
    from . import suppress
    nodes = _selection(win)
    if not nodes:
        win.statusBar().showMessage(
            language.tr("Select a feature in the tree first"), 4000)
        return
    suppress.set_suppressed(win.model, nodes, on)


def rollback(win):
    from . import suppress
    nodes = _selection(win)
    if not nodes:
        win.statusBar().showMessage(
            language.tr("Select the feature to roll back to"), 4000)
        return
    suppress.roll_back_to(win.model, nodes[0])


def roll_forward(win):
    from . import suppress
    suppress.roll_forward(win.model)


def select_all(win):
    tree = win.builder.active_tree()
    scope = win.builder.isolated_component() or win.model.root
    nodes = [c for c in scope.children if c.type not in ("assign",)]
    tree.select_nodes(nodes)
    win._tree_selected(nodes)


# ------------------------------------------------------------- View / Tools
def _quad(win, on):
    from . import quadview
    quadview.set_on(win, on)


def equations(win):
    from . import browser_tabs
    browser_tabs.show_tab(win.builder, "variables", True, current=True)
