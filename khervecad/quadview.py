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
the right. A click on a flat view is the 3D view's click seen from that
camera (2026-12-11, the user: "select the face plane from any of the
views"): while a pick is armed (Sketch Mode's faces and planes, Extruded
Boss, Fillet, Mirror...) or a 3D tool runs, the pane lends its camera to
the 3D view for that one event (`_Borrow`), so the same tool, snap and
pick code serves all four views; the face under the cursor is outlined. The three flat views are square-on, orthographic pictures the
3D view paints of the same model (`View3D.snapshot`), so colours, cuts
and render style agree; they are redrawn when the model, the style or
their size changes (a slow timer looks, one pane a tick, so a drag in
the 3D view stays smooth). A double-click on a flat view turns the 3D
view to it.

The 3D view is moved once into a host widget holding the 2 x 2 grid;
with the mode off the three panes are hidden and it fills the host as
before. The host follows the 3D view's own show / hide (Sketch Mode
hides it)."""
from PyQt5.QtCore import QEvent, QObject, QPointF, QSettings, Qt, QTimer
from PyQt5.QtGui import QColor, QFont, QMouseEvent, QPainter, QPen, \
    QPolygonF
from PyQt5.QtWidgets import QAction, QGridLayout, QSplitter, QToolButton, \
    QWidget

#: pane -> (yaw, pitch) of a square-on camera, and its place in the grid
PANES = (("Top", (-90.0, 89.99), (0, 0)),
         ("Front", (-90.0, 0.0), (1, 0)),
         ("Right", (0.0, 0.0), (1, 1)))
#: where the live 3D view sits
LIVE = (0, 1)
#: how often the panes look for something new (ms)
LOOK_MS = 350
#: one wheel notch zooms a flat view by this much
ZOOM_STEP = 1.25
_SETTINGS = ("KherveTools", "KherveCAD")
KEY = "render_quad"

TIP = ("Four views",
       "Top, Front, Right and the 3D view side by side.",
       ["Click to split the 3D area in four.",
        "Turn, pan and zoom the 3D view as usual; the flat views "
        "follow the model.",
        "In a flat view the wheel zooms about the pointer and a drag "
        "pans it; its Fit button rescales it to the whole model.",
        "Double-click a flat view to turn the 3D view to it.",
        "While a tool asks for a face or a plane (Sketch Mode, Extruded "
        "Boss, Fillet...), click it in any of the four views.",
        "Click again for the 3D view alone."],
       "The flat views are orthographic and square-on, like a drawing.")


#: how long the pointer rests before the face under it is outlined (ms)
HOVER_MS = 60


def picking(view):
    """True while the 3D view waits for a click on a face / plane, or a
    3D tool (a sketch drawn in 3D, a drag tool) owns its mouse."""
    return getattr(view, "_pick_cb", None) is not None or \
        getattr(view, "edit_tool", None) is not None


class _Borrow:
    """The 3D view seen from a pane's camera for one event: the pane's
    angles, target and projection, the distance scaled by the two
    widgets' focal lengths so a pixel off the centre is the same world
    offset in both. Put back after, unless the event itself moved the
    camera on purpose (a sketch turning square on): then only the camera
    that turn goes back to is made the user's own."""

    def __init__(self, pane, quiet=False):
        self.pane, self.view, self.quiet = pane, pane.view3d, quiet

    def __enter__(self):
        v, cam = self.view, self.pane.camera
        self.saved = dict(yaw=v.yaw, pitch=v.pitch, distance=v.distance,
                          target=list(v.target), projection=v.projection)
        self.win = v.window()
        self.before = getattr(self.win, "_normal_to_saved", None)
        self.anim = getattr(v, "_kc_anim", None)
        from . import options_more
        fp = options_more.focal_factor() * max(
            1, min(self.pane.width(), self.pane.height()))
        v.yaw, v.pitch = float(cam["azimuth"]), float(cam["elevation"])
        v.target = [float(t) for t in cam["target"]]
        v.projection = cam.get("projection") or "Orthographic"
        v.distance = float(cam["distance"]) * v._focal() / fp
        # the planes a click may take are hit-tested against the polygons
        # the last paint left: make them this camera's
        self.planes = getattr(self.win, "_plane_pick", None)
        self.polys = self.planes.get("polys") if self.planes else None
        if self.planes and self.planes.get("half"):
            try:
                from . import plane_pick
                self.planes["polys"] = plane_pick._polygons(
                    self.win, self.project, self.planes["half"], None)
            except Exception:
                pass
        return self

    def project(self, q):
        v = self.view
        return v._project(*v._camera(), q)

    def map(self, pos):
        """A pane pixel -> the 3D view's pixel (same offset from the
        centre)."""
        return QPointF(self.view.width() / 2.0 + pos.x()
                       - self.pane.width() / 2.0,
                       self.view.height() / 2.0 + pos.y()
                       - self.pane.height() / 2.0)

    def back(self, pt):
        """A 3D-view pixel -> the pane's."""
        return QPointF(pt[0] - self.view.width() / 2.0
                       + self.pane.width() / 2.0,
                       pt[1] - self.view.height() / 2.0
                       + self.pane.height() / 2.0)

    def __exit__(self, *_exc):
        v, win = self.view, self.win
        turned = getattr(win, "_normal_to_saved", None) is not self.before
        if turned and getattr(win, "_normal_to_saved", None):
            # the sketch turns back to the USER's camera, not the pane's
            win._normal_to_saved = dict(self.saved)
        glides = getattr(v, "_kc_anim", None) not in (None, self.anim)
        if not (turned or glides):
            v.yaw, v.pitch = self.saved["yaw"], self.saved["pitch"]
            v.distance = self.saved["distance"]
            v.target = self.saved["target"]
            v.projection = self.saved["projection"]
        if self.planes is not None and \
                getattr(win, "_plane_pick", None) is self.planes:
            self.planes["polys"] = self.polys
        if not self.quiet:
            v.update()
        return False


class Pane(QWidget):
    """One flat view: a picture of the model and its name."""

    def __init__(self, view3d, name, angles, parent=None):
        super().__init__(parent)
        self.view3d, self.name, self.angles = view3d, name, angles
        self.image = None
        self.stamp = None
        self.camera = None
        self.hover = []            # polygons (pane pixels) under the pointer
        self._hover_pos = None
        self._down = None          # (pos, button) of a forwarded press
        self._hover_timer = QTimer(self)
        self._hover_timer.setSingleShot(True)
        self._hover_timer.setInterval(HOVER_MS)
        self._hover_timer.timeout.connect(self._update_hover)
        # the user's own zoom and pan of this pane (None = fitted to the
        # model): {"distance", "target"} in the snapshot's own terms
        # (2026-12-11, the user: zoom in / out and a rescale button)
        self.held = None
        self._pan = None           # (pos, target) of a pan drag
        self._soon = QTimer(self)
        self._soon.setSingleShot(True)
        self._soon.setInterval(30)
        self._soon.timeout.connect(self.refresh)
        self.fit_button = QToolButton(self)
        self.fit_button.setText("Fit")
        self.fit_button.setToolTip(
            "Rescale: fit the whole model in this view again")
        self.fit_button.setAutoRaise(True)
        self.fit_button.setCursor(Qt.ArrowCursor)
        self.fit_button.setStyleSheet(
            "QToolButton { background: rgba(60, 66, 74, 200); color: white;"
            " border-radius: 3px; padding: 1px 6px; font-weight: bold; }")
        self.fit_button.clicked.connect(self.fit)
        self.setMouseTracking(True)
        self.setMinimumSize(80, 60)
        self.setToolTip("%s view. Double-click to turn the 3D view to it."
                        % name)

    def wanted(self):
        v = self.view3d
        return (getattr(v, "_mesh_serial", 0), self.width(), self.height(),
                getattr(v, "style", None), repr(getattr(v, "cut", None)),
                getattr(v, "background", None),
                bool(getattr(v, "wire_mode", False)), repr(self.held))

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
        held = self.held or {}
        try:
            image, cam = v.snapshot(
                int(self.width() * ratio), int(self.height() * ratio),
                yaw=self.angles[0], pitch=self.angles[1],
                projection="Orthographic",
                frame=None if held else True,
                distance=held.get("distance"), target=held.get("target"),
                clean=True, pixel_ratio=ratio)
        except Exception:
            image, cam = None, None
        self.image = image
        self.camera = cam
        self.update()
        return True

    def resizeEvent(self, event):
        super().resizeEvent(event)
        hint = self.fit_button.sizeHint()
        self.fit_button.setGeometry(self.width() - hint.width() - 6, 6,
                                    hint.width(), hint.height())

    # ------------------------------------------------- zoom, pan, rescale
    def fit(self):
        """Rescale: the whole model in view again."""
        self.held = None
        self.refresh()

    def _start(self):
        """The camera the user moves: held, else the fitted one."""
        if self.held is None and self.camera is not None:
            self.held = dict(distance=float(self.camera["distance"]),
                             target=[float(t) for t in
                                     self.camera["target"]])
        return self.held

    def _axes(self):
        """Pane pixels per mm along the two world axes this view shows,
        and the pane pixel of the target: [(axis, dx, dy)], (x, y)."""
        out = []
        with _Borrow(self, quiet=True) as b:
            t = list(self.view3d.target)
            p0 = b.back(b.project(t))
            for i in range(3):
                q = list(t)
                q[i] += 1.0
                p = b.back(b.project(q))
                d = (p.x() - p0.x(), p.y() - p0.y())
                if abs(d[0]) + abs(d[1]) > 1e-9:
                    out.append((i, d[0], d[1]))
        out.sort(key=lambda a: -(abs(a[1]) + abs(a[2])))
        return out[:2], (p0.x(), p0.y())

    def _world_shift(self, dx, dy):
        """The world move that moves the picture by (dx, dy) pixels."""
        axes, _p0 = self._axes()
        if len(axes) < 2:
            return [0.0, 0.0, 0.0]
        (i, a, c), (j, b, d) = axes
        det = a * d - b * c
        if abs(det) < 1e-12:
            return [0.0, 0.0, 0.0]
        u = (dx * d - b * dy) / det
        w = (a * dy - c * dx) / det
        move = [0.0, 0.0, 0.0]
        move[i], move[j] = u, w
        return move

    def zoom(self, notches, pos=None):
        """In (notches > 0) or out, keeping the point under *pos* still."""
        held = self._start()
        if held is None:
            return
        f = ZOOM_STEP ** (-notches)
        if pos is not None:
            # the point under the cursor, from the centre, in pixels
            off = (pos.x() - self.width() / 2.0,
                   pos.y() - self.height() / 2.0)
            m = self._world_shift(*off)
            under = [t + d for t, d in zip(held["target"], m)]
            held["target"] = [u + (t - u) * f
                              for u, t in zip(under, held["target"])]
        held["distance"] = held["distance"] * f
        self._soon.start()

    def wheelEvent(self, event):
        steps = event.angleDelta().y() / 120.0
        if steps:
            self.zoom(steps, event.pos())
        event.accept()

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
        if picking(self.view3d):
            self._paint_overlays(p)
        if self.hover and picking(self.view3d):
            p.setRenderHint(QPainter.Antialiasing, True)
            p.setPen(QPen(QColor(255, 140, 0), 2))
            p.setBrush(QColor(255, 140, 0, 90))
            for poly in self.hover:
                p.drawPolygon(poly)
        p.end()

    def _paint_overlays(self, p):
        """What the 3D view draws over the model while a tool asks for a
        click — the planes, numbered faces and regions, a sketch being
        drawn — drawn here from this pane's camera."""
        v = self.view3d
        if self.camera is None:
            return
        try:
            with _Borrow(self, quiet=True) as b:
                p.save()
                p.translate(self.width() / 2.0 - v.width() / 2.0,
                            self.height() / 2.0 - v.height() / 2.0)
                for draw in getattr(v, "overlay_painters", ()):
                    try:
                        draw(p, b.project)
                    except Exception:
                        pass
                if getattr(v, "edit_tool", None) is not None:
                    try:
                        v.edit_tool.paint(p, b.project)
                    except Exception:
                        pass
                p.restore()
        except Exception:
            pass

    # ---------------------------------------------------- clicks to 3D
    def _send(self, kind, event):
        """Hand *event* to the 3D view as seen from this pane's camera."""
        v = self.view3d
        if self.camera is None:
            return False
        try:
            with _Borrow(self) as b:
                local = b.map(event.pos())
                ev = QMouseEvent(kind, local, local,
                                 QPointF(v.mapToGlobal(local.toPoint())),
                                 event.button(), event.buttons(),
                                 event.modifiers())
                if kind == QEvent.MouseButtonPress:
                    v.mousePressEvent(ev)
                elif kind == QEvent.MouseButtonRelease:
                    v.mouseReleaseEvent(ev)
                else:
                    v.mouseMoveEvent(ev)
        except Exception:
            import traceback
            traceback.print_exc()        # never out of a Qt callback
        self.hover = []
        self.update()
        return True

    def _tool_owns(self):
        v = self.view3d
        return getattr(v, "edit_tool", None) is not None and \
            getattr(v, "_pick_cb", None) is None

    def mousePressEvent(self, event):
        self._down = None
        if picking(self.view3d):
            self._down = (event.pos(), event.button())
            if self._tool_owns():
                self._send(QEvent.MouseButtonPress, event)
            event.accept()
            return
        if event.button() in (Qt.LeftButton, Qt.MiddleButton) and \
                self._start() is not None:
            self._pan = (event.pos(), list(self.held["target"]))
            self.setCursor(Qt.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        v = self.view3d
        if self._down is not None and event.buttons() and self._tool_owns():
            self._send(QEvent.MouseMove, event)       # a drawn drag
            return
        if self._pan is not None and event.buttons():
            start, target = self._pan
            # the picture follows the hand: the camera goes the other way
            self.held["target"] = target
            m = self._world_shift(event.pos().x() - start.x(),
                                  event.pos().y() - start.y())
            self.held["target"] = [t - d for t, d in zip(target, m)]
            self._soon.start()
            return
        if picking(v) and not event.buttons():
            self._hover_pos = event.pos()
            self._hover_timer.start()
        elif self.hover:
            self.hover = []
            self.update()

    def mouseReleaseEvent(self, event):
        if self._pan is not None:
            self._pan = None
            self.unsetCursor()
        down, self._down = self._down, None
        if down is None:
            return
        v = self.view3d
        if getattr(v, "_pick_cb", None) is not None:
            # a pick: a still click only, press and release together
            if (event.pos() - down[0]).manhattanLength() <= 4:
                self._send(QEvent.MouseButtonPress, event)
                self._send(QEvent.MouseButtonRelease, event)
        elif getattr(v, "edit_tool", None) is not None:
            self._send(QEvent.MouseButtonRelease, event)

    def leaveEvent(self, _event):
        self._hover_timer.stop()
        if self.hover:
            self.hover = []
            self.update()

    def _update_hover(self):
        """Outline the face / edge a click here would take."""
        v = self.view3d
        pos, self.hover = self._hover_pos, []
        if pos is None or self.camera is None or not picking(v):
            self.update()
            return
        try:
            with _Borrow(self) as b:
                at = b.map(pos)
                desc, _key = v._pick_at(at.x(), at.y(), quick=True)
                tris = (desc or {}).get("tris") or []
                cam = v._camera()
                for tri in tris[:4000]:
                    pts = [v._project(*cam, q) for q in tri]
                    if all(q is not None for q in pts):
                        self.hover.append(QPolygonF(
                            [b.back(q) for q in pts]))
        except Exception:
            self.hover = []
        self.update()

    def mouseDoubleClickEvent(self, _event):
        if picking(self.view3d):
            return                 # a double click is two picks there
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
        if picking(self.view3d):
            for pane in self.panes:        # planes, numbers, a drawn sketch
                pane.update()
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
