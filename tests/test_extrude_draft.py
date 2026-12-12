# KherveCAD — Copyright (C) 2026 Gwilherm Kerherve. GPL-3.0-or-later.
"""A true per-face draft on a Linear extrude (the Round Spacer,
2026-12-12: "6° DRAFT ON HOLE", "6° DRAFT ON TOOTH TYP" — the uniform
scale was wrong for the teeth and the Draft feature folded)."""

import math

import pytest
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

from tests.test_mouse_script import BOSS

T6 = math.tan(math.radians(6))


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _vol(tris):
    from khervecad import analysis
    return analysis.mass_properties([t[:3] for t in tris])["volume"]


def test_a_drafted_square_is_a_frustum():
    from khervecad import mesh, scadparse
    root = scadparse.parse_scad(
        "linear_extrude(height = 20) square([40, 40], center = true);")[0]
    ext = root.children[0]
    ext.params["draft"] = 6.0
    a, b = 40.0, 40.0 - 2 * 20 * T6
    want = 20 / 3 * (a * a + b * b + a * b)
    assert _vol(mesh.tessellate(root)) == pytest.approx(want, rel=1e-6)


def test_the_teeth_of_a_drafted_hole_lean_out(app, monkeypatch):
    """By mouse: a circle and a tooth patterned three times, Extruded Cut
    through all with Draft 6° typed in its window. The hole narrows going
    down, each tooth WIDENS and its tip comes in — every face by 6°."""
    from khervecad import (cut_feature, sketch_choice, toolbar_style,
                           section)
    from khervecad.mainwindow import MainWindow
    from khervecad.mcp_tools import McpToolExecutor
    monkeypatch.setattr(sketch_choice, "ask_hook", None)
    monkeypatch.setattr(cut_feature, "IN_3D", True)
    win = MainWindow()
    win.resize(1600, 960)
    toolbar_style.apply(win, "SolidWorks", remember=False)
    win.show()
    QTest.qWait(200)
    ex = McpToolExecutor(win)
    steps = BOSS + [
        {"do": "tab", "name": "Sketch"},
        {"do": "press", "button": "create_sketch"},
        {"do": "click", "in": "3d", "world": [10, -10, 18]},
        {"do": "frame", "rect": [-30, -25, 60, 50]},
        {"do": "press", "button": "circle"},
        {"do": "click", "in": "sketch", "at": [0, 0]},
        {"do": "click", "in": "sketch", "at": [20, 0]},
        {"do": "key", "key": "Escape", "in": "sketch"},
        {"do": "press", "button": "rect_center"},
        {"do": "click", "in": "sketch", "at": [0, 20.5]},
        {"do": "click", "in": "sketch", "at": [4, 24.5]},
        {"do": "key", "key": "Escape", "in": "sketch"},
        {"do": "press", "button": "sk_cpattern"},
        {"do": "type", "field": "count", "text": "3"},
        {"do": "ok"},
        {"do": "key", "key": "Escape", "in": "sketch"},
        {"do": "tab", "name": "Features"},
        {"do": "view", "name": "Top"},
        {"do": "press", "button": "extruded_cut"},
        {"do": "click", "in": "3d", "world": [0, -8, 18]},
        {"do": "ok"},
        {"do": "choose", "field": "direction", "text": "One side"},
        {"do": "choose", "field": "extent", "text": "Through All"},
        {"do": "type", "field": "draft", "text": "6"},
        {"do": "ok"}]
    try:
        out = ex.execute("mouse_script", {"steps": steps, "speed": 0})
        assert out["completed"], out.get("stopped")
        ext = next(n for n in win.model.root.walk()
                   if n.type == "linear_extrude" and n.params.get("draft"))
        assert ext.params["scale"] == 1.0
        rect = next(n for n in win.model.root.walk() if n.type == "rect"
                    and n.name != "Rectangle 1")
        r = next(n for n in win.model.root.walk() if n.type == "circle"
                 and n.params["radius"] > 5).params["radius"]
        x0, tip = rect.params["x"], rect.params["y"]
        w = rect.params["width"]
        from khervecad import mesh
        tris = [t[:3] for t in mesh.tessellate(win.model.root)]
        # 1 mm above the floor: 17 mm below the sketch
        segs = section.cut(tris, "z", 1.0)
        loops = [lp for lp, _c in section.chain(segs)]
        hole = min(loops, key=lambda lp: abs(lp[0][0]) + abs(lp[0][1]))
        d = 17 * T6
        # the tooth on +y: its sides at x0 - d and x0 + w + d, tip at tip - d
        near = [p for p in hole if p[1] > tip - d - 0.05 and
                p[1] < tip - d + 3 and abs(p[0]) < w and
                abs(math.hypot(*p) - (r - d)) > 0.2]    # not the wall
        xs = sorted(p[0] for p in near)
        assert xs[0] == pytest.approx(x0 - d, abs=0.02)
        assert xs[-1] == pytest.approx(x0 + w + d, abs=0.02)
        assert min(p[1] for p in near) == pytest.approx(tip - d, abs=0.02)
        far = max(math.hypot(*p) for p in hole)
        assert far == pytest.approx(r - d, abs=0.05)
        # the Code tab writes it exactly and reads it back as one extrude
        from khervecad import scadparse
        code = win.model.to_scad()
        assert "kcad_drafted_extrude(" in code
        back = scadparse.parse_scad(code)[0]
        again = [n for n in back.walk() if n.type == "linear_extrude"
                 and n.params.get("draft") == 6.0]
        assert again and again[0].params.get("reverse")
    finally:
        win._dirty = False
        win.close()


def test_the_draft_feature_says_when_it_folds():
    """Draft moves points only: a tooth that widens past the hole's wall
    points folds the surface — validation says so and where to go."""
    from khervecad import draft, mesh, scadparse
    root = scadparse.parse_scad(
        "difference() { cube([80, 80, 20], center = true);"
        " difference() { cylinder(r = 20, h = 30, center = true, $fn = 64);"
        " translate([-4, 15, -20]) cube([8, 10, 40]); } }")[0]
    tris = [t[:3] for t in mesh.tessellate(root)]
    out = draft.draft_tris(tris, -6, "top")
    assert draft.folds(tris, out) > 0
