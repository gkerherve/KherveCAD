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
