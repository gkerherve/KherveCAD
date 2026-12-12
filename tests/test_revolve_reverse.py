# KherveCAD - easy CAD GUI on the OpenSCAD engine.
# Copyright (C) 2026 Gwilherm Kerherve. GPL-3.0-or-later; see LICENSE.
"""Reverse direction of a Revolved Boss (2026-12-12, the EL bracket's
top bend: a 90 degree revolve swept INTO the strip, toward +y, and
nothing turned it the other way — SolidWorks' Revolve has Reverse
Direction). The arrow's right-click menu has it, for a revolve AND an
extrude."""

import pytest
from PyQt5.QtWidgets import QApplication


@pytest.fixture(scope="session")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def win(app):
    from khervecad.mainwindow import MainWindow
    w = MainWindow()
    w.show()
    QApplication.processEvents()
    yield w
    w._dirty = False
    w.close()


def _span(obj, node):
    from khervecad import mesh
    tris = mesh.transform_mesh(mesh.ancestor_matrix(node, {}, stop=obj),
                               mesh.tessellate(node, {}))
    return [(min(v[i] for t in tris for v in t),
             max(v[i] for t in tris for v in t)) for i in range(3)]


def _quarter(win):
    from khervecad import revolve_feature
    win._interface_style = "SolidWorks"
    m = win.model
    obj = m.add_node("component", {}, name="Bend")
    r = m.add_node("rect", dict(x=0, y=6, width=40, height=6),
                   parent=obj, name="Profile")
    axis = m.add_node("line", dict(x1=0, y1=0, x2=40, y2=0, width=0.2),
                      parent=obj, name="Axis")
    axis.params["modifier"] = "%"
    tool = revolve_feature.revolve(win, [r])
    m.set_param(tool, "angle", 90.0)
    top = tool
    while top.parent is not obj:
        top = top.parent
    return obj, tool


def _action(menu, text):
    return next((a for a in menu.actions() if text in a.text()), None)


def test_the_revolve_arrow_menu_reverses_the_sweep(win):
    from khervecad import drag_feature
    obj, tool = _quarter(win)
    top = tool
    while top.parent is not obj:
        top = top.parent
    _x, _y, (z0, z1) = _span(obj, top)
    first = 1 if z1 > 1 else -1          # which way it swept
    drag_feature.start(win, tool)
    menu = drag_feature.arrow_menu(win, win.view3d.edit_tool)
    act = _action(menu, "Reverse direction")
    assert act is not None
    act.trigger()
    QApplication.processEvents()
    top = tool
    while top.parent is not obj:
        top = top.parent
    _x, (y0, y1), (z0, z1) = _span(obj, top)
    # the same quarter ring, on the other side of the sketch plane
    assert abs(y1 - 12) < 0.3 and abs(y0) < 0.3
    if first > 0:
        assert z1 < 0.3 and abs(z0 + 12) < 0.3
    else:
        assert z0 > -0.3 and abs(z1 - 12) < 0.3
    # and back again
    act = _action(drag_feature.arrow_menu(win, win.view3d.edit_tool),
                  "Reverse direction")
    act.trigger()
    QApplication.processEvents()
    top = tool
    while top.parent is not obj:
        top = top.parent
    _x, _y, (z0, z1) = _span(obj, top)
    assert (z1 > 1) == (first > 0)


def test_the_extrude_arrow_menu_reverses_too(win):
    from khervecad import drag_feature
    m = win.model
    obj = m.add_node("component", {}, name="Plate")
    r = m.add_node("rect", dict(x=0, y=0, width=10, height=10), parent=obj)
    ext = m.wrap_nodes([r], "linear_extrude")
    m.set_param(ext, "height", 5.0)
    drag_feature.start(win, ext)
    act = _action(drag_feature.arrow_menu(win, win.view3d.edit_tool),
                  "Reverse direction")
    assert act is not None
    act.trigger()
    QApplication.processEvents()
    assert drag_feature.reversed_of(ext) is not None
