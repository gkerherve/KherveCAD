"""The Code tab's OpenSCAD menu (2026-12-14, the user: "a menu with
everything OpenSCAD can do — group, polyhedron, line..."): every
statement of the language, grouped as OpenSCAD's own cheat sheet groups
them; a click puts a ready-to-edit snippet at the cursor, indented like
the line it lands on.

Copyright (C) 2026 Gwilherm Kerherve

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.
"""

from PyQt5.QtWidgets import QMenu

from . import language

#: (group, [(label, snippet)]) — "|" marks where the cursor ends
GROUPS = [
    ("2D shapes", [
        ("circle", "circle(r = 10|);"),
        ("square", "square([20, 10|], center = true);"),
        ("polygon", "polygon(points = [[0, 0], [20, 0], [10, 15|]]);"),
        ("text", 'text("Hello|", size = 10, halign = "center");'),
        ("import (SVG / DXF)", 'import("|drawing.svg");'),
        ("projection", "projection(cut = false) {\n    |\n}"),
    ]),
    ("3D solids", [
        ("cube", "cube([10, 10, 10|], center = true);"),
        ("sphere", "sphere(r = 10|);"),
        ("cylinder", "cylinder(h = 20, r = 5|, center = false);"),
        ("cone", "cylinder(h = 20, r1 = 10, r2 = 0|);"),
        ("polyhedron", "polyhedron(\n    points = [[0, 0, 0], [10, 0, 0],"
                       " [0, 10, 0], [0, 0, 10]],\n    faces = [[0, 1, 2],"
                       " [0, 3, 1], [0, 2, 3], [1, 3, 2]]|);"),
        ("import (STL / 3MF)", 'import("|part.stl");'),
        ("surface", 'surface(file = "|heights.dat", center = true);'),
    ]),
    ("Transformations", [
        ("translate", "translate([0, 0, 0|]) {\n    \n}"),
        ("rotate", "rotate([0, 0, 90|]) {\n    \n}"),
        ("scale", "scale([1, 1, 1|]) {\n    \n}"),
        ("resize", "resize([20, 20, 0|]) {\n    \n}"),
        ("mirror", "mirror([1, 0, 0|]) {\n    \n}"),
        ("multmatrix", "multmatrix([[1, 0, 0, 0], [0, 1, 0, 0],"
                       " [0, 0, 1, 0]|]) {\n    \n}"),
        ("color", 'color("steelblue"|) {\n    \n}'),
        ("offset", "offset(r = 2|) {\n    \n}"),
        ("hull", "hull() {\n    |\n}"),
        ("minkowski", "minkowski() {\n    |\n}"),
    ]),
    ("Booleans", [
        ("union (group)", "union() {\n    |\n}"),
        ("difference", "difference() {\n    |\n}"),
        ("intersection", "intersection() {\n    |\n}"),
    ]),
    ("Extrusion", [
        ("linear_extrude", "linear_extrude(height = 10|, twist = 0,"
                           " scale = 1) {\n    \n}"),
        ("rotate_extrude", "rotate_extrude(angle = 360|) {\n    \n}"),
    ]),
    ("Control & modules", [
        ("for", "for (i = [0 : 1 : 9|]) {\n    \n}"),
        ("intersection_for", "intersection_for (i = [0 : 2|]) {\n    \n}"),
        ("if / else", "if (true|) {\n    \n} else {\n    \n}"),
        ("let", "let (a = 1|) {\n    \n}"),
        ("module", "module part(size = 10|) {\n    cube(size);\n}"),
        ("function", "function double(x) = 2 * x|;"),
        ("children()", "children(|);"),
        ("echo", 'echo("value", |);'),
        ("assert", 'assert(|true, "message");'),
        ("render", "render() {\n    |\n}"),
    ]),
    ("Variables & files", [
        ("variable", "size = 10|;"),
        ("$fn (segments)", "$fn = 64|;"),
        ("$fa / $fs", "$fa = 6; $fs = 0.5|;"),
        ("$t (animation)", "angle = 360 * $t|;"),
        ("include <>", "include <|BOSL2/std.scad>"),
        ("use <>", "use <|MCAD/involute_gears.scad>"),
    ]),
    ("Debug modifiers", [
        ("# highlight", "#"), ("% see-through", "%"),
        ("! show only this", "!"), ("* disable", "*"),
    ]),
    ("Maths", [
        ("sin / cos / tan", "sin(|30)"), ("sqrt", "sqrt(|2)"),
        ("pow", "pow(|2, 3)"), ("abs", "abs(|-1)"),
        ("min / max", "max(|1, 2)"), ("norm", "norm(|[3, 4])"),
        ("len", "len(|list)"), ("concat", "concat(|[1], [2])"),
        ("list comprehension", "[for (i = [0 : 9]) i * i|]"),
        ("lookup", "lookup(|5, [[0, 0], [10, 1]])"),
        ("str", 'str("|a", 1)'), ("rands", "rands(0, 1, 5|)"),
    ]),
]


def insert(editor, snippet):
    """Put *snippet* at the cursor, its lines indented like the cursor's
    line, the cursor left where the snippet's "|" was."""
    cur = editor.textCursor()
    line = cur.block().text()
    pad = line[:len(line) - len(line.lstrip())]
    text = snippet.replace("\n", "\n" + pad)
    mark = text.find("|")
    text = text.replace("|", "", 1)
    start = cur.selectionStart()
    cur.insertText(text)
    if mark >= 0:
        cur.setPosition(start + mark)
        editor.setTextCursor(cur)
    editor.setFocus()


def menu(editor, parent=None):
    m = QMenu(language.tr("OpenSCAD"), parent)
    m.setToolTipsVisible(True)
    for group, items in GROUPS:
        sub = m.addMenu(language.tr(group))
        for label, snippet in items:
            act = sub.addAction(label)
            act.setToolTip(snippet.replace("|", ""))
            act.triggered.connect(
                lambda _c=False, s=snippet: insert(editor, s))
    return m
