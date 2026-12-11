# KherveCAD — an easy CAD GUI built on OpenSCAD
# Copyright (C) 2026 Gwilherm Kerherve
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version. See LICENSE for details.
"""Four views at once (2026-12-11, the user: "the 4 views ... top, front,
side and 3D at the same time. We can rotate the 3D view").

A button on the 3D view's bottom bar splits its area in four, the way a
drawing is laid out: Top over Front on the left, the live 3D view (it
still turns, pans and zooms, and every tool works in it) over Right on
the right. The three flat views are square-on, orthographic pictures the
3D view paints of the same model (`View3D.snapshot`), so colours, cuts
and render style agree; they are redrawn when the model, the style or
their size changes (a slow timer looks, one pane a tick, so a drag in
the 3D view stays smooth). A double-click on a flat view turns the 3D
view to it.

The 3D view is moved once into a host widget holding the 2 x 2 grid;
with the mode off the three panes are hidden and it fills the host as
before. The host follows the 3D view's own show / hide (Sketch Mode
hides it)."""
from PyQt5.QtCore import QEvent, QObject, QSettings, Qt, QTimer
from PyQt5.QtGui import QColor, QFont, QPainter, QPen
from PyQt5.QtWidgets import QAction, QGridLayout, QSplitter, QWidget

#: pane -> (yaw, pitch) of a square-on camera, and its place in the grid
PANES = (("Top", (-90.0, 89.99), (0, 0)),
         ("Front", (-90.0, 0.0), (1, 0)),
         ("Right", (0.0, 0.0), (1, 1)))
#: where the live 3D view sits
LIVE = (0, 1)
#: how often the panes look for something new (ms)
LOOK_MS = 350
_SETTINGS = ("KherveTools", "KherveCAD")
KEY = "render_quad"

TIP = ("Four views",
       "Top, Front, Right and the 3D view side by side.",
       ["Click to split the 3D area in four.",
        "Turn, pan and zoom the 3D view as usual; the flat views "
        "follow the model.",
        "Double-click a flat view to turn the 3D view to it.",
        "Click again for the 3D view alone."],
       "The flat views are orthographic and square-on, like a drawing.")


class Pane(QWidget):
    """One flat view: a picture of the model and its name."""

    def __init__(self, view3d, name, angles, parent=None):
        super().__init__(parent)
        self.view3d, self.name, self.angles = view3d, name, angles
        self.image = None
        self.stamp = None
        self.setMinimumSize(80, 60)
        self.setToolTip("%s view. Double-click to turn the 3D view to it."
                        % name)

    def wanted(self):
        v = self.view3d
        return (getattr(v, "_mesh_serial", 0), self.width(), self.height(),
                getattr(v, "style", None), repr(getattr(v, "cut", None)),
                getattr(v, "background", None),
                bool(getattr(v, "wire_mode", False)))

    def refresh(self):
        """Redraw when stale. True when a picture was made."""
        want = self.wanted()
        if want == self.stamp:
            return False
        self.stamp = want
        v = self.view3d
        if not getattr(v, "mesh", None) or self.width() < 20:
            self.image = None
            self.update()
            return False
        ratio = max(1.0, float(self.devicePixelRatioF()))
        try:
            image, _cam = v.snapshot(
                int(self.width() * ratio), int(self.height() * ratio),
                yaw=self.angles[0], pitch=self.angles[1],
                projection="Orthographic", frame=True, clean=True,
                pixel_ratio=ratio)
        except Exception:
            image = None
        self.image = image
        self.update()
        return True

    def paintEvent(self, _event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#eef0f3"))
        if self.image is not None:
            p.drawImage(self.rect(), self.image)
        p.setPen(QPen(QColor("#9aa3ad")))
        p.drawRect(self.rect().adjusted(0, 0, -1, -1))
        font = QFont(self.font())
        font.setBold(True)
        p.setFont(font)
        box = p.fontMetrics().boundingRect(self.name).adjusted(-6, -3, 6, 3)
        box.moveTo(6, 6)
        p.fillRect(box, QColor(60, 66, 74, 200))
        p.setPen(QColor("#ffffff"))
        p.drawText(box, Qt.AlignCenter, self.name)
        p.end()

    def mouseDoubleClickEvent(self, _event):
        try:
            self.view3d.set_view(self.name)
        except Exception:
            pass


class Host(QWidget):
    """The 2 x 2 grid holding the live 3D view and the three panes."""

    def __init__(self, view3d):
        super().__init__()
        self.view3d = view3d
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(2)
        self.panes = []
        for name, angles, (row, col) in PANES:
            pane = Pane(view3d, name, angles, self)
            pane.hide()
            grid.addWidget(pane, row, col)
            self.panes.append(pane)
        grid.addWidget(view3d, *LIVE)
        self.on = False
        self._stretch()
        self.timer = QTimer(self)
        self.timer.setInterval(LOOK_MS)
        self.timer.timeout.connect(self.look)

    def _stretch(self):
        """Equal quarters when on; off, the live view's cell takes all
        (an empty row or column with a stretch still took its half)."""
        grid = self.layout()
        for i in (0, 1):
            grid.setRowStretch(i, 1 if self.on or i == LIVE[0] else 0)
            grid.setColumnStretch(i, 1 if self.on or i == LIVE[1] else 0)

    def set_on(self, on):
        self.on = bool(on)
        self._stretch()
        for pane in self.panes:
            pane.setVisible(self.on)
            pane.stamp = None
        if self.on:
            self.timer.start()
            QTimer.singleShot(0, self.look_all)
        else:
            self.timer.stop()

    def look(self):
        """One stale pane a tick (never while the 3D view is dragged)."""
        if not self.on or not self.isVisible():
            return
        if getattr(self.view3d, "_drag", None) or \
                getattr(self.view3d, "_interacting", False):
            return
        for pane in self.panes:
            if pane.refresh():
                return

    def look_all(self):
        for pane in self.panes:
            pane.refresh()


class _Follow(QObject):
    """The host shows and hides with the 3D view (Sketch Mode hides it)."""

    def __init__(self, host):
        super().__init__(host)
        self.host = host

    def eventFilter(self, obj, event):
        if event.type() == QEvent.HideToParent:
            self.host.hide()
        elif event.type() == QEvent.ShowToParent:
            self.host.show()
        return False


def install(win):
    """Move the 3D view into its host and add the bar's button."""
    from . import tooltips, viewnav
    tooltips.TIPS.setdefault("quad_views", TIP)
    view = win.view3d
    parent = view.parentWidget()
    hidden = view.isHidden()
    index = parent.indexOf(view) if isinstance(parent, QSplitter) else -1
    sizes = parent.sizes() if index >= 0 else None
    host = Host(view)                 # (takes the view out of its parent)
    if index >= 0:
        parent.insertWidget(index, host)
        # (the grid took the view: the splitter now holds the host there)
        parent.setSizes(sizes)
    elif parent is not None and parent.layout() is not None:
        parent.layout().replaceWidget(view, host)
    view.setVisible(not hidden)
    host.setVisible(not hidden)
    view.installEventFilter(_Follow(host))
    win._quad_host = host

    act = QAction("Four Views (Top, Front, Right, 3D)", win)
    act.setCheckable(True)
    act.setData("quad_views")
    act.toggled.connect(lambda on: _toggled(win, on))
    win.addAction(act)
    win._quad_act = act
    bar = getattr(view, "nav_bar", None)
    if bar is not None and hasattr(bar, "buttons"):
        viewnav.add_toggle_button(bar, "quad", "mdi.view-grid", "⊞",
                                  "quad_views", act)
    if str(QSettings(*_SETTINGS).value(KEY, "false")).lower() == "true":
        act.setChecked(True)
    return host


def _toggled(win, on):
    QSettings(*_SETTINGS).setValue(KEY, "true" if on else "false")
    host = getattr(win, "_quad_host", None)
    if host is not None:
        host.set_on(on)
    try:
        win.view3d.nav_bar.place()
    except Exception:
        pass


def set_on(win, on):
    """Switch the mode (the button, MCP)."""
    act = getattr(win, "_quad_act", None)
    if act is not None:
        act.setChecked(bool(on))
        return True
    return False
