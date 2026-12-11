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


def _circle_nodes(model):
    out = []

    def walk(n):
        for c in n.children:
            if c.type == "circle" and "Reference" not in c.name:
                out.append(c)
            walk(c)
    walk(model.root)
    return out


def test_a_plane_click_never_lands_on_a_face_in_front(setup):
    """The bird house's pole: the Top plane click took the house's right
    wall, and the pole was sketched on it, running sideways."""
    win, ex = setup
    ex.execute("apply_code", {"code": "translate([-6, -7.5, 0]) "
                              "cube([12, 15, 16]);", "mode": "replace"})
    QTest.qWait(50)
    out = ex.execute("mouse_script", {"speed": 0, "picture": False, "steps": [
        {"do": "view", "name": "Isometric"}, {"do": "fit"},
        {"do": "tab", "name": "Sketch"}, {"do": "press",
                                          "button": "create_sketch"},
        {"do": "click", "in": "3d", "plane": "Top"},
        {"do": "press", "button": "circle"},
        {"do": "click", "in": "sketch", "at": [0, 0]},
        {"do": "click", "in": "sketch", "at": [1.5, 0]},
        {"do": "key", "key": "Escape", "in": "sketch"}]})
    assert all(r["ok"] for r in out["steps"]), out["steps"]
    circles = _circle_nodes(win.model)
    assert circles, "no circle drawn"
    b = ex.execute("get_node_bounds", {"node_ids": [circles[-1].id]})
    box = b["nodes"][0]
    assert abs(box["min"][2]) < 1e-6 and abs(box["max"][2]) < 1e-6, box
    assert abs(box["center"][0]) < 1e-6 and abs(box["center"][1]) < 1e-6


def _roof_sketch(win):
    from khervecad.model import CadNode
    pts = [[0.0121, 16.0], [7.6464, 8.3657], [8.0, 8.7192],
           [0.0121, 16.7071], [-8.0, 8.695], [-7.6464, 8.3414]]
    cont = CadNode("union", "S")
    cont.add(CadNode("polygon", "P", dict(
        x=0.0121, y=16.0, points=[[a - 0.0121, b - 16] for a, b in pts])))
    cont.add(CadNode("circle", "Reference point", dict(
        x=0.0, y=0.0, radius=0.25, modifier="%")))
    rows = []
    for i in range(6):
        rows.append({"kind": "diagonal", "refs": [f"0.e{i}"]})
        rows.append({"kind": "perpendicular",
                     "refs": [f"0.e{(i + 5) % 6}", f"0.e{i}"]})
    rows += [{"kind": "point_line", "refs": ["0.v3", "0.e0"], "value": .5},
             {"kind": "point_line", "refs": ["0.v3", "0.e5"], "value": .5},
             {"kind": "fix", "refs": ["1.c"], "at": [0, 0]},
             {"kind": "vdistance", "refs": ["0.v0", "1.c"], "value": 16},
             {"kind": "hdistance", "refs": ["0.v2", "1.c"], "value": 8},
             {"kind": "hdistance", "refs": ["0.v4", "1.c"], "value": 8}]
    cont.params["constraints"] = rows
    return cont


def test_a_free_apex_is_not_called_fully_constrained(app):
    """The roof's apex could still slide sideways; noise in the forward
    differences was counted as a held direction."""
    from khervecad import sketch_constraints as sc
    cont = _roof_sketch(None)
    report = sc.solve(cont, write=False)
    assert report["ok"] and report["dof"] == 1, report


def test_dimensions_to_the_origin_survive_the_extrude(app):
    """Every dimension between a shape and the origin's Reference point
    was dropped when the shape went into its Linear extrude."""
    from khervecad import sketch_constraints as sc
    from khervecad.model import DocumentModel
    m = DocumentModel()
    cont = _roof_sketch(None)
    m.root.add(cont)
    poly = cont.children[0]
    ext = m.wrap_nodes([poly], "linear_extrude")
    kinds = [r["kind"] for r in ext.params["constraints"]]
    assert kinds.count("hdistance") == 2 and "vdistance" in kinds, kinds
    assert "fix" in kinds
    assert any(c.name == "Reference point" for c in ext.children)
    assert sc.solve(ext, write=False)["ok"]


def test_vertical_takes_two_points(setup):
    """A first point picked made the Vertical tool finish at once, as if
    it were a line, and it was refused."""
    win, ex = setup
    out = ex.execute("mouse_script", {"speed": 0, "picture": False, "steps": [
        {"do": "tab", "name": "Sketch"},
        {"do": "press", "button": "create_sketch"},
        {"do": "click", "in": "3d", "plane": "Front"},
        {"do": "frame", "rect": [-10, -2, 20, 14]},
        {"do": "press", "button": "polygon"}] +
        [{"do": "click", "in": "sketch", "at": p}
         for p in ([0, 8], [4, 2], [5, 3], [0.4, 9], [-5, 3], [-4, 2],
                   [0, 8])] + [
        {"do": "key", "key": "Escape", "in": "sketch"},
        {"do": "press", "button": "con_vertical"},
        {"do": "click", "in": "sketch",
         "on": {"shape": "Polygon 1", "entity": "v3"}},
        {"do": "click", "in": "sketch",
         "on": {"shape": "Polygon 1", "entity": "v0"}}]})
    assert all(r["ok"] for r in out["steps"]), out["steps"]
    poly = next(n for n in win.model.root.walk() if n.type == "polygon")
    kinds = [r["kind"] for r in poly.parent.params.get("constraints", [])]
    assert "vertical" in kinds, (kinds, out["steps"][-2:])
    pts = [[a + poly.params["x"], b + poly.params["y"]]
           for a, b in poly.params["points"]]
    assert abs(pts[3][0] - pts[0][0]) < 1e-4


def test_smart_dimension_clicks_follow_the_shape(setup):
    """Each value moves the rectangle, so a typed spot for the next pick
    missed its edge; on: {shape, entity} is read at click time."""
    win, ex = setup
    out = ex.execute("mouse_script", {"speed": 0, "picture": False, "steps": [
        {"do": "tab", "name": "Sketch"},
        {"do": "press", "button": "create_sketch"},
        {"do": "click", "in": "3d", "plane": "Front"},
        {"do": "frame", "rect": [-12, -4, 24, 24]},
        {"do": "press", "button": "rect"},
        {"do": "click", "in": "sketch", "at": [-5, 1]},
        {"do": "click", "in": "sketch", "at": [5, 17]},
        {"do": "key", "key": "Escape", "in": "sketch"},
        {"do": "values", "list": ["10.5", "16.5"]},
        {"do": "press", "button": "con_dimension"},
        {"do": "click", "in": "sketch",
         "on": {"shape": "Rectangle 1", "entity": "e2"}},
        {"do": "click", "in": "sketch", "at": [0, 20]},
        {"do": "click", "in": "sketch",
         "on": {"shape": "Rectangle 1", "entity": "e1"}},
        {"do": "click", "in": "sketch", "at": [9, 9]}]})
    assert all(r["ok"] for r in out["steps"]), out["steps"]
    rect = next(n for n in win.model.root.walk() if n.type == "rect")
    assert abs(rect.params["width"] - 10.5) < 1e-6
    assert abs(rect.params["height"] - 16.5) < 1e-6


def test_extrude_opens_its_window_on_the_sketch_just_left(setup,
                                                         monkeypatch):
    """Two Esc left the sketch with nothing selected, and Extruded Boss
    asked for a click on a region; SolidWorks keeps the finished sketch
    selected and opens the Extrude window on it (the user)."""
    from khervecad import sketch_choice
    monkeypatch.setattr(sketch_choice, "ask_hook", None)   # the real bar
    win, ex = setup
    steps = [
        {"do": "tab", "name": "Sketch"},
        {"do": "press", "button": "create_sketch"},
        {"do": "click", "in": "3d", "plane": "Front"},
        {"do": "frame", "rect": [-12, -4, 24, 24]},
        {"do": "press", "button": "rect"},
        {"do": "click", "in": "sketch", "at": [-5, 1]},
        {"do": "click", "in": "sketch", "at": [5, 9]},
        {"do": "key", "key": "Escape", "in": "sketch"},
        {"do": "key", "key": "Escape", "in": "sketch"},
        {"do": "tab", "name": "Features"}]
    out = ex.execute("mouse_script", {"speed": 0, "picture": False,
                                      "steps": steps})
    assert all(r["ok"] for r in out["steps"]), out["steps"]
    win.builder.active_tree().clearSelection()     # as after a Stop
    out = ex.execute("mouse_script", {"speed": 0, "picture": False, "steps": [
        {"do": "press", "button": "linear_extrude"},
        {"do": "type", "field": "height", "text": "4"},
        {"do": "ok"}]})
    assert all(r["ok"] for r in out["steps"]), out["steps"]
    ext = [n for n in win.model.root.walk() if n.type == "linear_extrude"]
    assert len(ext) == 1 and abs(float(ext[0].params["height"]) - 4) < 1e-6
