# KherveCAD — what the snow globe built by mouse found wrong
# Copyright (C) 2026 Gwilherm Kerherve
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License v3 or later.
"""2026-12-11: the Too Tall Toby snow globe built by mouse. A Revolved
Cut asked for a face though its profile was drawn and waiting; a Top
Plane row clicked while the revolve's sketch was open did nothing; and
the sketch tools showed a plain cross, not SolidWorks' pencil."""
import pytest

from khervecad import sketch_choice, sketch_cursor, toolbar_style
from khervecad.mcp_tools import McpToolExecutor


@pytest.fixture(scope="module")
def app():
    from PyQt5.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture
def setup(app, monkeypatch):
    from PyQt5.QtTest import QTest
    from khervecad.mainwindow import MainWindow
    monkeypatch.setattr(sketch_choice, "ask_hook", None)
    w = MainWindow()
    w.resize(1600, 960)
    toolbar_style.apply(w, "SolidWorks", remember=False)
    w.show()
    QTest.qWait(100)
    w.builder.history_btn.setChecked(True)     # the user's History view
    yield w, McpToolExecutor(w)
    w.builder.history_btn.setChecked(False)
    from khervecad import tree_history
    tree_history.set_enabled(False)
    w._dirty = False
    w.close()


def run(ex, steps):
    out = ex.execute("mouse_script", {"speed": 0, "picture": False,
                                      "steps": steps})
    assert out["completed"], out.get("stopped")
    return out


def _sphere_by_mouse(ex):
    run(ex, [{"do": "tab", "name": "Sketch"},
             {"do": "press", "button": "create_sketch"},
             {"do": "click", "in": "3d", "plane": "Front"},
             {"do": "press", "button": "arc_center"},
             {"do": "click", "in": "sketch", "at": [0, 30]},
             {"do": "click", "in": "sketch", "at": [0, 10]},
             {"do": "click", "in": "sketch", "at": [0, 50]},
             {"do": "key", "key": "Escape", "in": "sketch"},
             {"do": "press", "button": "line"},
             {"do": "click", "in": "sketch", "at": [0, 50]},
             {"do": "click", "in": "sketch", "at": [0, 10]},
             {"do": "key", "key": "Escape", "in": "sketch"},
             {"do": "key", "key": "Escape", "in": "sketch"},
             {"do": "tab", "name": "Features"},
             {"do": "press", "button": "rotate_extrude"}])


def _types(w):
    return [n.type for n in w.model.root.walk()]


def test_a_plane_row_clicked_while_sketching_opens_a_new_sketch(setup):
    w, ex = setup
    _sphere_by_mouse(ex)
    assert "rotate_extrude" in _types(w)
    run(ex, [{"do": "key", "key": "Escape", "in": "3d"},
             {"do": "tab", "name": "Sketch"},
             {"do": "press", "button": "create_sketch"},  # the revolve's
             {"do": "tree", "name": "Top Plane"},
             {"do": "wait", "seconds": 1.5}])
    out = run(ex, [{"do": "wait", "seconds": 0.2}])
    assert out["screen"]["sketch_mode"]
    assert out["screen"]["on_screen"]["sketch"]
    assert w.view2d.scene().plane.startswith("Top")


def test_revolved_cut_takes_the_sketch_just_drawn(setup):
    w, ex = setup
    _sphere_by_mouse(ex)
    run(ex, [{"do": "key", "key": "Escape", "in": "3d"},
             {"do": "tab", "name": "Sketch"},
             {"do": "tree", "name": "Front Plane"},
             {"do": "press", "button": "create_sketch"},
             {"do": "wait", "seconds": 1.0},
             {"do": "press", "button": "arc_center"},
             {"do": "click", "in": "sketch", "at": [0, 30]},
             {"do": "click", "in": "sketch", "at": [0, 15]},
             {"do": "click", "in": "sketch", "at": [0, 45]},
             {"do": "key", "key": "Escape", "in": "sketch"},
             {"do": "press", "button": "line"},
             {"do": "click", "in": "sketch", "at": [0, 45]},
             {"do": "click", "in": "sketch", "at": [0, 15]},
             {"do": "key", "key": "Escape", "in": "sketch"},
             {"do": "key", "key": "Escape", "in": "sketch"},
             {"do": "tab", "name": "Features"},
             {"do": "press", "button": "revolved_cut"}])
    assert "difference" in _types(w)


def test_sketch_tools_wear_the_pencil(app):
    assert sketch_cursor.kind_of("line") == "pencil:line"
    assert sketch_cursor.kind_of("circle") == "pencil:circle"
    assert sketch_cursor.kind_of("con_dimension") == "dimension"
    assert sketch_cursor.kind_of("con_vertical") == "relation"
    assert sketch_cursor.kind_of("select") is None
    assert sketch_cursor.for_tool("rect") is not None


def test_the_2d_view_shows_the_pencil(setup):
    w, ex = setup
    run(ex, [{"do": "tab", "name": "Sketch"},
             {"do": "press", "button": "create_sketch"},
             {"do": "click", "in": "3d", "plane": "Top"},
             {"do": "press", "button": "line"}])
    cur = w.view2d.cursor()
    assert not cur.pixmap().isNull()          # a painted pencil


def test_extruded_cut_on_a_plane_sketch_opens_its_window(setup):
    w, ex = setup
    _sphere_by_mouse(ex)
    out = run(ex, [{"do": "key", "key": "Escape", "in": "3d"},
                   {"do": "tab", "name": "Sketch"},
                   {"do": "tree", "name": "Top Plane"},
                   {"do": "press", "button": "create_sketch"},
                   {"do": "wait", "seconds": 1.0},
                   {"do": "press", "button": "circle"},
                   {"do": "click", "in": "sketch", "at": [0, 0]},
                   {"do": "click", "in": "sketch", "at": [5, 0]},
                   {"do": "key", "key": "Escape", "in": "sketch"},
                   {"do": "key", "key": "Escape", "in": "sketch"},
                   {"do": "tab", "name": "Features"},
                   {"do": "press", "button": "extruded_cut"},
                   {"do": "choose", "field": "extent",
                    "text": "Through All - Both"},
                   {"do": "ok"}])
    assert "difference" in _types(w)


def test_undo_stops_at_the_opened_file_and_its_part_opens(setup, tmp_path):
    w, ex = setup
    ex.execute("apply_code", {"code": "module Globe() { sphere(10); }\n"
                                      "Globe();\n"})
    path = str(tmp_path / "g.kcad")
    ex.execute("save_document", {"path": path})
    ex.execute("new_document", {})
    from PyQt5.QtTest import QTest
    w._open_path(path, confirm=False)
    QTest.qWait(50)
    assert not w.model.undo_stack.canUndo()     # nothing before the file
    w.builder.setCurrentWidget(w.builder.object_tab)
    part = w.builder.object_tab.active_component()
    assert part is not None and part.name == "Globe"


def test_files_named_on_the_command_line_are_opened(tmp_path):
    from khervecad.app import startup_files
    f = tmp_path / "a.kcad"
    f.write_text("{}")
    assert startup_files(["-psn_0_1", str(f), "missing.kcad"]) == [str(f)]


def test_a_cut_undone_can_be_made_again_on_the_same_sketch(setup):
    w, ex = setup
    _sphere_by_mouse(ex)
    steps = [{"do": "tab", "name": "Features"},
             {"do": "press", "button": "extruded_cut"},
             {"do": "choose", "field": "extent", "text": "Through All - Both"},
             {"do": "ok"}]
    run(ex, [{"do": "key", "key": "Escape", "in": "3d"},
             {"do": "tab", "name": "Sketch"},
             {"do": "tree", "name": "Top Plane"},
             {"do": "press", "button": "create_sketch"},
             {"do": "wait", "seconds": 1.0},
             {"do": "press", "button": "circle"},
             {"do": "click", "in": "sketch", "at": [0, 0]},
             {"do": "click", "in": "sketch", "at": [5, 0]},
             {"do": "key", "key": "Escape", "in": "sketch"},
             {"do": "key", "key": "Escape", "in": "sketch"}] + steps)
    assert "difference" in _types(w)
    run(ex, [{"do": "press", "button": "undo"}, {"do": "wait", "seconds": 0.3}]
        + steps[1:])
    assert "difference" in _types(w)


def test_one_undo_takes_back_the_whole_feature(setup):
    w, ex = setup
    _sphere_by_mouse(ex)
    n_before = len(_types(w))
    run(ex, [{"do": "key", "key": "Escape", "in": "3d"},
             {"do": "tab", "name": "Sketch"},
             {"do": "tree", "name": "Top Plane"},
             {"do": "press", "button": "create_sketch"},
             {"do": "wait", "seconds": 1.0},
             {"do": "press", "button": "circle"},
             {"do": "click", "in": "sketch", "at": [0, 0]},
             {"do": "click", "in": "sketch", "at": [5, 0]},
             {"do": "key", "key": "Escape", "in": "sketch"},
             {"do": "key", "key": "Escape", "in": "sketch"},
             {"do": "tab", "name": "Features"},
             {"do": "press", "button": "extruded_cut"},
             {"do": "choose", "field": "extent", "text": "Through All - Both"},
             {"do": "choose", "field": "extent", "text": "Blind"},
             {"do": "type", "field": "height", "text": "25"},
             {"do": "ok"},
             {"do": "wait", "seconds": 0.3},
             {"do": "press", "button": "undo"},
             {"do": "wait", "seconds": 0.3}])
    assert "difference" not in _types(w)      # the whole cut went
    assert "circle" in _types(w)              # its sketch stays


def test_a_sketched_sphere_weighs_like_a_true_sphere(setup):
    """The revolved R30 half disc (arc + axis line, a Regions) must reach
    the true sphere's volume in the true-circle mass, not its 72-gon's."""
    import math
    w, ex = setup
    _sphere_by_mouse(ex)
    part = next(n for n in w.model.root.children if n.type == "component")
    out = ex.execute("mass_properties", {"node_ids": [part.id],
                                         "density_kg_m3": 1000})
    true = 4.0 / 3.0 * math.pi * 20.0 ** 3        # arc from y 10 to 50
    vol = out.get("volume_mm3") or out.get("volume")
    assert abs(vol - true) / true < 0.0005, (vol, true)


def test_the_extrude_window_takes_a_draft_angle(setup):
    import math
    w, ex = setup
    run(ex, [{"do": "tab", "name": "Sketch"},
             {"do": "press", "button": "create_sketch"},
             {"do": "click", "in": "3d", "plane": "Top"},
             {"do": "press", "button": "rect_center"},
             {"do": "click", "in": "sketch", "at": [0, 0]},
             {"do": "click", "in": "sketch", "at": [10, 10]},
             {"do": "key", "key": "Escape", "in": "sketch"},
             {"do": "key", "key": "Escape", "in": "sketch"},
             {"do": "tab", "name": "Features"},
             {"do": "press", "button": "linear_extrude"},
             {"do": "type", "field": "height", "text": "10"},
             {"do": "type", "field": "draft", "text": "20"},
             {"do": "type", "field": "height", "text": "5"},
             {"do": "ok"}])
    ext = next(n for n in w.model.root.walk() if n.type == "linear_extrude")
    assert ext.params["draft"] == 20
    # every side leans by the angle itself (extrude_draft, 2026-12-12):
    # no uniform scale, the solid is the frustum
    assert float(ext.params["scale"]) == 1.0
    from khervecad import analysis, mesh
    a, b = 20.0, 20 - 2 * 5 * math.tan(math.radians(20))
    vol = analysis.mass_properties(
        [t[:3] for t in mesh.tessellate(ext)])["volume"]
    assert abs(vol - 5 / 3 * (a * a + b * b + a * b)) < 1e-3 * vol


def test_r55_on_a_half_disc_keeps_it_a_half_circle(setup):
    w, ex = setup
    run(ex, [{"do": "tab", "name": "Sketch"},
             {"do": "press", "button": "create_sketch"},
             {"do": "click", "in": "3d", "plane": "Front"},
             {"do": "frame", "rect": [-80, 0, 160, 150]},
             {"do": "press", "button": "arc_center"},
             {"do": "click", "in": "sketch", "at": [0, 70]},
             {"do": "click", "in": "sketch", "at": [0, 20]},
             {"do": "click", "in": "sketch", "at": [0, 120]},
             {"do": "key", "key": "Escape", "in": "sketch"},
             {"do": "press", "button": "line"},
             {"do": "click", "in": "sketch", "at": [0, 120]},
             {"do": "click", "in": "sketch", "at": [0, 20]},
             {"do": "key", "key": "Escape", "in": "sketch"},
             {"do": "values", "list": ["55"]},
             {"do": "press", "button": "con_dimension"},
             {"do": "click", "in": "sketch",
              "on": {"shape": "Line 1", "entity": "o"}},
             {"do": "click", "in": "sketch", "at": [75, 120]},
             {"do": "key", "key": "Escape", "in": "sketch"}])
    arc = next(n for n in w.model.root.walk()
               if n.type == "line" and n.params.get("bulge"))
    p = arc.params
    chord = ((p["x2"] - p["x1"]) ** 2 + (p["y2"] - p["y1"]) ** 2) ** 0.5
    assert abs(chord - 110) < 1e-3
    assert abs(abs(float(p["bulge"])) - 1) < 1e-6


def test_the_mouse_script_pointer_is_the_sketch_pen(setup):
    w, ex = setup
    from khervecad import mouse_script, sketch_cursor
    seen = {}
    real = mouse_script._Pointer._cursor_key

    def spy(self):
        key = real(self)
        seen[key] = True
        return key
    mouse_script._Pointer._cursor_key = spy
    try:
        run(ex, [{"do": "tab", "name": "Sketch"},
                 {"do": "press", "button": "create_sketch"},
                 {"do": "click", "in": "3d", "plane": "Top"},
                 {"do": "press", "button": "circle"},
                 {"do": "click", "in": "sketch", "at": [0, 0]},
                 {"do": "click", "in": "sketch", "at": [10, 0]}])
    finally:
        mouse_script._Pointer._cursor_key = real
    pen = sketch_cursor.for_tool("circle").pixmap().cacheKey()
    assert pen in seen
