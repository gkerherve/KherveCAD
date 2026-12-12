"""Break Corner by mouse: after the corner click, the size typed into the
form is the RADIUS (2026-12-12, the EL bracket's R12 by mouse: the typed
12 went into the form's first box, the Panel number, and no corner was
broken).

Copyright (C) 2026 Gwilherm Kerherve

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.
"""

from PyQt5.QtCore import QTimer, Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QDialog, QLineEdit

from test_lever_by_mouse import win  # noqa: F401


def test_the_first_box_of_break_corner_is_the_radius(win):
    from khervecad import sheet_metal_ops as ops, sheet_metal_ui as ui
    body = ops.insert_base(win.model, outline=[[0, 0], [100, 0],
                                               [100, 60], [0, 60]])
    win.builder.active_tree().select_nodes([body])
    seen = {}

    def answer():
        w = QApplication.activeModalWidget()
        if not isinstance(w, QDialog):
            QTimer.singleShot(50, answer)
            return
        edit = w.findChild(QLineEdit)        # what mouse_script types into
        edit.selectAll()
        QTest.keyClicks(edit, "12")
        seen["ok"] = True
        QTest.keyClick(edit, Qt.Key_Return)

    ui.ANSWERS["sm_corner_spot"] = (0, 99.0, 59.0)
    try:
        QTimer.singleShot(50, answer)
        ui.run(win, "sm_corner")
    finally:
        ui.ANSWERS.pop("sm_corner_spot", None)
    assert seen.get("ok")
    rows = body.params["corners"]
    assert len(rows) == 1 and rows[0][0] == 0 and rows[0][3] == 12.0
