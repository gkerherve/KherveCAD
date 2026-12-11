# KherveCAD — GPL-3.0-or-later. See LICENSE.
"""A click that misses the part ended a many-click pick (the thimble's
fillet: a click exactly on a bore's rim went through the hole and the
fillet stopped taking edges). The fillet's pick now ignores a miss; the others (planes) still read it."""
from PyQt5.QtWidgets import QApplication

from khervecad.mainwindow import MainWindow


def _window():
    QApplication.instance() or QApplication([])
    w = MainWindow()
    w.resize(1200, 800)
    w.show()
    QApplication.processEvents()
    return w


def test_a_miss_keeps_a_many_click_pick_armed():
    w = _window()
    v = w.view3d
    got = []
    v.start_pick(lambda desc: got.append(desc), done=True,
                 ignore_miss=True)
    v._run_pick(2, 2)                       # empty corner: no part there
    assert got == [] and v._pick_cb is not None
    v.cancel_pick()                         # Done / Esc still finish
    assert got == [None] and v._pick_cb is None
    w._dirty = False
    w.close()


def test_other_picks_still_hear_a_miss():
    w = _window()
    v = w.view3d
    got = []
    v.start_pick(lambda desc: got.append(desc))
    v._run_pick(2, 2)
    assert got == [None] and v._pick_cb is None
    w._dirty = False
    w.close()


def test_a_fillet_pick_keeps_the_view_bar():
    """Edges are reached by turning and zooming: the bottom bar (view
    cube, zooms) stays while a fillet pick runs."""
    w = _window()
    v = w.view3d
    v.start_pick(lambda desc: None, done=True, ignore_miss=True,
                 keep_nav=True)
    assert v.nav_bar.isVisible()
    v.cancel_pick()
    v.start_pick(lambda desc: None)
    assert not v.nav_bar.isVisible()
    v.cancel_pick()
    w._dirty = False
    w.close()
