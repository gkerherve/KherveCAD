"""The toolbars: grouped operation families and how-to tooltips.

Copyright (C) 2026 Gwilherm Kerherve

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.
"""

import pytest
from PyQt5.QtCore import QSettings
from PyQt5.QtWidgets import QApplication

from khervecad import tooltips, toolbars
from khervecad.model import NODE_TYPES


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(app):
    from khervecad.mainwindow import MainWindow
    win = MainWindow()
    yield win
    win._dirty = False
    win.close()


def test_every_operation_is_in_exactly_one_family():
    ops = [op for _key, family in toolbars.OPERATION_GROUPS
           for op in family]
    assert len(ops) == len(set(ops)) >= 21     # no duplicates, nothing lost
    assert all(op in NODE_TYPES for op in ops)
    assert all(key in tooltips.GROUPS
               for key, _family in toolbars.OPERATION_GROUPS)


def test_every_tool_has_a_written_tip():
    keys = ([t[0] for t in toolbars.TOOLS + toolbars.MEASURE_TOOLS]
            + toolbars.PRIMITIVES + toolbars.OPERATIONS)
    missing = [k for k in keys if k not in tooltips.TIPS]
    assert not missing
    for key in keys:
        title, what, steps, _tip = tooltips.TIPS[key]
        assert title and len(what) > 30, key
        assert steps, f"{key} has no how-to steps"


def test_rich_tip_is_fixed_width_html_with_steps():
    tip = tooltips.rich("difference", "Ctrl+G")
    assert tip.startswith("<table width=")
    assert "<ol" in tip and "How to use" in tip and "Ctrl+G" in tip
    assert "<" not in tooltips.summary("while_loop").split("—")[0]


def test_unknown_key_falls_back_to_the_node_label():
    title, what, _steps, _tip = tooltips.entry("projection")
    assert title == NODE_TYPES["projection"]["label"]


def test_toolbar_icons_carry_rich_tooltips(window):
    from PyQt5.QtWidgets import QWidgetAction
    checked = 0
    for bar in (window._tools_bar, window._options_bar):
        for act in bar.actions():
            # ask Qt, not the wrapper: once an address is reused, sip
            # can hand back a widget slot typed as a plain QAction
            if act.isSeparator() or isinstance(act, QWidgetAction) or \
                    act.metaObject().className() == "QWidgetAction":
                continue                    # labels, spin box, groups
            assert act.toolTip().startswith("<table"), act.text()
            assert act.statusTip(), act.text()
            checked += 1
    assert checked >= 25
    for button in window._op_groups.values():
        assert button.toolTip().startswith("<table")


def test_group_button_runs_and_remembers_the_last_tool(window):
    QSettings("Kherve", "KherveCAD").remove("toolbar/transform")
    button = window._op_groups["transform"]
    assert button.defaultAction().data() == "translate"
    scale = next(a for a in button.family if a.data() == "scale")
    scale.trigger()                     # picked from the drop-down
    assert button.defaultAction() is scale
    assert "Scale" in button.toolTip() and "arrow lists" in button.toolTip()
    assert QSettings("Kherve", "KherveCAD").value(
        "toolbar/transform") == "scale"
    QSettings("Kherve", "KherveCAD").remove("toolbar/transform")


def test_group_action_wraps_the_selection(window):
    node = window.model.add_node("cube")
    tree = window.builder.active_tree()
    tree.select_nodes([node])
    window._op_groups["combine"].family[0].trigger()        # Group
    assert node.parent.type == "union"
    QSettings("Kherve", "KherveCAD").remove("toolbar/combine")


def test_tool_guide_helps_on_hover_and_without_a_selection(app):
    """macOS menus show no tooltips: the guide card does — while a menu
    item is hovered, when an operation needs a selection (with an Apply
    that works once there is one), and goes once it is applied."""
    from khervecad.mainwindow import MainWindow
    w = MainWindow()
    w.resize(1200, 800)
    g = w.tool_guide
    tools = [a.menu() for a in w.menuBar().actions()
             if a.text().replace("&", "") == "Tools"][0]
    char = [a.menu() for a in tools.actions()
            if a.text().replace("&", "") == "Character"][0]
    sym = [a for a in char.actions() if a.data() == "symmetry"][0]
    char.hovered.emit(sym)
    assert g.mode == "hover" and "Symmetry" in g.body.text()
    g.menu_closed()
    # a tool run with nothing selected now asks for a click on the part
    # (op_pick); the card is still there for the others
    g.need_selection("symmetry")
    assert g.mode == "need" and not g.apply_btn.isEnabled()
    node = w.model.add_node("cube", {})
    w.model.structure_changed.emit()
    w.builder.active_tree().select_nodes([node])
    g._check_selection()
    assert g.apply_btn.isEnabled()
    g.apply_btn.click()
    assert g.mode is None and not g.isVisible()   # no "Done" card
    assert any(n.type == "symmetry" for n in w.model.root.walk())
    w._dirty = False
    w.close()


def test_menu_help_closes_by_itself_and_skips_bar_tools(window):
    from PyQt5.QtCore import QEvent, QPoint, Qt
    from PyQt5.QtGui import QMouseEvent
    from khervecad import toolguide
    guide = window.tool_guide
    QSettings("Kherve", "KherveCAD").setValue(toolguide.SETTING, True)
    window.show()
    guide.hover("grid_snap")                 # a menu-only tip
    assert guide.isVisible()
    ev = QMouseEvent(QEvent.MouseMove, QPoint(5, 5), Qt.NoButton,
                     Qt.NoButton, Qt.NoModifier)
    QApplication.sendEvent(window.centralWidget(), ev)
    assert not guide.isVisible()
    hover = toolguide._MenuHover(guide)
    from PyQt5.QtWidgets import QAction
    act = QAction("Rectangle", window)
    act.setData("rect")
    hover._show_for(act)
    assert not guide.isVisible()


def test_every_menu_item_has_help(window):
    """Hovering any menu item, in any submenu, shows a help card."""
    from PyQt5.QtWidgets import QMenu
    from khervecad import menu_help
    bare = []

    def walk(menu, path):
        menu.aboutToShow.emit()
        for act in menu.actions():
            if act.isSeparator():
                continue
            if act.menu() is not None:
                walk(act.menu(), path + [act.text()])
                continue
            if not act.isEnabled() and act.text().replace("&", "")[:1] \
                    in "(" or act.text().isupper():
                continue                    # section headings
                continue
            key = act.data()
            if isinstance(key, str) and key in tooltips.TIPS:
                continue
            if menu_help.resolve(act) or act.statusTip():
                continue
            tip = act.toolTip().replace("&", "")
            plain = act.text().split("\t")[0].replace("&", "").replace(
                "...", "").replace("…", "")
            if tip and tip != plain:
                continue
            bare.append(" > ".join(path + [act.text()]))

    for act in window.menuBar().actions():
        if act.menu() is not None:
            walk(act.menu(), [act.text()])
    assert not bare, bare[:10]


def test_part_help_describes_the_part(window):
    from khervecad import menu_help
    card = menu_help.part_help("molecule_water")
    assert "Water" in card and "ball stick" not in card
    assert "How to use" in card
