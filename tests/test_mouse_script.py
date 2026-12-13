# KherveCAD — GPL-3.0-or-later
"""mouse_script: a feature built by a list of real clicks in the window
(the pointer presses the buttons, draws, types the sizes, presses OK)."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("KHERVECAD_DISABLE_ENGINE", "1")

from PyQt5.QtCore import QRectF
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

BOSS = [
    {"do": "tab", "name": "Sketch"},
    {"do": "press", "button": "create_sketch"},
    {"do": "click", "in": "3d", "plane": "Top"},
    {"do": "frame", "rect": [-70, -45, 140, 90]},
    {"do": "press", "button": "rect_center"},
    {"do": "click", "in": "sketch", "at": [0, 0]},
    {"do": "click", "in": "sketch", "at": [44, 25]},
    {"do": "values", "list": ["88", "50"]},
    {"do": "press", "button": "con_dimension"},
    {"do": "click", "in": "sketch", "at": [-20, 25]},
    {"do": "click", "in": "sketch", "at": [-20, 36]},
    {"do": "click", "in": "sketch", "at": [44, -10]},
    {"do": "click", "in": "sketch", "at": [56, -10]},
    {"do": "key", "key": "Escape", "in": "sketch"},
    {"do": "tab", "name": "Features"},
    {"do": "press", "button": "linear_extrude"},
    {"do": "type", "field": "height", "text": "18"},
    {"do": "ok"},
    {"do": "fit"},
]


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


def test_a_dimensioned_boss_is_built_by_clicks(setup):
    _win, ex = setup
    out = ex.execute("mouse_script", {"steps": BOSS, "speed": 0})
    assert out["completed"], out.get("stopped")
    assert out["ran"] == len(BOSS)
    notes = [n for r in out["steps"] for n in r.get("notes", [])
             if n.startswith("typed")]
    assert notes == ["typed 88", "typed 50"]
    volume = ex.execute("mass_properties", {})["volume_mm3"]
    assert volume == pytest.approx(88 * 50 * 18, rel=1e-6)
    assert all(r["how"] == "clicked" for r in out["steps"]
               if r["do"] == "press")


def test_without_steps_it_describes_the_screen(setup):
    _win, ex = setup
    out = ex.execute("mouse_script", {})
    tabs = [t for bar in out["screen"]["tabs"] for t in bar["tabs"]]
    assert "Features" in tabs and "Sketch" in tabs
    assert out["screen"]["on_screen"]["3d"]
    assert "steps" not in out


def test_the_tool_window_is_listed_once_open(setup):
    _win, ex = setup
    out = ex.execute("mouse_script", {"steps": BOSS[:-3], "speed": 0})
    assert out["completed"], out.get("stopped")
    windows = out["screen"]["tool_windows"]
    assert windows and "height" in windows[0]["fields"]
    done = ex.execute("mouse_script", {"speed": 0, "steps": [
        {"do": "type", "field": "height", "text": "30"}, {"do": "ok"}]})
    assert done["completed"]
    assert ex.execute("mass_properties", {})["volume_mm3"] == \
        pytest.approx(88 * 50 * 30, rel=1e-6)


def test_it_stops_at_a_step_that_cannot_be_done(setup):
    _win, ex = setup
    out = ex.execute("mouse_script", {"speed": 0, "steps": [
        {"do": "tab", "name": "Features"},
        {"do": "press", "button": "no_such_tool"},
        {"do": "tab", "name": "Sketch"}]})
    assert not out["completed"] and out["ran"] == 2
    assert "no button called" in out["steps"][1]["error"]
    assert "step 2" in out["stopped"]


def test_a_click_that_does_nothing_can_be_made_to_fail(setup):
    _win, ex = setup
    out = ex.execute("mouse_script", {"speed": 0, "steps": [
        {"do": "click", "in": "3d", "px": [200, 200],
         "expect": "changed"}]})
    assert not out["completed"]
    assert "nothing changed" in out["steps"][0]["error"]


def test_a_value_box_with_no_value_queued_stops_the_script(setup):
    # it neither hangs nor keeps the size shown (the tire's R30 went in
    # as 32.5 that way): the step fails and says why
    _win, ex = setup
    steps = [s for s in BOSS[:11] if s["do"] != "values"]
    out = ex.execute("mouse_script", {"steps": steps, "speed": 0})
    assert not out["completed"]
    assert "no value queued" in out["steps"][-1]["error"]


def test_values_left_unused_are_reported(setup):
    _win, ex = setup
    steps = BOSS[:4] + [{"do": "values", "list": ["30"]}]
    out = ex.execute("mouse_script", {"steps": steps, "speed": 0})
    assert not out["completed"]
    assert out["steps"][-1]["unused_values"] == ["30"]


def test_the_pointer_is_gone_afterwards(setup):
    from khervecad import mouse_script
    win, ex = setup
    ex.execute("mouse_script", {"steps": BOSS[:2], "speed": 0})
    QApplication.processEvents()
    assert not [w for w in win.findChildren(mouse_script._Pointer)
                if w.isVisible()]


def test_properties_are_typed_into(setup):
    """`prop` types a value into the Properties panel of the selected
    node — here the extrude's depth and one point of a polygon."""
    win, ex = setup
    out = ex.execute("mouse_script", {"speed": 0, "steps": BOSS + [
        {"do": "tree", "name": "Linear extrude 1"},
        {"do": "prop", "field": "height", "text": "20"}]})
    assert out["completed"], out.get("stopped")
    assert ex.execute("mass_properties", {})["volume_mm3"] == \
        pytest.approx(88 * 50 * 20, rel=1e-6)
    bad = ex.execute("mouse_script", {"speed": 0, "steps": [
        {"do": "prop", "field": "no_such", "text": "1"}]})
    assert "Properties has no field" in bad["steps"][0]["error"]


def test_a_cavity_shell_is_turned_outward():
    """csg._outward: Manifold's Mesh64 is read-only, so the reversed
    shell is a new mesh (assigning raised on every body with a closed
    cavity, which broke the Extrude window's Cut on a hollow part)."""
    m = pytest.importorskip("manifold3d")
    import numpy as np
    from khervecad import csg
    cube = m.Manifold.cube([2, 2, 2])
    mesh = cube.to_mesh64()
    hole = m.Manifold(m.Mesh64(
        vert_properties=np.array(mesh.vert_properties, dtype=np.float64,
                                 order="C"),
        tri_verts=np.array(np.asarray(mesh.tri_verts)[:, ::-1],
                           dtype=np.uint64, order="C")))
    assert csg._outward(hole).volume() == pytest.approx(8.0)


def test_a_properties_table_takes_its_plus_and_minus(setup):
    """prop {field, add / remove} presses the table's + / − (a fillet's +
    picks more edges on the model)."""
    win, ex = setup
    node = win.model.add_node("polygon", dict(
        points=[[0, 0], [20, 0], [20, 10], [0, 10]]))
    QApplication.processEvents()
    out = ex.execute("mouse_script", {"speed": 0, "steps": [
        {"do": "tree", "node_id": node.id},
        {"do": "prop", "field": "points", "add": True}]})
    assert out.get("completed"), out
    assert len(node.params["points"]) == 5
    out = ex.execute("mouse_script", {"speed": 0, "steps": [
        {"do": "prop", "field": "points", "remove": True, "row": 4}]})
    assert out.get("completed"), out
    assert len(node.params["points"]) == 4


def test_the_four_views_by_script(setup):
    """views / wheel / drag / fit in a flat pane, and the browser's icon
    tabs by name (2026-12-11: a script could reach neither)."""
    win, ex = setup
    ex.execute("apply_code", {"code": "cube([60, 40, 20]);",
                              "mode": "replace"})
    out = ex.execute("mouse_script", {"speed": 0, "steps": [
        {"do": "tab", "name": "Main"},
        {"do": "views", "four": True},
        {"do": "wheel", "in": "top", "world": [30, 20, 20], "notches": 2},
        {"do": "drag", "in": "front", "from": [30, 0, 10],
         "to": [10, 0, 10]},
    ]})
    assert out.get("completed"), out
    top, front = win._quad_host.panes[0], win._quad_host.panes[1]
    assert top.held is not None and front.held is not None
    out = ex.execute("mouse_script", {"speed": 0, "steps": [
        {"do": "fit", "in": "top"}, {"do": "fit", "in": "front"}]})
    assert out.get("completed"), out
    assert top.held is None and front.held is None
    names = [t["tabs"] for t in out["screen"]["tabs"]]
    assert any("Part" in n and "Main" in n for n in names), names
    ex.execute("mouse_script", {"speed": 0, "steps": [
        {"do": "views", "four": False}]})


def test_ctrl_z_from_behind_undoes(setup):
    """key z + ctrl from a script while kCAD is not the front window:
    the letter went in as text and no shortcut fired (2026-12-11)."""
    win, ex = setup
    win.isActiveWindow = lambda: False
    ex.execute("apply_code", {"code": "cube(10);", "mode": "replace"})
    QTest.qWait(50)
    win.model.add_node("sphere", dict(radius=3))
    QTest.qWait(50)
    assert win.model.undo_stack.canUndo()
    out = ex.execute("mouse_script", {"speed": 0, "steps": [
        {"do": "key", "key": "z", "ctrl": True}]})
    assert out.get("completed"), out
    assert "ran" in " ".join(out["steps"][-1].get("notes", [])), out
    assert not any(n.type == "sphere" for n in win.model.root.walk())


def test_choose_object_picks_the_part_tab_object(setup):
    """A reopened document's Part tab shows "(no object)"; `choose`
    field object picks the part like the drop-down."""
    win, ex = setup
    win.model.new_component("Bracket")
    from khervecad.objecttab import ObjectTab
    tab = win.findChild(ObjectTab)
    r = ex.execute("mouse_script", {"speed": 0, "picture": False, "steps": [
        {"do": "tab", "name": "Part"},
        {"do": "choose", "field": "object", "text": "Bracket"}]})
    assert r["completed"], r
    assert tab.combo.currentText().endswith("Bracket")


def test_press_reaches_the_sketch_bar_by_key(setup):
    """The view bars' tooltips are rich text: `press` finds their
    buttons by key (zoom_in, fit, focus) — to spread a crowded sketch."""
    win, ex = setup
    view = win.view2d
    r = ex.execute("mouse_script", {"speed": 0, "picture": False, "steps": [
        {"do": "tab", "name": "Sketch"},
        {"do": "press", "button": "create_sketch"},
        {"do": "click", "in": "3d", "plane": "Top"}]})
    assert r["completed"], r
    assert view.isVisible()
    before = view.transform().m11()
    r = ex.execute("mouse_script", {"speed": 0, "picture": False, "steps": [
        {"do": "press", "button": "zoom_in"}]})
    assert r["completed"], r
    assert view.transform().m11() > before * 1.1


def test_escape_from_behind_clears_the_selection(setup):
    """Esc on the 3D view from a script while kCAD is behind another
    app: the window's Esc shortcut (stop, else unselect) never ran and a
    selected circle stayed selected (the stool's seat bite, 2026-12-12)."""
    win, ex = setup
    win.isActiveWindow = lambda: False
    ex.execute("apply_code", {"code": "cube(10);", "mode": "replace"})
    QTest.qWait(50)
    cube = next(n for n in win.model.root.walk() if n.type == "cube")
    win.builder.active_tree().select_nodes([cube])
    QTest.qWait(50)
    assert win.builder.active_tree().selected_nodes()
    out = ex.execute("mouse_script", {"speed": 0, "steps": [
        {"do": "key", "key": "Escape", "in": "3d"}]})
    assert out.get("completed"), out
    assert not win.builder.active_tree().selected_nodes()


def test_a_prop_value_is_typed_or_refused(setup):
    """Wheel 25-WC-31 (2026-12-12): {field: radius, value: 4} typed
    NOTHING and answered ok, so a chamfer stayed 2. `value` is taken as
    the text, and a step with no value at all is refused."""
    win, ex = setup
    out = ex.execute("mouse_script", {"speed": 0, "steps": BOSS + [
        {"do": "tree", "name": "Linear extrude 1"},
        {"do": "prop", "field": "height", "value": "21"}]})
    assert out["completed"], out.get("stopped")
    assert ex.execute("mass_properties", {})["volume_mm3"] == \
        pytest.approx(88 * 50 * 21, rel=1e-6)
    bad = ex.execute("mouse_script", {"speed": 0, "steps": [
        {"do": "prop", "field": "height"}]})
    assert "give the value" in bad["steps"][0]["error"]


def test_an_arc_is_clicked_at_its_middle():
    """{shape, entity: 'o'} on an arc (a line with a bulge) clicks the
    arc itself: the tire's R30 had no entity the script knew."""
    from khervecad.model import CadNode
    from khervecad.mouse_script import _arc_middle
    arc = CadNode("line", "Line 4", params=dict(
        x1=125, y1=25, x2=125, y2=0, bulge=-0.218258))
    x, y = _arc_middle(arc, "o")
    assert abs(x - 127.728) < 1e-3 and abs(y - 12.5) < 1e-9
    assert _arc_middle(arc, "p1") is None
    straight = CadNode("line", "Line 1", params=dict(x1=0, y1=0, x2=1, y2=0))
    assert _arc_middle(straight, "") is None


def test_a_click_near_another_point_zooms_instead_of_snapping(setup):
    # zoomed out, a click 3 mm from a line end snapped onto it and drew
    # a line of no length (the tire's (100, 25) corner)
    win, ex = setup
    steps = [
        {"do": "tab", "name": "Sketch"},
        {"do": "press", "button": "create_sketch"},
        {"do": "click", "in": "3d", "plane": "Top"},
        {"do": "frame", "rect": [-400, -250, 800, 500]},
        {"do": "press", "button": "line"},
        {"do": "click", "in": "sketch", "at": [0, 0]},
        {"do": "click", "in": "sketch", "at": [100, 0]},
        {"do": "click", "in": "sketch", "at": [100, 3]},
        {"do": "key", "key": "Escape", "in": "sketch"},
    ]
    out = ex.execute("mouse_script", {"steps": steps, "speed": 0})
    assert out["completed"], out.get("stopped")
    from khervecad.model import CadNode
    lines = [n for n in win.model.root.walk() if n.type == "line"]
    short = [n for n in lines if abs(n.params["x1"] - n.params["x2"]) +
             abs(n.params["y1"] - n.params["y2"]) < 0.5]
    assert len(lines) == 2 and not short, [n.params for n in lines]
    assert abs(lines[1].params["y2"] - 3) < 0.01


def test_revolved_boss_takes_the_plane_selected_in_the_tree(setup,
                                                            monkeypatch):
    # SolidWorks: select Front Plane, press Revolved Boss — the sketch
    # opens on it (it asked for a plane click with Planes switched off)
    from PyQt5.QtCore import QSettings
    win, ex = setup
    from khervecad import sketch_choice
    monkeypatch.setattr(sketch_choice, "ask_hook", None)   # the app's way
    QSettings("Kherve", "KherveCAD").setValue("tree/history", True)
    out = ex.execute("mouse_script", {"steps": BOSS, "speed": 0})
    assert out["completed"], out.get("stopped")
    steps = [{"do": "tree", "name": "Front Plane"},
             {"do": "tab", "name": "Features"},
             {"do": "press", "button": "rotate_extrude"}]
    out = ex.execute("mouse_script", {"steps": steps, "speed": 0})
    assert out["completed"], out.get("stopped")
    names = [n.name for n in win.model.root.walk()]
    assert any(n.startswith("Sketch on Front") for n in names), (
        names, out["steps"], win.statusBar().currentMessage(),
        getattr(win, "_tree_planes", None))


def test_a_click_a_hair_off_a_point_does_not_zoom(setup):
    # a slot end typed 0.005 mm off (55.5 for 55.5045): the guard took it
    # for ANOTHER point and zoomed x1438 onto it, losing the next clicks
    win, ex = setup
    steps = [
        {"do": "tab", "name": "Sketch"},
        {"do": "press", "button": "create_sketch"},
        {"do": "click", "in": "3d", "plane": "Top"},
        {"do": "frame", "rect": [-100, -60, 200, 120]},
        {"do": "press", "button": "line"},
        {"do": "click", "in": "sketch", "at": [0, 10]},
        {"do": "click", "in": "sketch", "at": [50.004, 10]},
        {"do": "key", "key": "Escape", "in": "sketch"},
    ]
    out = ex.execute("mouse_script", {"steps": steps, "speed": 0})
    assert out["completed"], out.get("stopped")
    ppm = win.view2d.px_per_mm()
    end = next(n for n in win.model.root.walk() if n.type == "line")
    out = ex.execute("mouse_script", {"speed": 0, "steps": [
        {"do": "click", "in": "sketch",
         "at": [end.params["x2"] + 0.004, end.params["y2"]]}]})
    assert not any("zoomed" in n for r in out["steps"]
                   for n in r.get("notes", [])), out["steps"]
    assert win.view2d.px_per_mm() < ppm * 2


def test_zoom_closes_in_notch_by_notch_on_a_point(setup):
    """zoom {world, times}: each wheel notch zooms, the point stays under
    the pointer (a tooth's side seen at an angle is a few pixels wide
    until zoomed; the Round Spacer, 2026-12-12)."""
    win, ex = setup
    out = ex.execute("mouse_script", {"steps": BOSS, "speed": 0})
    assert out["completed"], out.get("stopped")
    v3 = win.view3d
    before = v3.distance
    spot = (40.0, -20.0, 18.0)
    q0 = v3._project(*v3._camera(), spot)
    out = ex.execute("mouse_script", {"steps": [
        {"do": "zoom", "world": list(spot), "times": 4}], "speed": 0,
        "picture": False})
    assert out["completed"], out.get("stopped")
    assert v3.distance == pytest.approx(before * 0.87 ** 4, rel=1e-3)
    q1 = v3._project(*v3._camera(), spot)
    assert abs(q1[0] - q0[0]) < 3 and abs(q1[1] - q0[1]) < 3


def test_type_takes_value_as_well_as_text(setup):
    """A Circular Pattern's count given as {value: 3} typed nothing and
    reported nothing (2026-12-12): `value` is read like `text`, and a
    type with neither is refused."""
    _win, ex = setup
    out = ex.execute("mouse_script", {"steps": BOSS[:-3], "speed": 0})
    assert out["completed"], out.get("stopped")
    bad = ex.execute("mouse_script", {"speed": 0, "steps": [
        {"do": "type", "field": "height"}]})
    assert not bad["completed"] and "text" in bad["steps"][0]["error"]
    done = ex.execute("mouse_script", {"speed": 0, "steps": [
        {"do": "type", "field": "height", "value": 30}, {"do": "ok"}]})
    assert done["completed"], done.get("stopped")
    assert ex.execute("mass_properties", {})["volume_mm3"] == \
        pytest.approx(88 * 50 * 30, rel=1e-6)


def test_frame_takes_corners_and_says_what_it_framed(setup):
    """{frame, rect: [-8, -9, 8, 5]} meant corners and framed another
    box without a word (2026-12-12): `box` takes two corners, a rect of
    no size is refused, and the framed area is reported."""
    _win, ex = setup
    out = ex.execute("mouse_script", {"speed": 0, "steps": [
        {"do": "frame", "box": [-8, -9, 8, 5]}]})
    assert out["completed"], out.get("stopped")
    assert "x -8 to 8, y -9 to 5" in " ".join(out["steps"][0]["notes"])
    bad = ex.execute("mouse_script", {"speed": 0, "steps": [
        {"do": "frame", "rect": [5, 5, -3, 4]}]})
    assert not bad["completed"] and "box" in bad["steps"][0]["error"]


def test_fit_fits_the_sketch_when_the_sketch_is_on_screen(setup):
    """In a plane sketch `fit` zoomed the hidden 3D view: the sketch on
    screen is the one fitted."""
    win, ex = setup
    ex.execute("mouse_script", {"speed": 0, "steps": BOSS[:7]})
    if not (win.view2d.isVisible() and not win.view3d.isVisible()):
        pytest.skip("this layout shows both views")
    win.view2d.frame_rect(QRectF(-20000, -20000, 40000, 40000))
    before = win.view2d.transform().m11()
    out = ex.execute("mouse_script", {"speed": 0, "steps": [{"do": "fit"}]})
    assert out["completed"]
    assert win.view2d.transform().m11() != pytest.approx(before)
    assert "sketch" in " ".join(out["steps"][0].get("notes", []))


def test_choose_and_check_take_value(setup):
    """{choose, value: 'Power trim'} looked for an item called None, and
    {check, value: false} TICKED the box (2026-12-12): both read value."""
    _win, ex = setup
    out = ex.execute("mouse_script", {"steps": BOSS[:-3], "speed": 0})
    assert out["completed"], out.get("stopped")
    out = ex.execute("mouse_script", {"speed": 0, "steps": [
        {"do": "choose", "field": "direction", "value": "Symmetric"},
        {"do": "check", "field": "reverse", "value": True},
        {"do": "check", "field": "reverse", "value": False}]})
    assert out["completed"], out.get("stopped")
    fields = out["screen"]["tool_windows"][0]["fields"]
    assert fields["direction"]["now"] == "Symmetric"
    assert fields["reverse"]["check"] is False


def test_a_world_click_off_the_part_says_so(setup, monkeypatch):
    """A Front-plane extrude goes to -y: a click at +y lands on nothing,
    and the row must say so instead of a silent no-op (2026-12-13)."""
    from khervecad import sketch_choice
    monkeypatch.setattr(sketch_choice, "ask_hook", None)
    _win, ex = setup
    steps = [{"do": "tab", "name": "Sketch"},
             {"do": "press", "button": "create_sketch"},
             {"do": "click", "in": "3d", "plane": "Front"},
             {"do": "press", "button": "line"}]
    for p in [(0, 0), (60, 0), (60, 6), (6, 6), (6, 60), (0, 60), (0, 0)]:
        steps.append({"do": "click", "in": "sketch", "at": list(p)})
    steps += [{"do": "key", "key": "Escape"},
              {"do": "press", "button": "create_sketch"},
              {"do": "tab", "name": "Features"},
              {"do": "press", "button": "linear_extrude"},
              {"do": "click", "in": "3d", "world": [30, 0, 3]},
              {"do": "ok"},
              {"do": "type", "field": "height", "text": "40"},
              {"do": "ok"},
              {"do": "view", "name": "Isometric"}, {"do": "fit"},
              {"do": "press", "button": "extruded_cut"}]
    out = ex.execute("mouse_script", {"steps": steps, "speed": 0,
                                      "picture": False})
    assert out["completed"], out.get("stopped")
    off = ex.execute("mouse_script", {"steps": [
        {"do": "click", "in": "3d", "world": [30, 20, 6]}],
        "speed": 0, "picture": False})
    assert any("on no surface" in n
               for n in off["steps"][0].get("notes", []))
    on = ex.execute("mouse_script", {"steps": [
        {"do": "click", "in": "3d", "world": [30, -20, 6],
         "expect": "changed"}], "speed": 0, "picture": False})
    assert on["completed"], on.get("stopped")
    assert not on["steps"][0].get("notes")
