"""Send feedback and the coffee mug (as kSheet, kSlide, kTeX) sit on the
top bar before the Options gear and in Help; the mail carries the
version, the coffee box its QR code.

Copyright (C) 2026 Gwilherm Kerherve

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.
"""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture
def win():
    from PyQt5.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from khervecad.mainwindow import MainWindow
    w = MainWindow()
    yield w
    w._dirty = False
    w.close()
    app.processEvents()


def test_on_the_top_bar_and_in_help(win):
    from khervecad import feedback, options_dialog, toolbar_style
    fb, cup = feedback.actions(win)
    for style in ("KherveCAD", "SolidWorks", "Fusion"):
        toolbar_style.apply(win, style, remember=False)
        from PyQt5.QtWidgets import QToolBar
        bars = [b for b in win.findChildren(QToolBar) if b.isVisible()
                or b.objectName() == "options_bar"]
        acts = [a for b in bars for a in b.actions()]
        assert fb in acts and cup in acts, style
        gear = options_dialog.action(win)
        assert acts.index(cup) < acts.index(gear)
    toolbar_style.apply(win, "KherveCAD", remember=False)
    helps = [a for m in win.menuBar().actions() if m.menu()
             for a in m.menu().actions()]
    assert fb in helps and cup in helps


def test_feedback_mail_and_coffee_box(win, monkeypatch):
    from PyQt5.QtGui import QDesktopServices
    from PyQt5.QtWidgets import QLabel
    from khervecad import __version__, feedback
    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl",
                        lambda url: opened.append(url.toString()))
    feedback.actions(win)[0].trigger()
    assert opened and opened[0].startswith(
        f"mailto:{feedback.FEEDBACK_EMAIL}")
    from urllib.parse import unquote
    mail = unquote(opened[0])
    assert "kCAD feedback" in mail and __version__ in mail
    dlg = feedback.coffee_dialog(win)
    pix = [lab.pixmap() for lab in dlg.findChildren(QLabel)
           if lab.pixmap() is not None and not lab.pixmap().isNull()]
    assert pix and pix[0].width() == 200
    assert any(feedback.COFFEE_URL in lab.text()
               for lab in dlg.findChildren(QLabel))
