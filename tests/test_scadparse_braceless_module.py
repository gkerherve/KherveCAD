# KherveCAD — Copyright (C) 2026 Gwilherm Kerherve. GPL-3.0-or-later.
"""A module whose body is ONE statement with no braces, and a 2D module
called twice inside extrudes (the EL bracket, 2026-12-12: the definition
was skipped, every call kept as raw code, then "empty extrusion")."""

from khervecad import analysis, mesh, model, scadparse


def _vol(root):
    return analysis.mass_properties(
        [t[:3] for t in mesh.tessellate(root)])["volume"]


def test_a_braceless_2d_module_is_read():
    root, warnings = scadparse.parse_scad(
        "module sq() square([10, 20]);\n"
        "linear_extrude(height = 5) sq();\n")[:2]
    assert not any("unparseable" in w or "kept as OpenSCAD" in w
                   for w in warnings), warnings
    assert any(n.type == "rect" for n in root.walk())
    assert abs(_vol(root) - 1000.0) < 1e-6


def test_a_braceless_module_with_a_block_and_arguments():
    root = scadparse.parse_scad(
        "module b(s = 2) translate([1, 0, 0]) { cube(s); }\n"
        "b(4);\n")[0]
    cube = next(n for n in root.walk() if n.type == "cube")
    assert cube.params["x"] == 1.0
    assert abs(_vol(root) - 64.0) < 1e-6
    # what follows the module is read too
    root = scadparse.parse_scad(
        "module b() cube(2);\nb();\nsphere(1);")[0]
    assert any(n.type == "sphere" for n in root.walk())


def test_a_second_call_of_a_2d_module_is_no_empty_extrusion():
    root = scadparse.parse_scad(
        "module sq() square([10, 20]);\n"
        "linear_extrude(height = 5) sq();\n"
        "linear_extrude(height = 3) sq();\n")[0]
    assert any(n.type == "reference" for n in root.walk())
    assert model.validate(root) == {}
