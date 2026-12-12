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
    w.resize(1900, 900)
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


def test_a_half_screen_window_shows_the_usual_tabs_whole(app):
    """The user's half-screen window, the usual seven tabs: all whole,
    from the left of their bar."""
    from PyQt5.QtCore import QSettings
    from khervecad import ribbon_tabs, toolbar_style
    from khervecad.mainwindow import MainWindow
    s = QSettings("Kherve", "KherveCAD")
    s.remove(ribbon_tabs.SETTING)             # the usual tabs
    w = MainWindow()
    try:
        w.resize(1000, 900)
        toolbar_style.apply(w, "SolidWorks", remember=False)
        w.show()
        QTest.qWait(200)
        tabs = w.ribbon.tabs
        shown = [i for i in range(tabs.count()) if tabs.isTabVisible(i)]
        assert len(shown) == 7
        assert tabs.isVisible() and tabs.tabRect(shown[0]).x() == 0
        assert tabs.width() >= tabs.tabRect(shown[-1]).right()
    finally:
        s.setValue(ribbon_tabs.SETTING, "none")
        w._dirty = False
        w.close()


def test_a_narrow_window_never_cuts_a_tab(win):
    """Squeezed, Qt scrolled the tabs and drew the first part-way along
    its bar ("‹Sur" cut at the end); the bar keeps the width of its tabs
    and the search box goes behind the row's chevron instead."""
    from khervecad import ribbon_tabs
    tabs = win.ribbon.tabs
    shown = [i for i in range(tabs.count()) if tabs.isTabVisible(i)]
    assert tabs.tabRect(shown[0]).x() == 0
    assert tabs.width() >= tabs.tabRect(shown[-1]).right()
    # a tab hidden and shown again resizes the bar
    before = tabs.width()
    ribbon_tabs.set_shown(win.ribbon, "build", False)
    QTest.qWait(100)
    assert tabs.width() < before
    ribbon_tabs.set_shown(win.ribbon, "build", True)
    QTest.qWait(100)
    assert tabs.width() == before
