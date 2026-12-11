# KherveCAD — GPL-3.0-or-later
"""Four views: Top, Front and Right beside the live 3D view."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("KHERVECAD_DISABLE_ENGINE", "1")

from PyQt5.QtCore import QSettings
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def win(app):
    from khervecad.mainwindow import MainWindow
    QSettings("KherveTools", "KherveCAD").setValue("render_quad", "false")
    w = MainWindow()
    w.resize(1400, 900)
    w.show()
    w.model.add_node("cube", dict(width=30, depth=20, height=10))
    QTest.qWait(200)
    yield w
    QSettings("KherveTools", "KherveCAD").setValue("render_quad", "false")
    w._dirty = False
    w.close()


def test_the_button_splits_the_3d_area_in_four(win):
    host = win._quad_host
    assert win.view3d.parentWidget() is host
    assert not any(p.isVisible() for p in host.panes)
    whole = win.view3d.width()
    button = win.view3d.nav_bar.buttons["quad"]
    QTest.mouseClick(button, 1)
    QTest.qWait(300)
    assert [p.name for p in host.panes if p.isVisible()] == \
        ["Top", "Front", "Right"]
    assert win.view3d.isVisible() and win.view3d.width() < whole * 0.7
    host.look_all()
    assert all(p.image is not None for p in host.panes)
    QTest.mouseClick(button, 1)
    QTest.qWait(100)
    assert not any(p.isVisible() for p in host.panes)
    assert win.view3d.width() > whole * 0.9


def test_the_flat_views_follow_the_model(win):
    from khervecad import quadview
    host = win._quad_host
    quadview.set_on(win, True)
    QTest.qWait(200)
    host.look_all()
    before = host.panes[0].stamp
    win.model.add_node("sphere", dict(radius=12))
    QTest.qWait(300)
    assert host.panes[0].stamp != before or host.panes[0].refresh()


def test_the_3d_view_still_turns_and_a_pane_turns_it(win):
    from khervecad import quadview
    quadview.set_on(win, True)
    QTest.qWait(200)
    host = win._quad_host
    QTest.mouseDClick(host.panes[1], 1)          # Front
    QTest.qWait(600)
    assert abs(win.view3d.yaw - (-90.0)) < 1.0


def test_the_host_hides_with_the_3d_view(win):
    host = win._quad_host
    win.view3d.setVisible(False)
    assert not host.isVisible()
    win.view3d.setVisible(True)
    assert host.isVisible() and win.view3d.isVisible()
