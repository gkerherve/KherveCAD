# KherveCAD — GPL-3.0-or-later
"""A hollow body weighs as a shell, not a solid ball (26-WF-01 globe)."""
import math
import pytest

m = pytest.importorskip("manifold3d")
from khervecad import analysis


def _tris(solid):
    mesh = solid.to_mesh()
    p = mesh.vert_properties
    return [tuple(tuple(float(c) for c in p[i][:3]) for i in t)
            for t in mesh.tri_verts]


def test_hollow_sphere_keeps_its_cavity():
    shell = m.Manifold.sphere(10, 64) - m.Manifold.sphere(8, 64)
    v = analysis.mass_properties(analysis.united(_tris(shell)))["volume"]
    assert v == pytest.approx(shell.volume(), rel=1e-3)


def test_a_ball_inside_the_cavity_stays():
    shell = m.Manifold.sphere(10, 64) - m.Manifold.sphere(8, 64)
    ball = m.Manifold.sphere(3, 64)
    tris = _tris(shell) + _tris(ball)
    v = analysis.mass_properties(analysis.united(tris))["volume"]
    assert v == pytest.approx(shell.volume() + ball.volume(), rel=1e-3)
