# KherveCAD - easy CAD GUI on the OpenSCAD engine.
# Copyright (C) 2026 Gwilherm Kerherve. GPL-3.0-or-later; see LICENSE.
"""Right-click on the tree: Expand / Collapse the branch, or all."""
import os

from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QMenu

HERE = os.path.dirname(__file__)


def test_expand_and_collapse_from_the_right_click():
    QApplication.instance() or QApplication([])
    from khervecad.mainwindow import MainWindow
    from khervecad.mcp_tools import McpToolExecutor
    win = MainWindow()
    win.show()
    McpToolExecutor(win).execute(
        "open_document",
        {"path": os.path.join(HERE, "data", "fork_clevis.kcad")})
    QTest.qWait(500)
    tree = win.builder.tree
    item = next(tree.topLevelItem(i) for i in range(tree.topLevelItemCount())
                if tree.topLevelItem(i).childCount())
    menu = QMenu()
    tree._fold_entries(menu, item)
    acts = {a.text(): a for a in menu.actions() if a.text()}
    assert {"Expand Branch", "Collapse Branch", "Expand All",
            "Collapse All"} <= set(acts)
    acts["Collapse All"].trigger()
    assert not item.isExpanded()
    acts["Expand Branch"].trigger()
    assert item.isExpanded() and item.child(0).isExpanded() \
        or not item.child(0).childCount()
    acts["Collapse Branch"].trigger()
    assert not item.isExpanded()
    win._dirty = False
    win.close()
