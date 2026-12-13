"""View ▸ Interface Style: the toolbars as KherveCAD, Fusion or SolidWorks.

Copyright (C) 2026 Gwilherm Kerherve

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.
"""

import pytest
from PyQt5.QtCore import QSettings
from PyQt5.QtWidgets import QAction, QApplication, QLabel, QToolButton

from khervecad import ribbon, toolbar_style, toolbars


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(app):
    from khervecad.mainwindow import MainWindow
    win = MainWindow()
    win.resize(1500, 900)
    win.show()
    yield win
    toolbar_style.apply(win, toolbar_style.CLASSIC)
    QSettings("Kherve", "KherveCAD").remove(toolbar_style.SETTING)
    win._dirty = False
    win.close()


def _ribbon_actions(win):
    return {b.defaultAction() for b in win.ribbon.findChildren(QToolButton)
            if b.defaultAction() is not None}


def _menu_actions(win):
    acts = set()
    for b in win.ribbon.findChildren(QToolButton):
        if b.menu() is not None:
            acts.update(b.menu().actions())
    return acts


def test_solidworks_is_the_default_style(app, monkeypatch):
    """2026-10-31, the user's Options picture: SolidWorks by default."""
    monkeypatch.delenv("KHERVECAD_INTERFACE_STYLE", raising=False)
    QSettings("Kherve", "KherveCAD").remove(toolbar_style.SETTING)
    assert toolbar_style.saved() == "SolidWorks"


def test_the_3d_nav_bar_is_on_top_for_solidworks_else_at_the_foot(
        window, app):
    # SolidWorks' Heads-up View toolbar is along the top (2026-12-13)
    toolbar_style.apply(window, "SolidWorks")
    app.processEvents()
    assert window.view3d.nav_bar.anchor == "top-centre"


@pytest.mark.parametrize("style", ["SolidWorks"])
def test_every_bar_tool_is_on_the_ribbon(window, app, style):
    toolbar_style.apply(window, style)
    app.processEvents()
    assert QSettings("Kherve", "KherveCAD").value(
        toolbar_style.SETTING) == style
    assert window._ribbon_bar.isVisible()
    on_ribbon = _ribbon_actions(window) | _menu_actions(window)
    parts = window._bar_parts
    wanted = [a for _key, fam in parts["families"] for a in fam]
    wanted += [parts["snap"], window._edit_mesh_act, window._cut_tool_act]
    wanted += parts["docs"]
    missing = [a.text() for a in wanted if a not in on_ribbon]
    assert not missing
    # file, undo, the Options gear and Vibe Model stay on the
    # quick-access row
    quick = [a.text() for a in window._options_bar.actions()
             if a.text()]
    extra = ["Select", "Rebuild"] if style == "SolidWorks" else []
    assert quick == ["New", "Open", "Save", "Undo", "Redo"] + extra + \
        ["Send Feedback…", "Buy me a Coffee…", "&Options...", "Vibe Model"]
    # "Primitives & code" only holds what SolidWorks moves off its
    # Features tab (ribbon.SW_MOVED); in Fusion it is empty, so not shown
    expected = len(ribbon.TABS) - (style != "SolidWorks")
    assert window.ribbon.tabs.count() == expected
    ticked = [a.data() for a in window._interface_style_group.actions()
              if a.isChecked()]
    assert ticked == [style]


def test_vibe_model_hides_the_ribbon_but_keeps_the_quick_row(window):
    toolbar_style.apply(window, "SolidWorks")
    window._vibe_act.trigger()
    assert window._ribbon_bar.isHidden()
    shown = {a.text() for a in window._options_bar.actions()
             if a.isVisible() and a.text()}
    assert shown - {"Select", "Rebuild"} == {"New", "Open", "Save", "Undo",
                                             "Redo", "Send Feedback…", "Buy me a Coffee…", "&Options...",
                                             "Vibe Model"}
    toolbar_style.apply(window, "SolidWorks")        # stays in Vibe Model
    assert window._vibe_act.isChecked() and window._ribbon_bar.isHidden()
    window._vibe_act.trigger()
    assert not window._ribbon_bar.isHidden()


def test_solidworks_drops_small_names_when_narrow(window, app):
    toolbar_style.apply(window, "SolidWorks")
    window.ribbon.show_tab("features")
    window.resize(900, 700)
    app.processEvents()
    small = window.ribbon.small[window.ribbon.stack.currentIndex()]
    assert small[0].toolButtonStyle() == 0              # icon only
    index = window.ribbon.stack.currentIndex()       # wide enough
    window.resize(window.ribbon._full[index] + 400, 900)
    app.processEvents()
    assert small[0].toolButtonStyle() == 2              # beside icon
    assert all("(" not in b.text() for b in small)      # short names


def test_theme_change_restyles_and_mcp_switches(window):
    from khervecad.mcp_tools import McpToolExecutor
    ex = McpToolExecutor(window)
    out = ex.execute("set_render_options",
                     {"interface_style": "SolidWorks"})
    assert out["interface_style"] == "SolidWorks"
    assert window.ribbon is not None
    light = window._ribbon_bar.styleSheet()
    toolbar_style.restyle(window)
    assert window._ribbon_bar.styleSheet() == light
    # the classic look is gone: asking for it is refused
    out = ex.execute("set_render_options", {"interface_style": "KherveCAD"})
    assert "error" in out


def test_sketch_shows_the_model_in_its_corner(window, app):
    from khervecad import sketch_mode
    toolbar_style.apply(window, "SolidWorks")
    window.model.add_node("cube")
    sketch_mode.enter(window)
    app.processEvents()
    inset = window._sketch_inset
    assert inset.isVisible() and inset.pixmap() is not None
    inset.mousePressEvent(None)                # a click: back to 3D
    assert window.view3d.isVisible() and not inset.isVisible()


def test_the_hand_pans_the_view_not_the_drawing(window, app):
    from PyQt5.QtCore import QPoint
    from PyQt5.QtTest import QTest
    from PyQt5.QtCore import Qt
    view = window.view2d
    count = len(window.model.root.children)
    view.nav_bar.buttons["hand"].click()
    assert view.hand_pan.on
    h = view.horizontalScrollBar()
    before = h.value()
    port = view.viewport()
    QTest.mousePress(port, Qt.LeftButton, pos=QPoint(200, 150))
    view.hand_pan.eventFilter(port, type("E", (), {
        "type": lambda s: __import__("PyQt5.QtCore").QtCore.QEvent.MouseMove,
        "pos": lambda s: QPoint(120, 150)})())
    QTest.mouseRelease(port, Qt.LeftButton, pos=QPoint(120, 150))
    assert h.value() != before
    assert len(window.model.root.children) == count


def test_the_3d_view_shows_the_sketch_in_its_corner(window, app):
    from khervecad import sketch_mode
    toolbar_style.apply(window, "SolidWorks")
    window.model.add_node("rect")
    sketch_mode.finish(window)
    app.processEvents()
    mini = window._sketch_mini2d
    assert mini.isVisible() and mini.pixmap() is not None
    mini.mousePressEvent(None)                 # a click: sketch
    assert window.view2d.isVisible() and not mini.isVisible()
    toolbar_style.apply(window, "KherveCAD")
    assert not mini.isVisible()


def test_picking_in_the_tree_keeps_the_sketch_zoom(window, app):
    """A pick highlights; it no longer re-frames the sketch (2026-11-11,
    the user: "no change in the zooming") — Focus does that on request."""
    a = window.model.add_node("rect")
    b = window.model.add_node("circle")
    window.model.set_param(b, "x", 900.0)
    app.processEvents()
    view = window.view2d

    def where():
        c = view.mapToScene(view.viewport().rect().center())
        return round(view.transform().m11(), 4), round(c.x(), 2)
    start = where()
    for node in (a, b):
        window.builder.tree.select_nodes([node])
        app.processEvents()
        assert where() == start, node.name


def _orange_share(pixmap):
    """How much of a picture is the sketch's selection orange."""
    img = pixmap.toImage()
    hits = total = 0
    for y in range(0, img.height(), 3):
        for x in range(0, img.width(), 3):
            c = img.pixelColor(x, y)
            total += 1
            if c.red() > 200 and 110 < c.green() < 210 and c.blue() < 150:
                hits += 1
    return hits / max(total, 1)


def test_the_corner_sketch_shows_each_part_picked_in_the_object(
        window, app):
    """Visual: in Fusion's 3D mode, picking a part inside an Object in
    the tree fills the corner sketch with THAT part (an oak's bark, then
    its leaves) — it used to frame on a never-shown 100 px view and the
    corner showed empty grid."""
    from khervecad.mcp_tools import McpToolExecutor
    toolbar_style.apply(window, "SolidWorks")
    McpToolExecutor(window).execute(
        "apply_code", {"code": (
            "module Pair() {\n"
            "  color(\"brown\") translate([0, 0, 0]) cube([40, 10, 10]);"
            " // Bark\n"
            "  color(\"green\") translate([300, 300, 0]) cube(8);"
            " // Leaf\n"
            "}\nPair();\n")})
    app.processEvents()
    obj = next(n for n in window.model.all_components())
    window.builder.open_component(obj)
    app.processEvents()
    mini = window._sketch_mini2d
    shares = []
    for colour in obj.children:
        window.builder.object_tab.tree.select_nodes([colour])
        app.processEvents()
        mini._timer.stop()
        mini.redraw()
        shares.append(_orange_share(mini.pixmap()))
    # each part fills a good share of the corner, however small or far
    assert all(s > 0.03 for s in shares), shares


#: menu commands on the ribbon under another name (the analysis copies)
_RIBBON_ALIASES = {"check interference": "interference",
                   # the Library menu: its parts are the Part Library's
                   "library": "part library",
                   "check for 3d printing": "print check"}


def test_solidworks_also_shows_one_canvas_with_the_other_small(window, app):
    from khervecad import sketch_mode
    toolbar_style.apply(window, "SolidWorks")
    app.processEvents()
    assert window.view3d.isVisible() and not window.view2d.isVisible()
    assert window._sketch_mini2d.isVisible()          # 2D in the corner
    sketch_mode.enter(window)
    app.processEvents()
    assert window.view2d.isVisible() and not window.view3d.isVisible()
    assert window._sketch_inset.isVisible()           # 3D in the corner
    sketch_mode.finish(window)


def test_leaving_the_sketch_keeps_its_size_and_place_in_3d(window, app):
    """Leaving the sketch, the 3D view shows what the sketch showed, at
    the sketch's size — it only turns (the user, 2026-10-21; before, it
    re-framed the picked part, 2026-10-20)."""
    from khervecad import sketch_mode
    from khervecad.mcp_tools import McpToolExecutor
    toolbar_style.apply(window, "SolidWorks")
    McpToolExecutor(window).execute("apply_code", {"code": (
        "module Pair() {\n"
        "  color(\"brown\") cube([40, 10, 10]); // Bark\n"
        "  color(\"green\") translate([300, 300, 0]) cube(8); // Leaf\n"
        "}\nPair();\n")})
    app.processEvents()
    obj = next(iter(window.model.all_components()))
    window.builder.open_component(obj)
    app.processEvents()
    window.builder.object_tab.tree.select_nodes([obj.children[1]])
    sketch_mode.enter(window)
    app.processEvents()
    v2 = window.view2d
    centre = v2.mapToScene(v2.viewport().rect().center())
    scale = v2.px_per_mm()
    window._sketch_inset.mousePressEvent(None)      # back to 3D
    for _ in range(5):
        app.processEvents()
    view = window.view3d
    plane = v2.scene().plane
    from khervecad import normal_to
    a, b = normal_to.AXES.get(plane, (0, 1))
    assert view.target[a] == pytest.approx(centre.x(), abs=0.5)
    assert view.target[b] == pytest.approx(centre.y(), abs=0.5)
    assert view.distance == pytest.approx(view._focal() / scale, rel=1e-6)


def _selection_box(pixmap):
    """(left, right, width) of the selected shape's blue in a picture,
    or None when there is none."""
    img = pixmap.toImage()
    xs = [x for y in range(0, img.height(), 2)
          for x in range(0, img.width(), 2)
          if (lambda c: c.blue() > 150 and c.blue() - c.red() > 25
              and c.green() > 100)(img.pixelColor(x, y))]
    if not xs:
        return None
    return min(xs), max(xs), img.width()


def test_the_corner_keeps_the_part_after_a_round_trip(window, app):
    """The user's door handle: pick the spring cassette's housing
    cylinder, open the sketch from the corner, come back to 3D — the
    corner must still show that cylinder, whole. It copied the sketch's
    own zoom, squashed in its splitter, and showed a cropped patch."""
    import os
    from khervecad import sketch_mode
    path = os.path.join(os.path.dirname(__file__), "..", "khervecad",
                        "parts", "Detailed parts",
                        "Golden English lever door handle set.kcad")
    toolbar_style.apply(window, "SolidWorks")
    window.open_any(os.path.abspath(path))
    for _ in range(10):
        app.processEvents()
    obj = next(c for c in window.model.all_components()
               if "cassette" in c.name.lower())
    window.builder.open_component(obj)
    app.processEvents()
    cyl = next(n for n in obj.walk() if n.type == "cylinder")
    window.builder.object_tab.tree.select_nodes([cyl])
    for _ in range(5):
        app.processEvents()
    mini = window._sketch_mini2d
    mini.mousePressEvent(None)                       # open the sketch
    for _ in range(5):
        app.processEvents()
    window._sketch_inset.mousePressEvent(None)       # back to 3D
    for _ in range(5):
        app.processEvents()
    mini._timer.stop()
    mini.redraw()
    box = _selection_box(mini.pixmap())
    assert box is not None                           # the part is there
    left, right, width = box
    assert left > 4 and right < width - 4            # whole, not cropped
    window._dirty = False


def test_closing_the_window_leaves_nothing_keeping_the_app_alive(app):
    """The corner sketch's off-screen twin view was a 'shown' top-level
    window, so KherveCAD kept running after its window closed and could
    not be opened again (the user, 2026-10-20)."""
    from PyQt5.QtCore import Qt
    from khervecad.mainwindow import MainWindow
    win = MainWindow()
    win.resize(1400, 850)
    win.show()
    toolbar_style.apply(win, "SolidWorks")
    win.model.add_node("cube")
    app.processEvents()
    win._sketch_mini2d.redraw()
    win._dirty = False
    win.close()
    app.processEvents()
    keeping = [type(w).__name__ for w in app.topLevelWidgets()
               if w.isVisible() and w.testAttribute(Qt.WA_QuitOnClose)]
    assert not keeping, keeping
    toolbar_style.apply(win, toolbar_style.CLASSIC)


def test_vibe_model_off_keeps_the_solidworks_tool_column_away(window, app):
    """Turning Vibe Model off brought the left tool column back in the
    SolidWorks layout (the user)."""
    toolbar_style.apply(window, "SolidWorks")
    assert not window._tools_bar.isVisibleTo(window)
    window.set_vibe_model(True)
    window.set_vibe_model(False)
    assert not window._tools_bar.isVisibleTo(window)
    toolbar_style.apply(window, "KherveCAD")
    window.set_vibe_model(True)
    window.set_vibe_model(False)
    assert window._tools_bar.isVisibleTo(window)


def test_tree_rows_and_sketch_panel_follow_solidworks(window):
    """A default-named node reads as SolidWorks' feature ("Boss-Extrude"),
    a typed name is kept; the tabs have no Select button and Smart
    Dimension sits beside Sketch."""
    from khervecad import interface_names, ribbon
    from khervecad.model import CadNode
    toolbar_style.apply(window, "SolidWorks", remember=False)
    node = CadNode("linear_extrude")
    assert interface_names.tree_text(node) == "Boss-Extrude"
    node.name = "Linear extrude 2 [Body]"
    assert interface_names.tree_text(node) == "Boss-Extrude 2 [Body]"
    node.name = "Plate"
    assert interface_names.tree_text(node) == "Plate"
    keys = [a.data() for a in ribbon.panel_actions(window, "sketch")[1]]
    assert keys[:2] == ["create_sketch", "con_dimension"]
    cons = [a.data() for a in ribbon.panel_actions(window,
                                                   "sketch_constrain")[1]]
    assert "con_dimension" not in cons
    large = [b.defaultAction().data()
             for b in window.ribbon.findChildren(QToolButton)
             if b.objectName() == "large" and b.defaultAction()]
    assert "con_dimension" in large and "create_sketch" in large
    from khervecad import stop_tool
    stop = stop_tool.action(window)
    assert all(b.defaultAction() is not stop
               for b in window.ribbon.findChildren(QToolButton))
    toolbar_style.apply(window, "KherveCAD", remember=False)
    node.name = ""
    node.name = "Linear extrude"
    assert interface_names.tree_text(node) == "Linear extrude"


def test_cut_icons_are_painted_when_the_style_is_applied_once(app):
    """The user saw red glyphs: actions made while the ribbon is built
    (the Cut panel) came after the icons were restyled. A fresh window,
    the style applied once, has them painted."""
    from khervecad.mainwindow import MainWindow
    win = MainWindow()
    try:
        toolbar_style.apply(win, "SolidWorks", remember=False)
        acts = [a for a in win.findChildren(QAction)
                if a.data() in ("extruded_cut", "revolved_cut",
                                "swept_cut", "lofted_cut", "boundary_cut",
                                "hole_wizard")]
        assert len(acts) == 6
        assert all(a.property("kc_painted") == "SolidWorks" for a in acts)
    finally:
        win._dirty = False
        win.close()


def test_solidworks_orders_tabs_like_its_command_manager():
    from khervecad import ribbon
    sw = [t[0] for t in ribbon.tab_order(False)]
    assert sw[:5] == ["features", "sketch", "surface", "sheetmetal",
                      "inspect"]
    assert sorted(sw) == sorted(t[0] for t in ribbon.TABS)
    fusion = [t[0] for t in ribbon.tab_order(True)]
    assert fusion.index("sheetmetal") < fusion.index("character")
