# KherveCAD — GPL-3.0-or-later
"""What a part written as CODE needs so no size is worked out by hand
(2026-12-12: the stool's 7.5657705° seat and the arch centre at
z -38.405729 were solved on paper): sketch relations written in the
program, solved on the way in; a draft; a chamfer by a point."""
import math
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("KHERVECAD_DISABLE_ENGINE", "1")

from PyQt5.QtWidgets import QApplication

TANGENT = """linear_extrude(10) union() {
  kcad_constraints = [["fix", "0.v0"], ["horizontal", "0.e0"],
    ["length", "0.e0", 50], ["vertical", "0.e1"], ["length", "0.e1", 30],
    ["tangent", "0.e2", "1.o"], ["radius", "1.o", 8], ["fix", "1.c"]];
  polygon([[0, 0], [48, 0], [48, 29], [22, 27]]);
  translate([30, 12]) circle(r = 6);
}"""


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def ex(app):
    from khervecad.mainwindow import MainWindow
    from khervecad.mcp_tools import McpToolExecutor
    win = MainWindow()
    yield McpToolExecutor(win)
    win._dirty = False
    win.close()


def _shapes(ex):
    root = ex._w.model.root
    return (next(n for n in root.walk() if n.type == "polygon"),
            next(n for n in root.walk() if n.type == "circle"))


def test_relations_written_as_a_list_are_solved(ex):
    out = ex.execute("apply_code", {"code": TANGENT})
    assert out["sketches"][0]["ok"]
    poly, circle = _shapes(ex)
    pts = poly.params["points"]
    assert pts[1] == pytest.approx([50, 0]) and pts[2] == pytest.approx(
        [50, 30])
    assert circle.params["radius"] == pytest.approx(8)
    (ax, ay), (bx, by) = pts[2], pts[3]
    cx, cy = circle.params["x"], circle.params["y"]
    dist = abs((bx - ax) * (cy - ay) - (by - ay) * (cx - ax)) / math.hypot(
        bx - ax, by - ay)
    assert dist == pytest.approx(8, abs=1e-4)


def test_they_survive_the_program_round_trip(ex):
    ex.execute("apply_code", {"code": TANGENT})
    code = ex.execute("get_code", {})["code"]
    assert "kcad_constraints" in code
    ex.execute("new_document", {})
    ex._w._dirty = False
    out = ex.execute("apply_code", {"code": code})
    assert out["sketches"][0]["ok"]
    poly, _circle = _shapes(ex)
    assert poly.params["points"][2] == pytest.approx([50, 30])


def test_a_fix_with_no_point_holds_where_it_is_drawn(ex):
    out = ex.execute("apply_code", {"code": """union() {
      kcad_constraints = "[{\\"kind\\": \\"fix\\", \\"refs\\": [\\"0.p1\\"]}, {\\"kind\\": \\"length\\", \\"refs\\": [\\"0.l\\"], \\"value\\": 40}]";
      line(); }""".replace("line();", "hull() { translate([5, 5]) "
                           "circle(0.5); translate([25, 5]) circle(0.5); }")})
    assert out["sketches"][0]["ok"], out


def test_a_draft_written_in_code_is_a_true_frustum(ex):
    ex.execute("apply_code", {"code": "kcad_draft(angle = 20) "
                              "linear_extrude(33) square(120, center = true);"})
    a, b = 120, 120 - 2 * 33 * math.tan(math.radians(20))
    v = ex.execute("mass_properties", {})["volume"]
    assert v == pytest.approx(33 / 3 * (a * a + b * b + a * b), rel=1e-6)
