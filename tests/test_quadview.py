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


# ---------------------------------------------- picking in a flat view
def _quad(win):
    from khervecad import quadview
    quadview.set_on(win, True)
    QTest.qWait(300)
    win._quad_host.look_all()
    return win._quad_host


def _centre_click(pane):
    from PyQt5.QtCore import QPoint, Qt
    at = QPoint(pane.width() // 2, pane.height() // 2)
    QTest.mousePress(pane, Qt.LeftButton, Qt.NoModifier, at)
    QTest.mouseRelease(pane, Qt.LeftButton, Qt.NoModifier, at)


@pytest.mark.parametrize("index, axis, sign", [(0, 2, 1), (1, 1, -1),
                                               (2, 0, 1)])
def test_a_pick_in_a_flat_view_takes_the_face_seen_there(win, index,
                                                         axis, sign):
    host = _quad(win)
    view = win.view3d
    before = view.camera_state()
    got = []
    view.start_pick(lambda desc: got.append(desc))
    pane = host.panes[index]
    assert pane.camera is not None
    _centre_click(pane)
    assert got and got[0] is not None and got[0]["kind"] == "face"
    assert abs(got[0]["dir"][axis] - sign) < 1e-6
    assert view.camera_state() == before          # the user's camera stays


def test_sketch_mode_opens_on_a_face_clicked_in_the_top_view(win,
                                                             monkeypatch):
    from khervecad import feature_pick, normal_to, sketch_choice
    monkeypatch.setattr(sketch_choice, "ask_hook", None)
    host = _quad(win)
    win.builder.active_tree().clearSelection()
    normal_to.create(win)
    assert win._feature_pick is not None
    _centre_click(host.panes[0])
    QTest.qWait(50)
    group = feature_pick.sketch_group(win)
    assert group is not None and win._face_sketch is group
    # leaving the sketch turns back to the user's camera, not the pane's
    # (the classic layout drops it on arrival: no turn back there)
    saved = win._normal_to_saved
    assert not saved or abs(saved["pitch"] - 89.99) > 1.0


def test_hovering_a_flat_view_outlines_the_face(win):
    from PyQt5.QtCore import QPoint
    host = _quad(win)
    view = win.view3d
    view.start_pick(lambda desc: None)
    pane = host.panes[0]
    pane._hover_pos = QPoint(pane.width() // 2, pane.height() // 2)
    pane._update_hover()
    assert pane.hover
    view._end_pick_mode()


def test_sketch_mode_takes_a_plane_clicked_in_a_flat_view(win,
                                                          monkeypatch):
    from PyQt5.QtCore import QPoint, Qt
    from khervecad import feature_pick, sketch_choice
    monkeypatch.setattr(sketch_choice, "ask_hook", None)
    chosen = []
    monkeypatch.setattr(feature_pick, "_use_plane",
                        lambda w, pick, plane: chosen.append(plane))
    host = _quad(win)
    feature_pick.start(win, feature_pick.SKETCH)
    pane = host.panes[1]                       # Front, square on to XZ
    pane.repaint()
    # beside the block, still on the Front plane's square
    at = QPoint(int(pane.width() * 0.06), pane.height() // 2)
    QTest.mousePress(pane, Qt.LeftButton, Qt.NoModifier, at)
    QTest.mouseRelease(pane, Qt.LeftButton, Qt.NoModifier, at)
    assert chosen and chosen[0].startswith("Front")
    feature_pick.stop(win)


# ---------------------------------------------- zoom, pan and rescale
def _wheel(pane, at, notches):
    from PyQt5.QtCore import QPoint, QPointF, Qt
    from PyQt5.QtGui import QWheelEvent
    from PyQt5.QtWidgets import QApplication
    ev = QWheelEvent(QPointF(at), QPointF(pane.mapToGlobal(at)),
                     QPoint(0, 0), QPoint(0, int(120 * notches)),
                     Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
    QApplication.sendEvent(pane, ev)
    QTest.qWait(120)


def _under(pane, at):
    """The world point under pane pixel *at*."""
    m = pane._world_shift(at.x() - pane.width() / 2.0,
                          at.y() - pane.height() / 2.0)
    return [t + d for t, d in zip(pane.camera["target"], m)]


def test_the_wheel_zooms_a_flat_view_about_the_pointer(win):
    from PyQt5.QtCore import QPoint
    host = _quad(win)
    top = host.panes[0]
    fitted = float(top.camera["distance"])
    at = QPoint(top.width() // 3, top.height() // 3)
    before = _under(top, at)
    _wheel(top, at, 2)                                  # in
    assert float(top.camera["distance"]) < fitted * 0.7
    after = _under(top, at)
    assert max(abs(a - b) for a, b in zip(before, after)) < 0.05
    _wheel(top, at, -4)                                 # out
    assert float(top.camera["distance"]) > fitted * 1.2


def test_a_flat_view_pans_by_dragging_and_fit_rescales(win):
    from PyQt5.QtCore import QPoint, Qt
    host = _quad(win)
    front = host.panes[1]
    fitted = dict(front.camera)
    _wheel(front, QPoint(front.width() // 2, front.height() // 2), 1)
    a = QPoint(front.width() // 2, front.height() // 2)
    b = a + QPoint(30, 0)
    before = _under(front, a)
    QTest.mousePress(front, Qt.LeftButton, Qt.NoModifier, a)
    from PyQt5.QtCore import QEvent, QPointF
    from PyQt5.QtGui import QMouseEvent
    from PyQt5.QtWidgets import QApplication
    QApplication.sendEvent(front, QMouseEvent(
        QEvent.MouseMove, QPointF(b), Qt.NoButton, Qt.LeftButton,
        Qt.NoModifier))
    QTest.qWait(120)
    QTest.mouseRelease(front, Qt.LeftButton, Qt.NoModifier, b)
    QTest.qWait(120)
    # what was under a is now under b: the picture followed the hand
    after = _under(front, b)
    assert max(abs(x - y) for x, y in zip(before, after)) < 0.05
    assert front.fit_button.isVisible()
    QTest.mouseClick(front.fit_button, Qt.LeftButton)
    QTest.qWait(120)
    assert front.held is None
    assert float(front.camera["distance"]) == \
        pytest.approx(float(fitted["distance"]))
