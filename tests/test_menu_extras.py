# SPDX-License-Identifier: GPL-3.0-or-later
"""SolidWorks' menu commands: Rebuild, Suppress, Rollback, Select All,
Equations, Viewport, Close, Properties — present and working."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt5.QtWidgets import QApplication


def _win():
    app = QApplication.instance() or QApplication([])
    from khervecad.mainwindow import MainWindow
    w = MainWindow(); w.show(); app.processEvents()
    return app, w


def _items(w, title):
    for act in w.menuBar().actions():
        if act.menu() and act.text().replace("&", "") == title:
            return [a.text().replace("&", "").split("\t")[0]
                    for a in act.menu().actions() if a.text()]


def test_menus_carry_the_solidworks_commands():
    app, w = _win()
    assert {"Close", "Save All", "Make Drawing from Part", "Print...",
            "Properties..."} <= set(_items(w, "File"))
    assert {"Rebuild", "Suppress", "Unsuppress", "Rollback",
            "Select All"} <= set(_items(w, "Edit"))
    assert "Equations..." in _items(w, "Tools")
    tools = _items(w, "Tools")
    assert tools.count("Options...") == 1
    assert "Viewport" in _items(w, "Window")
    assert "ChatBox (requires API key)" not in _items(w, "Window")
    w._dirty = False; w.close()


def test_suppress_rollback_select_all_equations_viewport():
    from khervecad.scadparse import parse_scad
    from khervecad import menu_extras, suppress
    app, w = _win()
    w.model.root = parse_scad("cube(5);\ntranslate([9, 0, 0]) sphere(2);\n")[0]
    w.model.structure_changed.emit(); app.processEvents()
    acts = w._menu_extras
    acts["select_all"].trigger(); app.processEvents()
    sel = w.builder.active_tree().selected_nodes()
    assert len(sel) == 2
    w.builder.active_tree().select_nodes([sel[0]])
    acts["suppress"].trigger()
    assert suppress.is_off(sel[0])
    acts["unsuppress"].trigger()
    assert not suppress.is_off(sel[0])
    acts["rollback"].trigger()
    assert suppress.any_rollback(w.model.root)
    acts["roll_forward"].trigger()
    assert not suppress.any_rollback(w.model.root)
    acts["equations"].trigger(); app.processEvents()
    assert w.builder.currentWidget() is w.builder.variables
    acts["four"].trigger(); app.processEvents()
    assert w._quad_act.isChecked()
    acts["single"].trigger()
    assert not w._quad_act.isChecked()
    w._dirty = False; w.close()
