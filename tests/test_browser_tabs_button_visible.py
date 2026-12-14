# SPDX-License-Identifier: GPL-3.0-or-later
"""The ⋯ button that shows the Code / Variables tabs stays visible."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QApplication, QToolButton


def test_tabs_button_is_visible():
    app = QApplication.instance() or QApplication([])
    from khervecad.mainwindow import MainWindow
    w = MainWindow(); w.resize(1600, 1000); w.show(); app.processEvents()
    corner = w.builder.cornerWidget(Qt.TopRightCorner)
    tips = [t for t in corner.findChildren(QToolButton)
            if "Show or hide tabs" in t.toolTip()]
    assert tips and tips[0].isVisible()
    w._dirty = False; w.close()


def test_code_tab_keeps_its_icon_after_detach_and_attach():
    app = QApplication.instance() or QApplication([])
    from khervecad.mainwindow import MainWindow
    from khervecad import browser_tabs
    w = MainWindow(); w.show(); app.processEvents()
    b = w.builder
    browser_tabs.detach(b); app.processEvents()
    browser_tabs.attach(b); app.processEvents()
    assert not b.tabIcon(b.indexOf(b._code_page)).isNull()
    w._dirty = False; w.close()


def test_detached_code_window_can_stay_on_top():
    app = QApplication.instance() or QApplication([])
    from khervecad.mainwindow import MainWindow
    from khervecad import browser_tabs
    w = MainWindow(); w.show(); app.processEvents()
    b = w.builder
    assert not b._on_top_act.isVisible()
    browser_tabs.detach(b); app.processEvents()
    assert b._on_top_act.isVisible()
    b._on_top_act.setChecked(True); app.processEvents()
    assert b._code_window.windowFlags() & Qt.WindowStaysOnTopHint
    b._on_top_act.setChecked(False)
    browser_tabs.attach(b)
    w._dirty = False; w.close()


def test_show_in_model_from_a_code_line():
    app = QApplication.instance() or QApplication([])
    from khervecad.mainwindow import MainWindow
    from khervecad.scadparse import parse_scad
    w = MainWindow(); w.show(); app.processEvents()
    b = w.builder
    b.setCurrentWidget(b._code_page); app.processEvents()
    w.model.root = parse_scad("cube(5);\ntranslate([20, 0, 0]) sphere(3);\n")[0]
    w.model.structure_changed.emit() if hasattr(w.model, "structure_changed") else None
    b.refresh_code(force=True); app.processEvents()
    text = b.code.toPlainText().splitlines()
    line = next(i for i, t in enumerate(text) if "sphere" in t)
    b.code.show_in_model.emit(line); app.processEvents()
    assert b._selected_ids and b.node_at_line(line).type == "sphere"
    w._dirty = False; w.close()


def test_right_click_on_the_tab_bar_opens_the_menu():
    """It closed the whole app (2026-12-14): the slot was a lambda."""
    from PyQt5.QtCore import QTimer
    app = QApplication.instance() or QApplication([])
    from khervecad.mainwindow import MainWindow
    w = MainWindow(); w.show(); app.processEvents()
    bar = w.builder.tabBar()
    seen = []

    def close():
        m = QApplication.activePopupWidget()
        seen.append(m)
        if m:
            m.close()
    QTimer.singleShot(300, close)
    bar.customContextMenuRequested.emit(bar.tabRect(0).center())
    assert seen and seen[0] is not None
    w._dirty = False; w.close()


def test_code_scope_shows_its_whole_words():
    app = QApplication.instance() or QApplication([])
    from khervecad.mainwindow import MainWindow
    w = MainWindow(); w.show(); app.processEvents()
    box = w.builder.code_scope
    need = max(box.fontMetrics().horizontalAdvance(box.itemText(i))
               for i in range(box.count()))
    assert box.sizeHint().width() > need
    w._dirty = False; w.close()
