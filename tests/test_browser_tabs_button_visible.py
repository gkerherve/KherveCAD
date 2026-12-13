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
