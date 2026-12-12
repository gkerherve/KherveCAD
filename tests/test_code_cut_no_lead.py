# KherveCAD — GPL-3.0-or-later
"""A pocket written in code starts where the program says: the cut lead
(0.01 mm behind a GUI cut's sketch plane) is not added to it — the Small
hollow box's floor came out 0.01 mm thin, 0.35 % of its volume."""
import pytest

from khervecad import mesh, model, scadparse
from khervecad.analysis import mass_properties

CODE = """
difference() {
    linear_extrude(height = 7) square([40, 20]);
    translate([5, 5, 1.6]) linear_extrude(height = 6) square([30, 10]);
}
"""


def test_a_written_pocket_has_no_lead():
    m = model.DocumentModel()
    root, _warn = scadparse.parse_scad(CODE)
    m.root = root
    ext = [n for n in root.walk() if n.type == "linear_extrude"]
    assert all(model.cut_lead(n) == 0 for n in ext)
    assert "height2" not in root.to_scad() if hasattr(root, "to_scad") \
        else True
    vol = mass_properties(mesh.tessellate(root))["volume"]
    assert vol == pytest.approx(40 * 20 * 7 - 30 * 10 * 5.4, rel=1e-6)


def test_a_gui_cut_keeps_its_lead():
    ext = model.CadNode("linear_extrude", "Linear extrude",
                        dict(model.NODE_TYPES["linear_extrude"]["params"]))
    diff = model.CadNode("difference", "Difference", {})
    cube = model.CadNode("cube", "Cube",
                         dict(model.NODE_TYPES["cube"]["params"]))
    for child in (cube, ext):
        diff.children.append(child)
        child.parent = diff
    assert model.cut_lead(ext) == model.CUT_LEAD
