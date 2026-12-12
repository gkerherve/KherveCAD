# KherveCAD — GPL-3.0-or-later
"""The Fillet / Chamfer window lists what was clicked (2026-12-12, the
user: "we can select lines, but then we don't see those lines selected
... a bit like the mirror"): a named row per edge or face, the row
picked lit orange on the part, Remove / Delete takes it out."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("KHERVECAD_DISABLE_ENGINE", "1")

from PyQt5.QtCore import Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def setup(app):
    from khervecad import toolbar_style
    from khervecad.mainwindow import MainWindow
    from khervecad.mcp_tools import McpToolExecutor
    win = MainWindow()
    win.resize(1600, 960)
    toolbar_style.apply(win, "SolidWorks", remember=False)
    win.show()
    QTest.qWait(200)
    ex = McpToolExecutor(win)
    ex.execute("apply_code", {"code": "cube([40, 30, 20]);"})
    yield win, ex
    win._dirty = False
    win.close()


def _pick_two(ex):
    out = ex.execute("mouse_script", {"speed": 0, "steps": [
        {"do": "tab", "name": "Features"},
        {"do": "press", "button": "fillet"},
        {"do": "view", "name": "Isometric"},
        {"do": "click", "in": "3d", "world": [20, 0, 20]},
        {"do": "click", "in": "3d", "world": [40, 15, 20]}]})
    assert out["completed"], out.get("stopped")


def _rows(lst):
    return [lst.item(i).text() for i in range(lst.count())]


def test_each_click_is_a_named_row(setup):
    win, ex = setup
    _pick_two(ex)
    lst = win._fillet_panel.lists["picks"]
    rows = _rows(lst)
    assert len(rows) == 2
    assert rows[0].startswith("Edge 1") and "40.0 mm" in rows[0]
    assert rows[1].startswith("Edge 2") and "30.0 mm" in rows[1]


def test_a_row_lights_its_edge_and_is_removed(setup):
    win, ex = setup
    _pick_two(ex)
    view = win.view3d
    lst = win._fillet_panel.lists["picks"]
    lst.setCurrentRow(1)
    hot = [p for ln in view.pick_lines_hot for p in ln]
    assert hot and all(abs(float(p[0]) - 40) < 1e-6 for p in hot)
    lst.setFocus()
    QTest.keyClick(lst, Qt.Key_Delete)
    assert len(_rows(lst)) == 1 and _rows(lst)[0].startswith("Edge 1")
    assert view.pick_lines_hot == []
    # OK applies only the edge left
    ex.execute("mouse_script", {"speed": 0, "steps": [{"do": "ok"}]})
    f = next(n for n in win.model.root.walk() if n.type == "fillet")
    assert len(f.params["edges"]) == 1
    assert abs(float(f.params["edges"][0][1])) < 1e-6   # y = 0 edge


def _filleted(win, ex):
    cube = next(n for n in win.model.root.walk() if n.type == "cube")
    out = ex.execute("fillet_edges", {
        "node_id": cube.id, "radius": 3,
        "edges": [[0, 0, 20, 40, 0, 20], [40, 0, 20, 40, 30, 20]]})
    assert "error" not in out
    f = next(n for n in win.model.root.walk() if n.type == "fillet")
    win.builder.active_tree().select_nodes([f])
    QTest.qWait(100)
    win.view3d.grab()                       # paint: the labels are placed
    return f


def _menu_texts(win, f, key, index):
    from PyQt5.QtWidgets import QMenu
    from khervecad import view3d_menu
    menu = QMenu(win)                        # kept alive by the window
    view3d_menu.fillet_menu(win, menu, f, key, index)
    return {a.text(): a for a in menu.actions() if a.text()}


def test_the_R_label_is_found_under_the_mouse(setup):
    win, ex = setup
    f = _filleted(win, ex)
    from khervecad import view3d_menu
    hits = win.view3d.label_hits
    assert len(hits) == 2
    pos = hits[1][0].center().toPoint()
    assert view3d_menu.feature_label_at(win, pos) == (f, "edges", 1)
    acts = _menu_texts(win, f, "edges", 1)
    names = [a for a in acts]
    assert names[1] == "Remove this R3 only"   # after its heading
    assert "Delete all 2 R3 of “Fillet edges 1”" in acts
    acts["Remove this R3 only"].trigger()
    assert f.params["edges"] == [[0, 0, 20, 40, 0, 20]]


def test_delete_fillet_keeps_the_part(setup):
    win, ex = setup
    f = _filleted(win, ex)
    _menu_texts(win, f, "edges", 0)[
        "Delete all 2 R3 of “Fillet edges 1”"].trigger()
    assert not any(n.type == "fillet" for n in win.model.root.walk())
    assert ex.execute("mass_properties", {})["volume"] == \
        pytest.approx(40 * 30 * 20, rel=1e-6)


def test_right_click_a_row_removes_it(setup):
    win, ex = setup
    _pick_two(ex)
    lst = win._fillet_panel.lists["picks"]
    pos = lst.visualItemRect(lst.item(0)).center()
    menu = lst.row_menu(pos)
    acts = [a for a in menu.actions() if a.text()]
    assert acts[0].text() == "Remove “Edge 1”"
    acts[0].trigger()
    menu.close()
    assert len(_rows(lst)) == 1 and "30.0 mm" in _rows(lst)[0]


def test_right_click_on_a_rounded_edge_finds_that_edge(app):
    """Not only the small R10 tag: a right-click on the rounded edge
    itself names that edge, so Remove takes only it (the part's Delete
    took every R10)."""
    from khervecad import mesh, toolbar_style, view3d_menu
    from khervecad.mainwindow import MainWindow
    from khervecad.mcp_tools import McpToolExecutor
    from PyQt5.QtCore import QPoint
    win = MainWindow()
    win.resize(1600, 960)
    toolbar_style.apply(win, "SolidWorks", remember=False)
    win.show()
    QTest.qWait(200)
    try:
        ex = McpToolExecutor(win)
        ex.execute("apply_code", {"code": (
            "linear_extrude(height = 25) polygon([[-70, 0], [70, 0], "
            "[70, 60], [30, 100], [-30, 100], [-70, 60]]);")})
        body = next(n for n in win.model.root.walk()
                    if n.type == "linear_extrude")
        edges = [[70, 0, 0, 70, 0, 25], [-70, 0, 0, -70, 0, 25],
                 [-70, 60, 0, -70, 60, 25], [70, 60, 0, 70, 60, 25]]
        ex.execute("fillet_edges", {"node_id": body.id, "radius": 10,
                                    "edges": edges})
        f = next(n for n in win.model.root.walk() if n.type == "fillet")
        view = win.view3d
        view.set_view("Isometric")
        view.fit()
        QTest.qWait(100)
        eye, right, up, forward = view._camera()
        # a point on the edge's screen line, a little off it
        a = view._project(eye, right, up, forward, (70, 0, 5))
        b = view._project(eye, right, up, forward, (70, 0, 20))
        pos = QPoint(int((a[0] + b[0]) / 2) + 4, int((a[1] + b[1]) / 2))
        assert view3d_menu.fillet_edge_at(win, pos) == (f, "edges", 0)
        full = ex.execute("mass_properties", {})["volume"]
        view3d_menu.remove_fillet_row(win, f, "edges", 0)
        QTest.qWait(50)
        assert len(f.params["edges"]) == 3            # only that one
        one = ex.execute("mass_properties", {})["volume"]
        # one 90° corner back: 10² − π·10²/4 ≈ 21.46 mm² over 25 mm
        assert one - full == pytest.approx(21.46 * 25, rel=0.05)
        # far from any edge: nothing
        c = view._project(eye, right, up, forward, (0, 30, 25))
        assert view3d_menu.fillet_edge_at(
            win, QPoint(int(c[0]), int(c[1]))) is None
    finally:
        win._dirty = False
        win.close()
