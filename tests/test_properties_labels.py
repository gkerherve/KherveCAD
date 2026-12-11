# KherveCAD — GPL-3.0-or-later. See LICENSE.
"""Long field labels wrap in the narrow Properties column (2026-12-11:
"Arc bulge (0 = straight)" took half the panel and squeezed its field)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt5.QtWidgets import QApplication, QFormLayout, QLabel


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_a_long_label_wraps_and_a_short_one_does_not(app):
    from khervecad.mainwindow import MainWindow
    win = MainWindow()
    try:
        line = win.model.add_node("line", parent=win.model.root)
        win.properties.set_node(line)
        labels = {lab.text(): lab for lab in
                  win.properties.findChildren(QLabel) if lab.text()}
        bulge = next(lab for t, lab in labels.items()
                     if t.startswith("Arc bulge"))
        assert bulge.wordWrap()
        assert bulge.maximumWidth() <= 96
        assert not labels["X1"].wordWrap()
    finally:
        win._dirty = False
        win.close()
