# KherveCAD — GPL-3.0-or-later
"""What building the wire thimble by mouse turned up (2026-12-11)."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("KHERVECAD_DISABLE_ENGINE", "1")

from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

from tests.test_mouse_script import BOSS


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def setup(app, monkeypatch):
    from khervecad import tree_history
    monkeypatch.setattr(tree_history, "planes_shown", lambda: True)
    from khervecad import toolbar_style
    from khervecad.mainwindow import MainWindow
    from khervecad.mcp_tools import McpToolExecutor
    win = MainWindow()
    win.resize(1600, 960)
    toolbar_style.apply(win, "SolidWorks", remember=False)
    win.show()
    # a Part, as File ▸ New ▸ Part makes it: an Object open in its tab
    win.builder.setCurrentWidget(win.builder.object_tab)
    win.builder.object_tab.new_object()
    QTest.qWait(200)
    yield win, McpToolExecutor(win)
    win._dirty = False
    win.close()


def _run(ex, steps):
    out = ex.execute("mouse_script", {"speed": 0, "steps": steps})
    assert out.get("completed"), out
    return out


def test_sketch_on_a_plane_row_selected_in_the_tree(setup):
    """With the Top Plane row selected, Sketch Mode opens a sketch on it —
    it only turned the view and said 'click Sketch' again."""
    from khervecad import sketch_mode
    win, ex = setup
    from khervecad import quadview
    quadview.set_on(win, True)            # as in the user's window
    _run(ex, BOSS)
    _run(ex, [{"do": "tab", "name": "Sketch"},
              {"do": "tree", "name": "Top Plane"},
              {"do": "press", "button": "create_sketch"}])
    QTest.qWait(700)
    assert sketch_mode.sketching(win)
    assert win.view2d.isVisible()


def test_a_plane_row_wins_over_a_shape_selected_before(setup):
    """The live case: a circle was selected (its segments typed), then
    the Top Plane row, then Sketch — nothing happened."""
    from khervecad import sketch_mode
    win, ex = setup
    _run(ex, BOSS)
    tree = win.builder.active_tree()
    shape = next(n for n in win.model.root.walk() if n.type == "rect")
    _run(ex, [{"do": "tree", "name": shape.name}])
    print("selected", [n.name for n in tree.selected_nodes()])
    _run(ex, [{"do": "tab", "name": "Sketch"},
              {"do": "tree", "name": "Top Plane"}])
    print("selected", [n.name for n in tree.selected_nodes()],
          [i.text(0) for i in tree.selectedItems()])
    _run(ex, [{"do": "press", "button": "create_sketch"}])
    QTest.qWait(700)
    assert sketch_mode.sketching(win)
    assert getattr(win, "_sketch_edit_node", None) is None


@pytest.mark.parametrize("code, volume", [
    ("kcad_pattern(kind = \"linear\", count = 3, step = [20, 0, 0])"
     " cube(10);", 3000.0),
    ("kcad_symmetry(axis = \"x\") translate([10, 0, 0]) cube(10);", 2000.0),
])
def test_a_pattern_or_mirror_weighs_all_its_copies(setup, code, volume):
    """mass_properties on the pattern node alone counted one copy: the
    selection pass lights a selected pattern's copies only."""
    win, ex = setup
    ex.execute("apply_code", {"code": code, "mode": "replace"})
    node = next(n for n in win.model.root.walk()
                if n.type in ("pattern", "symmetry"))
    out = ex.execute("mass_properties", {"node_ids": [node.id]})
    assert out["volume"] == pytest.approx(volume, rel=1e-6), out


CIRCLE_BOSS = [
    {"do": "tab", "name": "Sketch"},
    {"do": "tree", "name": "Top Plane"},
    {"do": "press", "button": "create_sketch"},
    {"do": "wait", "ms": 600},
    {"do": "press", "button": "circle"},
    {"do": "click", "in": "sketch", "at": [0, 0]},
    {"do": "click", "in": "sketch", "at": [10, 0]},
    {"do": "click", "in": "sketch", "at": [0, 0]},
    {"do": "click", "in": "sketch", "at": [6, 0]},
    {"do": "key", "key": "Escape", "in": "sketch"},
    {"do": "tab", "name": "Features"},
    {"do": "press", "button": "linear_extrude"},
]


def test_a_cut_click_takes_the_newest_sketch_on_the_plane(setup):
    """Two sketches on the Top plane, a click inside both: Extruded Cut
    took the OLDER one's region (the thimble's plate under the tubes)."""
    from khervecad import sketch_regions
    win, ex = setup
    _run(ex, BOSS)
    out = _run(ex, CIRCLE_BOSS)
    out = _run(ex, [{"do": "click", "in": "3d", "world": [8, 0, 0]}])
    _run(ex, [{"do": "ok"}])
    _run(ex, [{"do": "type", "field": "height", "text": "30"},
              {"do": "ok"}])
    taken = []
    real = sketch_regions.start_3d
    def spy(window, sketch, *a, **k):
        taken.append(sketch)
        return real(window, sketch, *a, **k)
    sketch_regions.start_3d = spy
    win.view3d.pitch = 89.0                # looking down the bore
    win.view3d.update()
    try:
        out = _run(ex, [{"do": "press", "button": "extruded_cut"},
                        {"do": "click", "in": "3d", "world": [0, 0, 0]},
                        {"do": "wait", "ms": 100}])
    finally:
        sketch_regions.start_3d = real
    assert taken, out
    circles = [n for n in taken[0].walk() if n.type == "circle"]
    assert len(circles) == 2, taken[0].name


def test_tied_regions_go_to_the_newest_feature_first():
    """The Cut bar's tie order: the sketch being drawn, then the newest
    by History order — not the order the tree happens to walk."""
    from khervecad import feature_pick
    from khervecad.model import CadNode

    def extruded(order):
        ext = CadNode("linear_extrude", params={"feature_order": order})
        reg = CadNode("regions")
        ext.add(reg)
        return reg
    old, new = extruded(1), extruded(5)
    free = CadNode("union")
    win = type("W", (), {})()
    win._feature_toggles = dict(faces=False, regions=True, planes=False)
    win._feature_pick = dict(sketches=[new, old, free], regions_ok=True,
                             parts=[], items=[(i, 0, None, None, i, [i])
                                              for i in (0, 1, 2)])
    keys = [k for k, _t in feature_pick._groups(win)]
    assert [k[1] for k in keys] == [2, 0, 1]


def test_a_circle_takes_1024_segments_and_a_refused_value_is_said(setup):
    """1024 typed into a circle's segments became 102 (the box stopped at
    512) and the script said nothing."""
    win, ex = setup
    ex.execute("apply_code", {"code": "circle(r = 10); sphere(r = 5);",
                              "mode": "replace"})
    circle = next(n for n in win.model.root.walk() if n.type == "circle")
    sphere = next(n for n in win.model.root.walk() if n.type == "sphere")
    _run(ex, [{"do": "tree", "name": circle.name},
              {"do": "prop", "field": "segments", "text": "1024"}])
    assert int(circle.params["segments"]) == 1024
    out = ex.execute("mouse_script", {"speed": 0, "steps": [
        {"do": "tree", "name": sphere.name},
        {"do": "prop", "field": "segments", "text": "600"}]})
    assert not out.get("completed")
    assert "allows" in out["steps"][-1]["error"]


def test_the_delete_key_removes_the_row_picked_in_the_tree(setup):
    """{"do": "key", "key": "Delete"} after a tree row did nothing."""
    win, ex = setup
    # the live window sat behind the terminal: not the active window, so
    # Qt routed no menu shortcut
    win.isActiveWindow = lambda: False
    ex.execute("apply_code", {"code": "cube(10); translate([20, 0, 0]) "
                                      "sphere(r = 5);", "mode": "replace"})
    sphere = next(n for n in win.model.root.walk() if n.type == "sphere")
    out = _run(ex, [{"do": "tree", "name": sphere.name},
                    {"do": "key", "key": "Delete"}])
    assert "ran" in " ".join(out["steps"][-1].get("notes", [])), out
    assert not any(n.type == "sphere" for n in win.model.root.walk())


def test_delete_key_on_a_group_answers_its_question(setup, monkeypatch):
    """Delete on a node holding others asks Keep / Delete everything; with
    the answer queued the key still did nothing in the thimble build."""
    from khervecad import delete_ui
    monkeypatch.setattr(delete_ui, "ask_hook", None)
    win, ex = setup
    ex.execute("apply_code", {"code": "union() { cube(10); "
                                      "translate([20, 0, 0]) sphere(r = 5); }",
                              "mode": "replace"})
    group = next(n for n in win.model.root.walk() if n.type == "union"
                 and any(c.type == "sphere" for c in n.children))
    out = ex.execute("mouse_script", {"speed": 0, "steps": [
        {"do": "tree", "node_id": group.id},
        {"do": "answer", "button": "Keep what's inside"},
        {"do": "key", "key": "Delete"}]})
    assert out.get("completed"), out
    assert not any(n is group for n in win.model.root.walk())
    assert any(n.type == "sphere" for n in win.model.root.walk())


def test_fillet_pressed_on_a_fillet_picks_more_edges(setup):
    """Fillet with the Fillet selected wrapped a fillet round the fillet;
    it now goes on picking edges on the one selected."""
    win, ex = setup
    _run(ex, BOSS)
    _run(ex, [{"do": "tab", "name": "Features"},
              {"do": "press", "button": "fillet"},
              {"do": "click", "in": "3d", "world": [44, 0, 18]},
              {"do": "key", "key": "Escape"}])
    fillets = [n for n in win.model.root.walk() if n.type == "fillet"]
    assert len(fillets) == 1
    _run(ex, [{"do": "tree", "node_id": fillets[0].id},
              {"do": "press", "button": "fillet"}])
    assert len([n for n in win.model.root.walk()
                if n.type == "fillet"]) == 1
    assert win.view3d._pick_cb is not None        # picking edges on it
    _run(ex, [{"do": "key", "key": "Escape"}])
