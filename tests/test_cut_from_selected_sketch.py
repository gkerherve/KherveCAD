# KherveCAD — GPL-3.0-or-later
"""An Extruded Cut started with a face sketch's shape selected opens the
Extrude window (depth, Through All...), as leaving the sketch does; it
made a 10 mm cut with no window. A sketch pattern counts one shape per
copy, so a hex and four patterned slots are not "overlapping shapes"
(2026-12-12, the hex quad plate's top pockets by mouse)."""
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
def setup(app, monkeypatch):
    from khervecad import sketch_choice, toolbar_style
    from khervecad.mainwindow import MainWindow
    from khervecad.mcp_tools import McpToolExecutor
    monkeypatch.setattr(sketch_choice, "ask_hook", None)
    win = MainWindow()
    win.resize(1600, 960)
    toolbar_style.apply(win, "SolidWorks", remember=False)
    win.show()
    QTest.qWait(200)
    yield win, McpToolExecutor(win)
    win._dirty = False
    win.close()


def test_a_selected_face_sketch_cut_opens_its_window(setup):
    win, ex = setup
    run = lambda steps: ex.execute(          # noqa: E731
        "mouse_script", {"speed": 0, "picture": False, "steps": steps})
    out = run([
        {"do": "tab", "name": "Sketch"},
        {"do": "press", "button": "create_sketch"},
        {"do": "click", "in": "3d", "plane": "Top"},
        {"do": "press", "button": "rect"},
        {"do": "click", "in": "sketch", "at": [-80, -80]},
        {"do": "click", "in": "sketch", "at": [80, 80]},
        {"do": "tab", "name": "Features"},
        {"do": "press", "button": "linear_extrude"},
        {"do": "type", "field": "height", "text": "30"}, {"do": "ok"},
        {"do": "view", "name": "Top"},
        {"do": "tab", "name": "Sketch"},
        {"do": "press", "button": "create_sketch"},
        {"do": "click", "in": "3d", "world": [-60, -60, 30]},
        {"do": "press", "button": "circle"},
        {"do": "click", "in": "sketch", "at": [0, 0]},
        {"do": "click", "in": "sketch", "at": [12, 0]},
        {"do": "press", "button": "slot"},
        {"do": "click", "in": "sketch", "at": [40, 0]},
        {"do": "click", "in": "sketch", "at": [60, 0]},
        {"do": "click", "in": "sketch", "at": [60, 6]},
        {"do": "press", "button": "sk_cpattern"},
        {"do": "type", "field": "count", "text": "4"},
        {"do": "ok"},
        {"do": "press", "button": "create_sketch"}])
    assert out["completed"], out.get("stopped")
    before = sum(n.type == "difference" for n in win.model.root.walk())
    out = run([{"do": "tree", "name": "Circle 1"},
               {"do": "tab", "name": "Features"},
               {"do": "press", "button": "extruded_cut"}])
    assert out["completed"], out.get("stopped")
    windows = out["screen"]["tool_windows"]
    assert windows and "height" in windows[0]["fields"], windows
    assert sum(n.type == "difference"
               for n in win.model.root.walk()) == before + 1


def test_drag_extrude_on_a_made_cut_opens_its_window(setup):
    """Drag extrude, then a click on a cut made earlier: its Extrude
    window opens, so Through All - Both is chosen by mouse (the slot
    mount's bore was cut only below its sketch)."""
    win, ex = setup
    run = lambda steps: ex.execute(          # noqa: E731
        "mouse_script", {"speed": 0, "picture": False, "steps": steps})
    out = run([
        {"do": "tab", "name": "Sketch"},
        {"do": "press", "button": "create_sketch"},
        {"do": "click", "in": "3d", "plane": "Top"},
        {"do": "press", "button": "rect"},
        {"do": "click", "in": "sketch", "at": [-40, -40]},
        {"do": "click", "in": "sketch", "at": [40, 40]},
        {"do": "tab", "name": "Features"},
        {"do": "press", "button": "linear_extrude"},
        {"do": "type", "field": "height", "text": "20"}, {"do": "ok"},
        {"do": "view", "name": "Top"},
        {"do": "press", "button": "extruded_cut"},
        {"do": "click", "in": "3d", "world": [-30, -30, 20]},
        {"do": "press", "button": "circle"},
        {"do": "click", "in": "sketch", "at": [0, 0]},
        {"do": "click", "in": "sketch", "at": [10, 0]},
        {"do": "press", "button": "create_sketch"},
        {"do": "type", "field": "height", "text": "5"}, {"do": "ok"}])
    assert out["completed"], out.get("stopped")
    out = run([{"do": "press", "button": "stop_select"},
               {"do": "tab", "name": "Features"},
               {"do": "press", "button": "drag_extrude"},
               {"do": "click", "in": "3d", "world": [0, 8, 20]}])
    assert out["completed"], out.get("stopped")
    windows = out["screen"]["tool_windows"]
    assert windows and "height" in windows[0]["fields"], windows


def test_sketch_with_a_fillet_selected_asks_for_a_face(setup):
    """A Fillet round an extruded circle selected, then Sketch: a click
    on one of the part's faces is asked for, the boss's old sketch is
    not reopened."""
    win, ex = setup
    run = lambda steps: ex.execute(          # noqa: E731
        "mouse_script", {"speed": 0, "picture": False, "steps": steps})
    out = run([
        {"do": "tab", "name": "Sketch"},
        {"do": "press", "button": "create_sketch"},
        {"do": "click", "in": "3d", "plane": "Top"},
        {"do": "press", "button": "circle"},
        {"do": "click", "in": "sketch", "at": [0, 0]},
        {"do": "click", "in": "sketch", "at": [40, 0]},
        {"do": "tab", "name": "Features"},
        {"do": "press", "button": "linear_extrude"},
        {"do": "type", "field": "height", "text": "10"}, {"do": "ok"},
        {"do": "view", "name": "Isometric"},
        {"do": "press", "button": "fillet"},
        {"do": "click", "in": "3d", "world": [0, -40, 10]},
        {"do": "type", "field": "radius", "text": "2"},
        {"do": "ok"}])
    assert out["completed"], out.get("stopped")
    assert any(n.type == "fillet" for n in win.model.root.walk())
    out = run([{"do": "tab", "name": "Sketch"},
               {"do": "press", "button": "create_sketch"}])
    assert not out["screen"]["sketch_mode"], out["screen"]
    assert win.view3d._pick_cb is not None      # a face click is asked


def test_one_shape_of_a_plane_sketch_cuts_the_whole_sketch(setup):
    """A bore and a patterned bolt hole sketched on the Top plane; the
    bore alone selected, Extruded Cut: every hole is cut (the patterned
    ones were left standing)."""
    win, ex = setup
    run = lambda steps: ex.execute(          # noqa: E731
        "mouse_script", {"speed": 0, "picture": False, "steps": steps})
    out = run([
        {"do": "tab", "name": "Sketch"},
        {"do": "press", "button": "create_sketch"},
        {"do": "click", "in": "3d", "plane": "Top"},
        {"do": "press", "button": "circle"},
        {"do": "click", "in": "sketch", "at": [0, 0]},
        {"do": "click", "in": "sketch", "at": [50, 0]},
        {"do": "tab", "name": "Features"},
        {"do": "press", "button": "linear_extrude"},
        {"do": "choose", "field": "direction", "text": "Symmetric"},
        {"do": "type", "field": "height", "text": "10"}, {"do": "ok"},
        {"do": "tab", "name": "Sketch"},
        {"do": "press", "button": "create_sketch"},
        {"do": "click", "in": "3d", "plane": "Top"},
        {"do": "frame", "rect": [-60, -60, 120, 120]},
        {"do": "press", "button": "circle"},
        {"do": "click", "in": "sketch", "at": [0, 0]},
        {"do": "click", "in": "sketch", "at": [15, 0]},
        {"do": "click", "in": "sketch", "at": [35, 0]},
        {"do": "click", "in": "sketch", "at": [40, 0]},
        {"do": "key", "key": "Escape", "in": "sketch"},
        {"do": "press", "button": "sk_cpattern"},
        {"do": "type", "field": "count", "text": "4"},
        {"do": "ok"},
        {"do": "press", "button": "create_sketch"}])
    assert out["completed"], out.get("stopped")
    bore = [n for n in win.model.root.walk() if n.type == "circle"][1]
    out = run([{"do": "tab", "name": "Features"},
               {"do": "tree", "name": bore.name},
               {"do": "press", "button": "extruded_cut"},
               {"do": "choose", "field": "extent",
                "text": "Through All - Both"},
               {"do": "ok"}])
    assert out["completed"], out.get("stopped")
    import math
    vol = ex.execute("mass_properties", {})["volume_mm3"]
    want = math.pi * (50 ** 2 - 15 ** 2 - 4 * 5 ** 2) * 10
    assert vol == pytest.approx(want, rel=0.01)
