# KherveCAD — GPL-3.0-or-later
"""A long Properties label wraps onto several lines and its row grows
to show them all (2026-12-12, the user: "Total angle (°, 360 = one
turn)" was cut to "Total angle (°, 360 = one" with the rest clipped)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5.QtCore import QRect, Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import (QApplication, QFormLayout, QLabel, QLineEdit,
                             QWidget)


def test_a_three_line_label_is_shown_whole():
    app = QApplication.instance() or QApplication([])
    from khervecad import properties
    w = QWidget()
    form = QFormLayout(w)
    form.addRow("Instances", QLineEdit("4"))
    form.addRow("Total angle (°, 360 = one turn)", QLineEdit("360"))
    properties.wrap_labels(form)
    w.resize(260, 200)
    w.show()
    QTest.qWait(50)
    label = form.itemAt(1, QFormLayout.LabelRole).widget()
    assert isinstance(label, QLabel)
    need = label.fontMetrics().boundingRect(
        QRect(0, 0, label.width(), 10000), Qt.TextWordWrap,
        label.text()).height()
    assert label.fontMetrics().boundingRect(
        QRect(0, 0, label.width(), 10000), Qt.TextWordWrap,
        label.text()).height() > label.fontMetrics().height() * 2
    assert label.height() >= need
    w.close()
