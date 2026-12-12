# KherveCAD — GPL-3.0-or-later
"""The ribbon's search shows a command inside a flyout (2026-12-12, the
user: "I can't find the center line anymore in Sketch Create"): since
the flyouts, the Centerline lives under Line ▾, and the search listed it
but lit nothing — it looked for a button of its own."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("KHERVECAD_DISABLE_ENGINE", "1")

from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication


@pytest.fixture(scope="module")
def win():
    app = QApplication.instance() or QApplication([])
    from khervecad import toolbar_style
    from khervecad.mainwindow import MainWindow
    w = MainWindow()
    w.resize(1900, 900)
    toolbar_style.apply(w, "SolidWorks", remember=False)
    w.show()
    QTest.qWait(200)
    yield w
    w._dirty = False
    w.close()
    del app


@pytest.mark.parametrize("typed", ["centerline", "center line",
                                   "centre line"])
def test_the_centerline_is_found_and_shown(win, typed):
    from khervecad import ribbon_search
    box = win.ribbon.search
    found = ribbon_search.matches(box.items(), typed)
    assert found[0][0].startswith("Centerline")
    button = box.locate(found[0])
    assert button is not None and button.isVisible()
    assert button.defaultAction().data() == "construction_line"


def test_every_command_the_search_lists_lights_a_button(win):
    box = win.ribbon.search
    missing = [item[0] for item in box.items()
               if box.locate(item) is None]
    assert not missing
