"""Fillet / chamfer chosen edges: geometry (fillet.py), the node, the
pick flow, the MCP tools and the real OpenSCAD engine.

Copyright (C) 2026 Gwilherm Kerherve

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.
"""

import math
import os
import shutil
import subprocess
from collections import Counter
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("KHERVECAD_DISABLE_ENGINE", "1")

from PyQt5.QtWidgets import QApplication

from khervecad import document, fillet, fillet_pick, mesh, scadparse
from khervecad.model import DocumentModel, validate


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _closed(tris) -> bool:
    count = Counter()
    for a, b, c in tris:
        for u, w in ((a, b), (b, c), (c, a)):
            count[(u, w)] += 1
    return all(n == 1 and count[(w, u)] == 1
               for (u, w), n in count.items())


def _volume(tris) -> float:
    total = 0.0
    for a, b, c in tris:
        total += (a[0] * (b[1] * c[2] - b[2] * c[1])
                  - a[1] * (b[0] * c[2] - b[2] * c[0])
                  + a[2] * (b[0] * c[1] - b[1] * c[0]))
    return total / 6.0


def _box(w=40.0, d=30.0, h=20.0):
    doc = DocumentModel()
    doc.set_global_fn(False)
    cube = doc.add_node("cube", dict(width=w, depth=d, height=h))
    return doc, cube


# ------------------------------------------------------------ geometry
def test_a_box_has_twelve_convex_creases_and_a_cylinder_two_rims(app):
    doc, _cube = _box()
    edges = fillet.crease_edges(mesh.tessellate(doc.root))
    assert len(edges) == 12 and all(e.convex for e in edges)
    assert all(abs(e.angle - 90) < 1e-6 for e in edges)
    other = DocumentModel()
    other.set_global_fn(False)
    other.add_node("cylinder", dict(radius_bottom=10.0, radius_top=10.0,
                                    height=20.0, segments=24))
    chains = fillet.chains(mesh.tessellate(other.root))
    assert [(c["segments"], c["closed"], c["convex"]) for c in chains] \
        == [(24, True, True), (24, True, True)]     # facets are not edges


def test_a_chain_stops_at_a_box_corner(app):
    doc, _cube = _box()
    chains = fillet.chains(mesh.tessellate(doc.root))
    assert len(chains) == 12
    assert all(c["segments"] == 1 and not c["closed"] for c in chains)


def test_an_extruded_l_profile_has_a_concave_edge(app):
    doc = DocumentModel()
    doc.set_global_fn(False)
    ext = doc.add_node("linear_extrude", dict(height=30.0))
    doc.add_node("polygon", dict(points=[[0, 0], [40, 0], [40, 10],
                                         [10, 10], [10, 30], [0, 30]]),
                 parent=ext)
    edges = fillet.crease_edges(mesh.tessellate(doc.root))
    concave = [e for e in edges if not e.convex]
    assert len(concave) == 1
    assert sorted([round(v, 3) for v in concave[0].a][:2]) == [10.0, 10.0]


def test_profile_is_tangent_to_both_faces():
    e = fillet.Edge((0.0, 0.0, 20.0), (40.0, 0.0, 20.0),
                    (0.0, 0.0, 1.0), (0.0, -1.0, 0.0), 90.0, True)
    u, v, pts = fillet.profile(e, 4.0, "round", 8)
    assert len(pts) == 2 + 8                     # E, TL, 7 arc pts, TR
    # a 90° corner: tangent points one radius from the edge, the arc
    # midpoint at radius * (sqrt2 - 1) from it along the bisector
    # (within GROW: the section is grown a hair so no face of the
    # cutter is coplanar with the part)
    assert math.hypot(*pts[1]) == pytest.approx(4.0, rel=0.01)
    assert math.hypot(*pts[-1]) == pytest.approx(4.0, rel=0.01)
    assert math.hypot(*pts[1 + 4]) == pytest.approx(4.0 * (math.sqrt(2) - 1),
                                                    rel=0.03)
    assert math.hypot(*pts[0]) > 0.0                # E pushed outward
    _u, _v, cham = fillet.profile(e, 4.0, "chamfer", 8)
    assert len(cham) == 3


def test_strips_are_closed_solids_and_cut_the_right_volume(app):
    doc, cube = _box()
    tris = mesh.tessellate(doc.root)
    result = fillet.compute(tris, [[0, 0, 20, 40, 0, 20]], 5.0)
    assert len(result["cuts"]) == 1 and not result["adds"]
    cut = result["cuts"][0]
    assert _closed(cut)
    # the kite prism minus the quarter cylinder, (1 - pi/4) r² L, plus
    # the six circular segments the chords leave inside the circle
    ideal = (1 - math.pi / 4) * 25 * 40
    theta = math.pi / 2 / 6
    segments = 6 * 12.5 * (theta - math.sin(theta)) * 40
    grown = (1 + fillet.GROW) ** 2                # the section is grown
    assert _volume(cut) == pytest.approx((ideal + segments) * grown,
                                         rel=0.003)


def test_one_seed_takes_a_whole_rim_and_seeds_dedupe(app):
    doc = DocumentModel()
    doc.set_global_fn(False)
    doc.add_node("cylinder", dict(radius_bottom=10.0, radius_top=10.0,
                                  height=20.0, segments=24))
    tris = mesh.tessellate(doc.root)
    rim = [c for c in fillet.chains(tris) if c["centre"][2] > 10][0]
    seeds = [rim["seed"], rim["seed"]]         # twice: one chain
    result = fillet.compute(tris, seeds, 3.0)
    assert result["chains"] == 1 and len(result["cuts"]) == 1
    assert _closed(result["cuts"][0])


def test_a_remembered_edge_survives_a_resize_but_not_removal(app):
    doc, cube = _box()
    tris = mesh.tessellate(doc.root)
    seed = [0, 0, 20, 40, 0, 20]
    assert not fillet.compute(tris, [seed], 2.0)["missing"]
    # the same edge, nudged a little: still found
    assert not fillet.compute(tris, [[0.2, 0.1, 20.1, 40.1, 0, 20]],
                              2.0)["missing"]
    # an edge that is not there any more
    assert fillet.compute(tris, [[0, 15, 20, 40, 15, 20]], 2.0)["missing"]


# ---------------------------------------------------------- the node
def test_the_node_validates_previews_and_compiles(app):
    doc, cube = _box()
    node = doc.wrap_nodes([cube], "fillet")
    assert validate(doc.root) == {}               # no edges yet: fine
    node.params.update(radius=4.0, edges=[[0, 0, 20, 40, 0, 20]])
    assert validate(doc.root) == {}
    tris = mesh.tessellate(doc.root)
    assert tris and _closed(tris)                 # preview: the child
    code = doc.to_scad()
    assert "module kcad_fillet(" in code
    assert "kcad_fillet(radius = 4" in code and "cuts = [" in code
    assert "cube(" in code
    assert mesh.uses_booleans(doc.root)           # badge: approximated


def test_the_fillet_round_trips_through_its_program(app, tmp_path):
    doc, cube = _box()
    node = doc.wrap_nodes([cube], "fillet")
    node.params.update(radius=3.0, kind="chamfer", detail=4,
                       edges=[[0, 0, 20, 40, 0, 20], [40, 0, 20, 40, 30, 20]])
    code1 = doc.to_scad()
    path = tmp_path / "fillet.scad"
    document.export_scad(doc, str(path))
    other = DocumentModel()
    other.set_global_fn(False)
    assert not scadparse.import_scad(other, str(path))
    assert other.to_scad().splitlines()[3:] == code1.splitlines()[3:]
    back = next(n for n in other.root.walk() if n.type == "fillet")
    assert back.params["kind"] == "chamfer" and back.params["detail"] == 4
    assert len(back.params["edges"]) == 2
    assert [c.type for c in back.children] == ["cube"]


def test_a_coarse_2d_outline_pass_never_bakes_a_coarse_cutter(app):
    """The sketch view tessellates parts under a detail cap; the cut
    written into the program must still be built round the full rim
    (a coarse one left saw-teeth in the exact render)."""
    doc = DocumentModel()
    doc.set_global_fn(True, 45)
    cyl = doc.add_node("cylinder", dict(radius_bottom=10.0, radius_top=10.0,
                                        height=12.0, segments=24))
    node = doc.wrap_nodes([cyl], "fillet")
    node.params.update(radius=2.0, edges=[[10.0, 0.0, 12.0, 9.6593,
                                           2.5882, 12.0]])
    from khervecad import bake
    fillet._CACHE.clear()
    mesh.selected_world_tris(doc.root, {node.id}, detail=12,
                             fn=doc.effective_fn())          # the 2D view
    # then the program: codegen bakes under the document's $fn
    mesh._set_fn(45)
    try:
        after_coarse = fillet.baked(node, bake._codegen_env(node))
    finally:
        mesh._set_fn(None)
    full = fillet.compute(mesh.tessellate(cyl, fn=45),
                          node.params["edges"], 2.0)
    assert full["cuts"] and after_coarse["cuts"]
    assert len(after_coarse["cuts"][0]) == len(full["cuts"][0])
    assert len(full["cuts"][0]) == 45 * 2 * (2 + 6)        # a 45-ring
    # and what the program carries is that 45-ring cutter
    code = doc.to_scad()
    assert code.count("[") > 45 * 8                         # its points


def test_fillet_validation(app):
    doc = DocumentModel()
    doc.set_global_fn(False)
    empty = doc.add_node("fillet")
    flat = doc.add_node("fillet")
    doc.add_node("circle", parent=flat)
    loop = doc.add_node("for_loop")
    nested = doc.add_node("fillet", parent=loop)
    doc.add_node("cube", parent=nested)
    gone = doc.add_node("fillet", dict(edges=[[0, 15, 20, 40, 15, 20]]))
    doc.add_node("cube", parent=gone)
    short = doc.add_node("fillet", dict(edges=[[0, 0]]))
    doc.add_node("cube", parent=short)
    errors = validate(doc.root)
    assert "empty" in errors[empty.id]
    assert "2D" in errors[flat.id]
    assert "for" in errors[nested.id]
    assert "not found" in errors[gone.id]
    assert "6 values" in errors[short.id]


def test_the_example_loads_and_validates(app):
    from khervecad import examples
    doc = DocumentModel()
    build = next(b for n, _c, b in examples.EXAMPLES if "fillet" in n)
    examples.load_example(doc, build)
    assert validate(doc.root) == {}
    assert len(mesh.tessellate(doc.root)) > 100


# ---------------------------------------------------------- picking
@pytest.fixture
def window(app):
    from khervecad.mainwindow import MainWindow
    win = MainWindow()
    yield win
    win._dirty = False
    win.close()


def test_picking_an_edge_and_a_face_adds_local_seeds(window):
    model = window.model
    model.set_global_fn(False)
    move = model.add_node("translate", dict(x=100.0, y=0.0, z=0.0))
    cube = model.add_node("cube", dict(width=40.0, depth=30.0,
                                       height=20.0), parent=move)
    node = model.wrap_nodes([cube], "fillet")
    assert fillet_pick.start(window, node)
    assert window.view3d._pick_cb is not None
    world, local = fillet_pick.meshes(window, node)
    assert len(world) == len(local)
    # the world edge sits at x = 100..140; the seed is stored local
    seg = [[100.0, 0.0, 20.0], [140.0, 0.0, 20.0]]
    seeds = fillet_pick.seeds_from_pick(dict(kind="edge", seg=seg),
                                        world, local)
    assert seeds == [[0.0, 0.0, 20.0, 40.0, 0.0, 20.0]]
    # a face: every crease round the top
    top = [t for t in world if all(abs(v[2] - 20.0) < 1e-9 for v in t)]
    seeds = fillet_pick.seeds_from_pick(dict(kind="face", tris=top),
                                        world, local)
    assert len(seeds) == 4
    # the live flow: a click is kept pending (drawn, not rebuilt), Esc
    # writes every pick in ONE change and selects the fillet
    before = list(node.params.get("edges") or [])
    window.view3d._pick_cb(dict(kind="edge", seg=seg), node)
    assert (node.params.get("edges") or []) == before   # no rebuild yet
    assert window.view3d.pick_lines                     # but drawn
    assert window.view3d._pick_cb is not None         # re-armed
    # a second click on the same edge takes it out, a third puts it
    # back (SolidWorks' toggle)
    window.view3d._pick_cb(dict(kind="edge", seg=seg), node)
    window.view3d._pick_cb(dict(kind="edge", seg=seg), node)
    changes = []
    model.node_changed.connect(lambda n: changes.append(n))
    window.view3d.cancel_pick()
    assert window.view3d._pick_cb is None
    assert node.params["edges"] == [[0.0, 0.0, 20.0, 40.0, 0.0, 20.0]]
    assert changes.count(node) == 1                   # one rebuild
    assert validate(model.root) == {}


def test_the_toolbar_wraps_and_starts_the_pick(window):
    model = window.model
    cube = model.add_node("cube")
    window.builder.active_tree().select_nodes([cube])
    window._apply_operation("fillet")
    assert cube.parent.type == "fillet"
    assert window.view3d._pick_cb is not None
    window.view3d.cancel_pick()


# ---------------------------------------------------------- MCP tools
def test_mcp_lists_edges_and_fillets_by_chain(window):
    from khervecad.mcp_tools import McpToolExecutor
    ex = McpToolExecutor(window)
    model = window.model
    model.set_global_fn(False)
    cyl = model.add_node("cylinder", dict(radius_bottom=10.0,
                                          radius_top=10.0, height=20.0,
                                          segments=24))
    listed = ex.execute("list_edges", {"node_id": cyl.id})
    assert len(listed["edges"]) == 2
    assert all(e["closed"] and e["segments"] == 24 for e in listed["edges"])
    top = next(i for i, e in enumerate(listed["edges"])
               if e["centre"][2] > 10)
    out = ex.execute("fillet_edges", {"node_id": cyl.id, "chains": [top],
                                      "radius": 2.5})
    node = model.find(out["fillet"])
    assert node.type == "fillet" and cyl.parent is node
    assert out["edges"] == 1 and "error" not in out
    # adding by seed row to the same fillet, through the child
    bottom = [e for e in listed["edges"] if e["centre"][2] <= 10][0]
    again = ex.execute("fillet_edges", {"node_id": cyl.id,
                                        "edges": [bottom["seed"]]})
    assert again["fillet"] == node.id and again["edges"] == 2


# ---------------------------------------------------------- the engine
def _openscad_binary():
    for candidate in (shutil.which("openscad"), "/opt/homebrew/bin/openscad",
                      "/usr/local/bin/openscad",
                      "/Applications/OpenSCAD.app/Contents/MacOS/OpenSCAD"):
        if candidate and Path(candidate).exists():
            return candidate
    return None


def test_the_cut_follows_the_document_segment_count(app, tmp_path):
    """The rim was picked on a 24-segment cylinder, but the document's
    common $fn renders it with 45: the cut must be built for the rim
    OpenSCAD draws, or it straddles the wrong facets and misses."""
    binary = _openscad_binary()
    if binary is None:
        pytest.skip("OpenSCAD is not installed")
    from khervecad import engine
    doc = DocumentModel()
    doc.set_global_fn(False)
    cyl = doc.add_node("cylinder", dict(radius_bottom=10.0, radius_top=10.0,
                                        height=12.0, segments=24))
    rim = [c for c in fillet.chains(mesh.tessellate(doc.root))
           if c["centre"][2] > 6][0]
    node = doc.wrap_nodes([cyl], "fillet")
    node.params.update(radius=2.0, edges=[rim["seed"]])
    doc.set_global_fn(True, 45)                  # now everything is 45
    assert validate(doc.root) == {}
    scad, stl = tmp_path / "rim.scad", tmp_path / "rim.stl"
    scad.write_text(doc.to_scad())
    assert "$fn=45" in scad.read_text() or "$fn = 45" in scad.read_text()
    run = subprocess.run([binary, "-o", str(stl), str(scad)],
                         capture_output=True, text=True, timeout=180)
    assert run.returncode == 0, run.stderr[-1500:]
    exact = engine.parse_stl(str(stl))
    plain = math.pi * 100 * 12 * (math.sin(2 * math.pi / 45) * 45
                                  / (2 * math.pi))
    removed = (1 - math.pi / 4) * 4 * 2 * math.pi * 9   # torus corner
    assert _volume(exact) == pytest.approx(plain - removed, rel=0.02)


def test_openscad_rounds_the_edge_to_the_analytic_volume(app, tmp_path):
    binary = _openscad_binary()
    if binary is None:
        pytest.skip("OpenSCAD is not installed")
    from khervecad import engine
    doc, cube = _box()
    node = doc.wrap_nodes([cube], "fillet")
    node.params.update(radius=5.0, edges=[[0, 0, 20, 40, 0, 20]])
    scad, stl = tmp_path / "fillet.scad", tmp_path / "fillet.stl"
    scad.write_text(doc.to_scad())
    run = subprocess.run([binary, "-o", str(stl), str(scad)],
                         capture_output=True, text=True, timeout=180)
    assert run.returncode == 0, run.stderr[-1500:]
    exact = engine.parse_stl(str(stl))
    assert _volume(exact) == pytest.approx(
        40 * 30 * 20 - (1 - math.pi / 4) * 25 * 40, rel=0.002)


def test_a_face_rim_is_one_mitred_loop(app):
    """The user's L plate, top face filleted: each edge was its own
    square-ended strip, so every corner kept a point and the inside
    corner was notched; and the mitre doubled the cut down the sides."""
    import math
    from khervecad import analysis, mesh
    from khervecad.model import DocumentModel
    m = DocumentModel()
    m.set_global_fn(False)
    ext = m.add_node("linear_extrude", dict(height=10))
    m.add_node("polygon", dict(points=[[0, 0], [40, 0], [40, 10],
                                       [10, 10], [10, 40], [0, 40]]),
               parent=ext)
    f = m.wrap_nodes([ext], "fillet")
    f.params.update(radius=3, detail=12)
    world = mesh.tessellate(ext)
    top = [t for t in world if all(abs(v[2] - 10) < 1e-9 for v in t)]
    f.params["edges"] = fillet_pick.seeds_from_pick(
        dict(kind="face", tris=top), world, world)
    result = fillet.baked(f, {})
    assert result["chains"] == 1 and len(result["cuts"]) == 1
    tris = mesh.tessellate(f)
    removed = 7000 - analysis.mass_properties(tris)["volume"]
    rim = 160 * 9 * (1 - math.pi / 4)        # the straight runs alone
    assert rim * 0.9 < removed < rim * 1.05
    assert analysis.print_check(tris)["checks"][0]["status"] == "pass"


def test_a_picked_face_rounds_holes_cut_later(app):
    """The user filleted the L's top face, then cut two circles into it:
    the face's edges had been stored, so the holes stayed sharp. The
    face itself is kept and its edges found again on every rebuild."""
    from khervecad import mesh, scadparse
    from khervecad.model import DocumentModel
    m = DocumentModel()
    m.set_global_fn(False)
    ext = m.add_node("linear_extrude", dict(height=10))
    diff = m.add_node("difference", {}, parent=ext)
    m.add_node("polygon", dict(points=[[0, 0], [40, 0], [40, 10],
                                       [10, 10], [10, 40], [0, 40]]),
               parent=diff)
    f = m.wrap_nodes([ext], "fillet")
    f.params["radius"] = 1
    world = mesh.tessellate(ext)
    top = [t for t in world if all(abs(v[2] - 10) < 1e-9 for v in t)]
    row = fillet_pick.face_from_pick(dict(kind="face", tris=top),
                                     world, world)
    f.params["faces"] = [row]
    assert fillet.baked(f, {})["chains"] == 1
    m.add_node("circle", dict(x=30, y=5, radius=3), parent=diff)
    m.add_node("circle", dict(x=5, y=30, radius=3), parent=diff)
    assert fillet.baked(f, {})["chains"] == 3        # both rims too
    root, warnings = scadparse.parse_scad(m.to_scad())
    assert not warnings
    g = next(n for n in root.walk() if n.type == "fillet")
    assert g.params["faces"] == [row]


@pytest.mark.parametrize("kind", ["chamfer", "round"])
def test_three_edges_meeting_get_a_corner_piece(app, kind):
    """The user chamfered a face's rim and the upright edge under one of
    its corners: the strips stopped square there and a sliver stood up.
    Bevel's corner piece now fills it, watertight."""
    from khervecad import analysis, mesh
    from khervecad.model import DocumentModel
    m = DocumentModel()
    m.set_global_fn(False)
    cube = m.add_node("cube", dict(width=20, depth=20, height=10))
    f = m.wrap_nodes([cube], "fillet")
    f.params.update(radius=2, kind=kind, detail=8)
    world = mesh.tessellate(cube)
    top = [t for t in world if all(abs(v[2] - 10) < 1e-9 for v in t)]
    f.params["faces"] = [fillet_pick.face_from_pick(
        dict(kind="face", tris=top), world, world)]
    f.params["edges"] = [[20, 0, 0, 20, 0, 10]]
    result = fillet.baked(f, {})
    assert len(result["cuts"]) == 3             # 2 runs + the corner
    tris = mesh.tessellate(f)
    assert analysis.print_check(tris)["checks"][0]["status"] == "pass"


def test_a_filleted_face_and_edge_follow_a_taller_extrusion():
    """The user: changing the extrusion's height left the fillet behind
    (it stayed at the old height); the face / edge picked must follow."""
    from khervecad import fillet, mesh
    from khervecad.model import DocumentModel
    for which in ("faces", "edges"):
        m = DocumentModel()
        ext = m.add_node("linear_extrude", dict(height=10))
        m.add_node("rect", dict(width=20, height=20), parent=ext)
        f = m.wrap_nodes([ext], "fillet")
        m.set_param(f, "radius", 2)
        if which == "faces":
            m.set_param(f, "faces", [[10, 10, 10, 0, 0, 1]])   # the top
        else:
            m.set_param(f, "edges", [[0, 0, 10, 20, 0, 10]])   # a top edge
        env = {}
        first = fillet.baked(f, env)
        assert first["cuts"] and not first["missing"]
        assert len(f.params[which][0]) == 6       # the picks unchanged
        assert f.params[fillet.PLACES]            # their place kept
        m.set_param(ext, "height", 30)
        again = fillet.baked(f, env)
        assert not again["missing"], which
        # the cut sits at the NEW top
        zs = [p[2] for tri in again["cuts"][0] for p in tri]
        assert max(zs) == pytest.approx(30, abs=0.6), which



@pytest.mark.parametrize("kind", ["round", "chamfer"])
def test_an_inside_corner_follows_a_widened_leg(app, kind):
    """2026-11-10, the user: a fillet or chamfer stopped working once a
    Smart Dimension changed the part. An L's inside corner moves from a
    quarter to half way across its box when a leg is widened — past the
    box-fraction tolerance; the faces meeting at it (remembered with its
    place) find it however far it went."""
    from khervecad.anchors import doc_env
    m = DocumentModel()
    fil = m.add_node("fillet", dict(radius=2, kind=kind, detail=6,
                                     edges=[[10, 10, 0, 10, 10, 10]]))
    ext = m.add_node("linear_extrude", dict(height=10), parent=fil)
    poly = m.add_node("polygon", dict(x=0, y=0, points=[
        [0, 0], [40, 0], [40, 10], [10, 10], [10, 30], [0, 30]]),
        parent=ext)
    env = doc_env(m)
    assert not fillet.baked(fil, env)["missing"]
    for pts in ([[0, 0], [40, 0], [40, 20], [20, 20], [20, 30], [0, 30]],
                [[0, 0], [60, 0], [60, 25], [25, 25], [25, 50], [0, 50]]):
        m.set_param(poly, "points", pts)
        got = fillet.baked(fil, env)
        assert not got["missing"]
        assert got["adds"]                   # the inside corner, filled
        assert fillet.check(fil, env) is None


def test_a_picked_face_follows_a_rib_made_longer(app):
    """2026-11-10, the user: a round picked on a triangular rib's sloped
    FACE vanished when a Smart Dimension made the rib 25 -> 35 long —
    the slope tilted, and the face was looked for by its exact
    direction. It is found again facing about the same way."""
    import math
    from khervecad.anchors import doc_env
    m = DocumentModel()
    a = math.atan2(14, 25)
    fil = m.add_node("fillet", dict(radius=2, kind="round", detail=6,
                                     edges=[], faces=[[-7.5, 0, 17,
                                                       math.sin(a), 0,
                                                       math.cos(a)]]))
    base = m.add_node("translate", dict(x=-30, y=-15, z=0), parent=fil)
    m.add_node("cube", dict(width=60, depth=30, height=10), parent=base)
    rot = m.add_node("rotate", dict(x=90, y=0, z=0), parent=fil)
    ext = m.add_node("linear_extrude", dict(height=20, center=True),
                     parent=rot)
    tri = m.add_node("polygon", dict(x=0, y=0, points=[
        [-20, 10], [-20, 24], [5, 10]]), parent=ext)
    env = doc_env(m)
    assert not fillet.baked(fil, env)["missing"]
    for end in (15, 25):
        m.set_param(tri, "points", [[-20, 10], [-20, 24], [end, 10]])
        got = fillet.baked(fil, env)
        assert not got["missing"], end
        assert got["cuts"] or got["adds"]


def _fins(rows) -> int:
    """Faces folded back on each other: hair-thin fins a cut left."""
    return sum(1 for e in fillet.crease_edges([r[0] for r in rows])
               if e.angle > 177)


def test_a_tilted_face_on_a_faceted_side_leaves_no_fins(app):
    """Exercise 8's clevis: the big faces lean 2 degrees over the R24
    rim's facets, and the mitre put the cutter's leg off each ridge —
    a fin stood at every facet joint."""
    m = DocumentModel()
    m.set_global_fn(False)
    d = m.add_node("difference", {})
    ext = m.add_node("linear_extrude", dict(height=10), parent=d)
    m.add_node("circle", dict(radius=20, segments=48), parent=ext)
    tr = m.add_node("translate", dict(x=0, y=0, z=8), parent=d)
    ro = m.add_node("rotate", dict(x=2, y=0, z=0), parent=tr)
    up = m.add_node("translate", dict(x=0, y=0, z=50), parent=ro)
    m.add_node("cube", dict(width=100, depth=100, height=100,
                            center=True), parent=up)
    f = m.wrap_nodes([d], "fillet")
    f.params.update(radius=2)
    s, c = math.sin(math.radians(2)), math.cos(math.radians(2))
    f.params["faces"] = [[0, 0, 8, 0, -s, c]]
    rows = fillet.tess(f, {}, None, set(), False)
    assert fillet.baked(f, {})["chains"] == 1
    assert _fins(rows) == 0


def test_a_picked_face_rounds_on_round_a_tangent_end(app):
    """SolidWorks' tangent propagation: the clevis arms' flat faces stop
    where their round ends begin, and the fillet stopped there square."""
    m = DocumentModel()
    m.set_global_fn(False)
    rot = m.add_node("rotate", dict(x=90, y=0, z=0))
    ext = m.add_node("linear_extrude", dict(height=10), parent=rot)
    end = [[30 + 3 * math.sin(math.radians(a)),
            3 - 3 * math.cos(math.radians(a))] for a in range(15, 180, 15)]
    m.add_node("polygon", dict(points=[[0, 0], [30, 0]] + end +
                               [[30, 6], [0, 6]]), parent=ext)
    tris = mesh.tessellate(rot)
    result = fillet.compute(tris, [], 1, faces=[[15, -5, 6, 0, 0, 1]])
    reach = max(v[0] for body in result["cuts"] for t in body for v in t)
    assert reach > 32.9


def test_a_picked_face_does_not_run_on_round_a_turn(app):
    """...but only along near-tangent creases: at 35 degrees the clevis
    face's rim ran on under the boss and the cutter folded there."""
    edges = [fillet.Edge((0, 0, 0), (10, 0, 0), (0, 0, 1), (0, -1, 0),
                         90, True),
             fillet.Edge((10, 0, 0), (20, math.tan(math.radians(24)) * 10,
                                      0), (0, 0, 1), (0, -1, 0), 90, True)]
    run = fillet.chain(edges, edges[0], fillet.FACE_TURN)
    assert len(run["edges"]) == 1


def test_the_cut_preview_is_kept_between_asks(app, monkeypatch):
    """The window asks for the same fillet preview several times after
    one edit (3D, selection, 2D, mass bar): the boolean and its weld run
    once, and a new radius runs them again."""
    from khervecad import csg
    if not csg.available():
        pytest.skip("needs Manifold")
    doc, cube = _box()
    node = doc.wrap_nodes([cube], "fillet")
    node.params.update(radius=4.0, edges=[[0, 0, 20, 40, 0, 20]])
    calls = []
    real = csg.boolean
    monkeypatch.setattr(csg, "boolean",
                        lambda *a, **k: calls.append(1) or real(*a, **k))
    first = mesh.tessellate(doc.root)
    again = mesh.tessellate(doc.root)
    assert len(calls) == 1 and _volume(first) == pytest.approx(_volume(again))
    node.params["radius"] = 6.0
    smaller = mesh.tessellate(doc.root)
    assert len(calls) == 2 and _volume(smaller) < _volume(first)


def _cut_box(cut):
    xs = [p[k] for t in cut for p in t for k in (0,)]
    ys = [p[1] for t in cut for p in t]
    zs = [p[2] for t in cut for p in t]
    return min(xs), max(ys) - min(ys), max(zs) - min(zs)


@pytest.mark.parametrize("uneven, area", [
    ((2.0, 0.0, False), 0.5 * 4 * 2),            # distance-distance
    ((2.0, 0.0, True), 0.5 * 4 * 2),             # flipped
    ((0.0, 30.0, False), 0.5 * 4 * 4 * math.tan(math.radians(30))),
    ((0.0, 45.0, False), 0.5 * 4 * 4),           # 45° = even
])
def test_an_uneven_chamfer_cuts_its_own_triangle(app, uneven, area):
    # SolidWorks' distance-distance and angle-distance (the wheel's
    # spoke chamfer was 4.1 to 4.4 mm wide: an even one cannot)
    doc, cube = _box()
    tris = mesh.tessellate(doc.root)
    result = fillet.compute(tris, [[0, 0, 20, 40, 0, 20]], 4.0, "chamfer",
                            uneven_=uneven)
    cut = result["cuts"][0]
    assert _closed(cut)
    grown = (1 + fillet.GROW) ** 2
    assert _volume(cut) == pytest.approx(area * 40 * grown, rel=0.003)


def test_flip_swaps_the_two_distances(app):
    doc, cube = _box()
    tris = mesh.tessellate(doc.root)
    seed = [[0, 0, 20, 40, 0, 20]]
    a = fillet.compute(tris, seed, 4.0, "chamfer",
                       uneven_=(1.0, 0.0, False))["cuts"][0]
    b = fillet.compute(tris, seed, 4.0, "chamfer",
                       uneven_=(1.0, 0.0, True))["cuts"][0]
    _x, dy_a, dz_a = _cut_box(a)
    _x, dy_b, dz_b = _cut_box(b)
    assert {round(dy_a), round(dz_a)} == {4, 1}
    assert round(dy_a) == round(dz_b) and round(dz_a) == round(dy_b)


def test_an_uneven_chamfer_round_trips_through_scad(app):
    doc, cube = _box()
    node = doc.wrap_nodes([cube], "fillet")
    node.params.update(kind="chamfer", radius=4.0, distance2=2.0,
                       flip=True, edges=[[0, 0, 20, 40, 0, 20]])
    code = doc.to_scad()
    assert "distance2 = 2" in code and "flip = true" in code
    back, _warn = scadparse.parse_scad(code)
    f = next(n for n in back.walk() if n.type == "fillet")
    assert f.params["distance2"] == 2 and f.params["flip"] is True


def test_a_large_round_gets_enough_segments(app):
    """A R32 round at the default detail was 6 chords: 0.2 % of the
    part's material too much cut away (the angle bracket's fillet)."""
    doc, cube = _box(100.0, 60.0, 50.0)
    node = doc.wrap_nodes([cube], "fillet")
    node.params.update(radius=32.0, edges=[[0, 0, 50, 100, 0, 50]])
    vol = _volume(mesh.tessellate(doc.root))
    ideal = 100 * 60 * 50 - (1 - math.pi / 4) * 32 ** 2 * 100
    assert abs(vol - ideal) / ideal < 0.0003
