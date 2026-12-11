# KherveCAD — GPL-3.0-or-later
"""What the Winter Bird House (Too Tall Toby 26-WF-04), built by mouse
on 2026-12-11, found wrong in kCAD."""
import math
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("KHERVECAD_DISABLE_ENGINE", "1")

from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def setup(app):
    from khervecad import toolbar_style
    from khervecad.mainwindow import MainWindow
    from khervecad.mcp_tools import McpToolExecutor
    win = MainWindow()
    win.resize(1600, 960)
    toolbar_style.apply(win, "SolidWorks", remember=False)
    win.show()
    QTest.qWait(200)
    yield win, McpToolExecutor(win)
    win._dirty = False
    win.close()


def test_an_extruded_circle_refines_for_true_circles(app):
    """The Ø3 pole came out 0.16 % light: a circle inside an extrusion
    kept its own 64 sides whatever $fn the true-circle mass asked."""
    from khervecad import analysis, mesh, scadparse
    root = scadparse.parse_scad(
        "linear_extrude(height=20) circle(r=1.5);")[0]
    ids = {n.id for n in root.walk() if n is not root}
    v = [analysis.mass_properties(analysis.united(
        mesh.selected_world_tris(root, ids, fn=fn, whole=True)))["volume"]
        for fn in (128, 256)]
    assert v[0] != v[1]
    true = v[1] + (v[1] - v[0]) / 3
    assert true == pytest.approx(math.pi * 1.5 ** 2 * 20, rel=1e-6)


def test_a_hexagon_stays_a_hexagon(app):
    from khervecad import analysis, mesh, scadparse
    root = scadparse.parse_scad(
        "linear_extrude(height=1) circle(r=1, $fn=6);")[0]
    ids = {n.id for n in root.walk() if n is not root}
    vol = analysis.mass_properties(analysis.united(
        mesh.selected_world_tris(root, ids, fn=256, whole=True)))["volume"]
    assert vol == pytest.approx(1.5 * math.sqrt(3), rel=1e-4)


def test_the_first_sketch_of_a_document_comes_back_framed(setup):
    """Its camera was the empty document's: framed on the way back."""
    from khervecad import normal_to
    win, ex = setup
    v = win.view3d
    saved = dict(yaw=-65.0, pitch=35.0, projection="Perspective",
                 target=[0, 0, 0], distance=160.0, empty=True)
    ex.execute("apply_code", {"code": "cube([900, 400, 400]);",
                              "mode": "replace"})
    QTest.qWait(50)
    goal = normal_to._return_goal(v, saved)
    assert goal["distance"] > 1000          # framed, not kept at 160


def test_a_new_front_sketch_does_not_join_a_used_one(setup):
    """The roof's polygon landed in the peg's Front sketch, which
    already held its extrusion."""
    win, _ex = setup
    scene = win.view2d.scene()
    scene.plane = "Front (XZ)"
    first = scene._sketch_group(None)
    win.model.add_node("circle", dict(x=0, y=4, radius=1), parent=first)
    assert scene._sketch_group(None) is first      # still being drawn
    circle = first.children[0]
    win.model.wrap_nodes([circle], "linear_extrude")
    assert scene._sketch_group(None) is not first  # used: a new one


def test_render_view_takes_a_view_name(setup):
    _win, ex = setup
    ex.execute("apply_code", {"code": "cube([10, 20, 30]);",
                              "mode": "replace"})
    out = ex.execute("render_view", {"view": "Front"})
    assert "error" not in out and out.get("view") == "3d"


def test_a_click_on_a_hidden_point_is_refused_then_the_view_turns(setup):
    """A click on the front face from behind picked the right wall."""
    win, ex = setup
    ex.execute("apply_code", {"code": "translate([-6, -7.5, 0]) "
                              "cube([12, 15, 10]);", "mode": "replace"})
    QTest.qWait(50)
    out = ex.execute("mouse_script", {"speed": 0, "picture": False,
                                      "steps": [{"do": "view",
                                                 "name": "Back"},
                                                {"do": "fit"}]})
    assert all(r["ok"] for r in out["steps"]), out["steps"]
    out = ex.execute("mouse_script", {"speed": 0, "picture": False,
                                      "steps": [{"do": "click", "in": "3d",
                                                 "world": [3, -7.5, 4]}]})
    assert "hidden" in out["steps"][0]["error"]
    out = ex.execute("mouse_script", {"speed": 0, "picture": False,
                                      "steps": [{"do": "view",
                                                 "name": "Front"},
                                                {"do": "fit"},
                                                {"do": "click", "in": "3d",
                                                 "world": [3, -7.5, 4]}]})
    assert all(r["ok"] for r in out["steps"]), out["steps"]


def test_a_greyed_depth_says_which_choice_greys_it(setup):
    from khervecad import mouse_script
    win, _ex = setup
    p = mouse_script.Player(win, 0, show_pointer=False)
    try:
        assert p._why_greyed() == ""                # no window open
    finally:
        p.close()
