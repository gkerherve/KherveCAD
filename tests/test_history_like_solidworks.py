# KherveCAD — GPL-3.0-or-later
"""History reads like SolidWorks' FeatureManager (2026-12-12, the user:
"check if it's how it is presented in SolidWorks"). On the flange built
by mouse it read

    Cut-Extrude 1 ▸ Sketch 1 · Body ▸ Boss-Extrude 1 ▸ Circle 1 ·
    Fillet 1 · Boss-Extrude 2 · Combine-Subtract 1 · Fillet 2

— the cut above the bosses it cuts, the cut's Difference and "Body"
group as rows, shapes with no Sketch row, a chamfer called Fillet, no
part name and no rollback bar."""
import pytest
from PyQt5.QtWidgets import QApplication

from khervecad import tree_history
from khervecad.model import DocumentModel
from khervecad.treepanel import ObjectTree


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


def _rows(item, depth=0):
    out = []
    for i in range(item.childCount()):
        c = item.child(i)
        out.append("  " * depth + c.text(0))
        out += _rows(c, depth + 1)
    return out


def _flange(m):
    """The flange's tree as the Extrude window and Fillet window make
    it: boss, boss, a cut round them, a chamfer round everything."""
    cham = m.add_node("fillet", {"kind": "chamfer", "feature_order": 10})
    cut = m.add_node("difference", {"cut_operation": True,
                                    "feature_order": 9}, parent=cham)
    m.rename(cut, "Extruded Cut")
    body = m.add_node("union", {"feature_order": 8}, parent=cut)
    m.rename(body, "Body")
    b1 = m.add_node("linear_extrude", {"feature_order": 2}, parent=body)
    m.add_node("circle", {"radius": 25}, parent=b1)
    b2 = m.add_node("linear_extrude", {"feature_order": 4}, parent=body)
    m.add_node("circle", {"radius": 50}, parent=b2)
    c = m.add_node("linear_extrude", {"feature_order": 7}, parent=cut)
    m.add_node("circle", {"radius": 15}, parent=c)


def test_history_reads_like_the_feature_manager(app, monkeypatch):
    from khervecad import interface_names
    monkeypatch.setattr(interface_names, "CURRENT", "SolidWorks")
    m = DocumentModel()
    _flange(m)
    tree_history.set_enabled(True)
    try:
        tree = ObjectTree(m)
    finally:
        tree_history.set_enabled(False)
    rows = _rows(tree.invisibleRootItem())
    # part name, then SolidWorks' History / Sensors / Annotations
    assert rows[1:4] == ["History", "Sensors", "Annotations"]
    assert rows[4].startswith("Material")
    assert rows[5:9] == ["Front Plane", "Top Plane", "Right Plane",
                         "Origin"]
    features = rows[9:]
    assert features[:-1] == [
        "Boss-Extrude 1", "  Sketch 1",
        "Boss-Extrude 2", "  Sketch 2",
        "Cut-Extrude 1", "  Sketch 3",
        "Chamfer 1"]
    # the rollback bar at the end: a blue line, no words, like SolidWorks
    bar = tree.invisibleRootItem().child(
        tree.invisibleRootItem().childCount() - 1)
    assert bar.data(0, tree_history.ROLE_FIXED) == "rollback"
    assert features[-1] == ""
    assert not any("Body" in r or "Combine" in r for r in rows)
