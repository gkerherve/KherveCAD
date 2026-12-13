# KherveCAD - easy CAD GUI on the OpenSCAD engine.
# Copyright (C) 2026 Gwilherm Kerherve. GPL-3.0-or-later; see LICENSE.
"""The small button puts Properties under the tree and back as a tab."""
from PyQt5.QtWidgets import QApplication


def test_properties_below_and_back():
    app = QApplication.instance() or QApplication([])  # noqa: F841
    from khervecad.mainwindow import MainWindow
    win = MainWindow()
    btn = win._props_below_btn
    b = win.builder
    assert b.indexOf(win.properties) >= 0
    btn.click()
    QApplication.processEvents()
    assert b.indexOf(win.properties) < 0
    assert win.properties.parentWidget() is b.parentWidget()
    btn.click()
    QApplication.processEvents()
    assert b.indexOf(win.properties) == 2
    assert b.tabText(2) == "" and not b.tabIcon(2).isNull()   # an icon
    win._dirty = False
    win.close()
