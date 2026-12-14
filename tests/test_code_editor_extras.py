# SPDX-License-Identifier: GPL-3.0-or-later
"""The Code tab: Apply icon on top, the OpenSCAD menu, editor themes and
the Code button beside Vibe Model."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt5.QtCore import QSettings
from PyQt5.QtWidgets import QApplication


def _win():
    app = QApplication.instance() or QApplication([])
    from khervecad.mainwindow import MainWindow
    w = MainWindow(); w.show(); app.processEvents()
    return app, w


def test_apply_icon_scad_menu_themes_and_code_button():
    from khervecad import scad_menu, code_themes, browser_tabs
    app, w = _win()
    b = w.builder
    assert b.apply_act.text() and not b.apply_btn.isVisible()
    # the OpenSCAD menu covers the language
    labels = {l for _g, items in scad_menu.GROUPS for l, _s in items}
    assert {"polyhedron", "union (group)", "hull", "linear_extrude",
            "for", "module", "include <>"} <= labels
    b.code.setPlainText("")
    scad_menu.insert(b.code, "cube([10, 10, 10|], center = true);")
    assert b.code.toPlainText() == "cube([10, 10, 10], center = true);"
    assert b.code.textCursor().position() == len("cube([10, 10, 10")
    # Apply from the icon makes the tree
    b.apply_act.trigger(); app.processEvents()
    assert any(n.type == "cube" for n in w.model.root.walk())
    # a theme recolours the editor
    old = QSettings("Kherve", "KherveCAD").value(code_themes.KEY)
    try:
        code_themes.set_theme("Monokai"); b.code.refresh_theme()
        assert "#272822" in b.code.styleSheet()
        code_themes.set_theme("kCAD"); b.code.refresh_theme()
        assert b.code.styleSheet() == ""
    finally:
        QSettings("Kherve", "KherveCAD").setValue(code_themes.KEY,
                                                  old or "kCAD")
    # the Code button beside Vibe Model opens the live window
    w._code_window_act.trigger(); app.processEvents()
    assert browser_tabs.is_detached(b)
    w._code_window_act.trigger(); app.processEvents()
    assert not browser_tabs.is_detached(b)
    w._dirty = False; w.close()
