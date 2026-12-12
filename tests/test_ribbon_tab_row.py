# KherveCAD — GPL-3.0-or-later
"""The SolidWorks top row (2026-12-12, the user: "the tabs are all
centered ... they should be on the left next to the undo redo"): the
tabs start at the left of their bar whatever the platform style says
(macOS centres a QTabBar's tabs), and in a narrow window the search box
gives up width before the tabs are cut."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("KHERVECAD_DISABLE_ENGINE", "1")

from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QStyle


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def win(app):
    from khervecad import toolbar_style
    from khervecad.mainwindow import MainWindow
    w = MainWindow()
    w.resize(1000, 900)
    toolbar_style.apply(w, "SolidWorks", remember=False)
    w.show()
    QTest.qWait(200)
    yield w
    w._dirty = False
    w.close()


def test_the_tabs_sit_left_next_to_undo(win):
    from PyQt5.QtCore import Qt
    tabs = win.ribbon.tabs
    # its own style, so the macOS one (tabs centred) cannot decide (the
    # stylesheet wraps it, so look at the one kept)
    assert type(tabs._left_style).__name__ == "LeftTabs"
    assert tabs._left_style.styleHint(QStyle.SH_TabBar_Alignment) == \
        int(Qt.AlignLeft)
    assert tabs.style().styleHint(QStyle.SH_TabBar_Alignment) == \
        int(Qt.AlignLeft)
    rebuild = max(b.geometry().right() for b in
                  tabs.parentWidget().children()
                  if hasattr(b, "geometry") and b is not tabs
                  and b.geometry().right() < tabs.geometry().x())
    assert tabs.geometry().x() - rebuild < 12           # right after it


def test_a_narrow_window_shrinks_the_search_before_the_tabs(win):
    search = win.ribbon.search
    assert search.width() < 220
    assert win.ribbon.tabs.width() > 480
