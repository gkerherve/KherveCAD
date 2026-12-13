# KherveCAD - easy CAD GUI on the OpenSCAD engine.
# Copyright (C) 2026 Gwilherm Kerherve. GPL-3.0-or-later; see LICENSE.
"""SolidWorks' confirmation corner on a sketch (2026-12-13, the user:
"make it exactly like SolidWorks"): a green ✓ (Exit Sketch, keep it) and
a red ✗ (Exit Sketch, throw this sketch's changes away) in the top-right
corner of the sketch, in place of the Exit Sketch button on the bar.

`corner(window)` makes it once; sketch_mode shows it while a sketch is
open and records the undo step the sketch started at (`begin`)."""

from PyQt5.QtCore import QEvent, QObject, QPointF, QRectF, QSize, Qt
from PyQt5.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PyQt5.QtWidgets import QHBoxLayout, QToolButton, QWidget

from . import language

SIZE = 34


def _icon(kind):
    pm = QPixmap(64, 64)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    if kind == "ok":
        p.setPen(QPen(QColor(30, 150, 60), 9, Qt.SolidLine, Qt.RoundCap,
                      Qt.RoundJoin))
        p.drawPolyline(QPointF(12, 34), QPointF(27, 49), QPointF(53, 16))
    else:
        p.setPen(QPen(QColor(215, 40, 40), 9, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(16, 16), QPointF(48, 48))
        p.drawLine(QPointF(48, 16), QPointF(16, 48))
    p.end()
    return QIcon(pm)


class Corner(QWidget):
    def __init__(self, window):
        super().__init__(window.view2d)
        self.setObjectName("sketchConfirm")
        self.window_ = window
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        self.ok = QToolButton(self)
        self.ok.setIcon(_icon("ok"))
        self.ok.setToolTip(language.tr("Exit Sketch"))
        self.cancel = QToolButton(self)
        self.cancel.setIcon(_icon("cancel"))
        self.cancel.setToolTip(language.tr(
            "Exit Sketch without saving its changes"))
        for b in (self.ok, self.cancel):
            b.setIconSize(QSize(SIZE - 8, SIZE - 8))
            b.setFixedSize(SIZE, SIZE)
            b.setAutoRaise(True)
            b.setCursor(Qt.PointingHandCursor)
            lay.addWidget(b)
        self.ok.clicked.connect(self.keep)
        self.cancel.clicked.connect(self.discard)
        window.view2d.installEventFilter(self)
        self.hide()

    def place(self):
        self.adjustSize()
        view = self.window_.view2d
        area = view.viewport().geometry()
        self.move(area.right() - self.width() - 12, area.top() + 10)
        self.raise_()

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Resize, QEvent.Show):
            self.place()
        return False

    def keep(self):
        from . import sketch_mode
        sketch_mode.finish(self.window_)

    def discard(self):
        """Leave the sketch and undo everything done since it opened."""
        from . import sketch_mode
        win = self.window_
        start = getattr(win, "_sketch_undo_index", None)
        sketch_mode.finish(win)
        stack = win.model.undo_stack
        try:                       # the last edit's snapshot, now
            win.model._capture_timer.stop()
            win.model._capture()
        except Exception:
            pass
        if start is not None and stack.index() > start:
            stack.setIndex(start)


def corner(window):
    c = getattr(window, "_sketch_confirm", None)
    if c is None:
        c = window._sketch_confirm = Corner(window)
    return c


def begin(window):
    """A sketch opens: remember where undo stands, show the corner."""
    try:
        m = window.model
        m._capture_timer.stop()
        m._capture()
        window._sketch_undo_index = m.undo_stack.index()
    except Exception:
        window._sketch_undo_index = None
    c = corner(window)
    c.place()
    c.show()


def end(window):
    c = getattr(window, "_sketch_confirm", None)
    if c is not None:
        c.hide()
