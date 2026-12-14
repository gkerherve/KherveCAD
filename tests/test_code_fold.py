# SPDX-License-Identifier: GPL-3.0-or-later
"""Code folding: a click on a { line's triangle hides its block."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt5.QtCore import QPoint, Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

CODE = """module part() {
    difference() {
        cube(10);
        sphere(6);
    }
}
part();
"""


def test_ranges():
    from khervecad import code_fold
    r = code_fold.ranges(CODE.split("\n"))
    assert r == {0: 5, 1: 4}


def test_click_folds_and_unfolds():
    app = QApplication.instance() or QApplication([])
    from khervecad.treepanel import CodeView
    v = CodeView(); v.resize(500, 300); v.show(); app.processEvents()
    v.set_code(CODE); app.processEvents()
    doc = v.document()
    y = v.blockBoundingGeometry(doc.findBlockByNumber(1)).translated(
        v.contentOffset()).center().y()
    QTest.mouseClick(v._gutter, Qt.LeftButton, pos=QPoint(5, int(y)))
    assert not doc.findBlockByNumber(2).isVisible()
    assert doc.findBlockByNumber(4).isVisible()          # the closing }
    v.set_code(CODE)                                     # survives a rewrite
    assert not doc.findBlockByNumber(2).isVisible()
    v.folding.unfold_all()
    assert all(doc.findBlockByNumber(n).isVisible() for n in range(7))
    v.folding.fold_all()
    assert not doc.findBlockByNumber(1).isVisible()
    v.close()
