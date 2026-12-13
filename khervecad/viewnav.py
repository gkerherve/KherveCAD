"""Floating navigation bars on the 2D sketch and the 3D preview.

Both views could only be steered with the mouse — wheel to zoom,
middle-drag to pan — and a part that did not sit near the origin was
easy to lose. Each view now carries a small bar in its top-right
corner (the 3D view's is viewbar3d.py, along its foot): pan arrows, zoom in / out (hold to repeat), **Focus** (frame
the selected part, or the whole model when nothing is selected) and
**Fit all**; the 3D bar also turns the camera left / right.

The bars are children of the views, placed by an event filter on
resize, so neither view needs to know about them: `attach_2d()` /
`attach_3d()` are called once by the main window.

Copyright (C) 2026 Gwilherm Kerherve

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.
"""

from PyQt5.QtCore import QEvent, QObject, QPointF, Qt
from PyQt5.QtGui import QColor, QPainter, QPen, QPolygonF
from PyQt5.QtWidgets import (QAbstractScrollArea, QFrame, QHBoxLayout,
                             QMenu, QToolButton, QWidget)

#: the same dark glass as the 3D view's lighting bar
_STYLE = (
    "#navBar { background: rgba(24, 27, 31, 175);"
    " border: 1px solid rgba(255, 255, 255, 40); border-radius: 6px; }"
    "#navBar QToolButton { color: #e6e9ec; background: transparent;"
    " border: none; border-radius: 4px; padding: 2px; font-size: 13px; }"
    "#navBar QToolButton:hover { background: rgba(255, 255, 255, 30); }"
    "#navBar QToolButton:pressed { background: rgba(255, 255, 255, 55); }"
    "#navBar QToolButton:checked { background: rgba(224, 123, 57, 170); }"
    "#navBar QFrame { color: rgba(255, 255, 255, 45); }"
    # a button with options (MenuButton): room for the painted chevron
    "#navBar QToolButton[popupMode=\"1\"] { padding-right: 12px; }"
    "#navBar QToolButton::menu-button { border: none;"
    " background: transparent; width: 10px; }"
    "#navBar QToolButton::menu-arrow { image: none; }")

#: SolidWorks' Heads-up View toolbar: light, almost no frame, dark icons
_LIGHT = (_STYLE.replace("rgba(24, 27, 31, 175)", "rgba(250, 251, 253, 215)")
          .replace("rgba(255, 255, 255, 40)", "rgba(0, 0, 0, 35)")
          .replace("color: #e6e9ec", "color: #2b3138")
          .replace("rgba(255, 255, 255, 30)", "rgba(0, 0, 0, 22)")
          .replace("rgba(255, 255, 255, 55)", "rgba(0, 0, 0, 40)")
          .replace("rgba(224, 123, 57, 170)", "rgba(80, 140, 220, 90)")
          .replace("rgba(255, 255, 255, 45)", "rgba(0, 0, 0, 40)"))


def _inked(icon, colour):
    """*icon* redrawn in *colour* (its alpha kept)."""
    from PyQt5.QtCore import QSize
    from PyQt5.QtGui import QIcon, QPainter, QPixmap
    out = QIcon()
    for size in (QSize(16, 16), QSize(24, 24), QSize(32, 32),
                 QSize(48, 48)):
        pm = icon.pixmap(size)
        if pm.isNull():
            continue
        ink = QPixmap(pm.size())
        ink.setDevicePixelRatio(pm.devicePixelRatio())
        ink.fill(Qt.transparent)
        p = QPainter(ink)
        p.drawPixmap(0, 0, pm)
        p.setCompositionMode(QPainter.CompositionMode_SourceIn)
        p.fillRect(ink.rect(), colour)
        p.end()
        out.addPixmap(ink)
    return out


def set_light(bar, light: bool):
    """The bar in SolidWorks' light look (dark icons on pale glass) or
    back to the dark glass; each button keeps its own icon to go back."""
    from PyQt5.QtGui import QColor
    bar.setStyleSheet(_LIGHT if light else _STYLE)
    for b in bar.findChildren(QToolButton):
        own = b.property("kc_own_icon")
        if own is None:
            own = b.icon()
            b.setProperty("kc_own_icon", own)
        if own.isNull():
            continue
        b.setIcon(_inked(own, QColor(43, 49, 56)) if light else own)
    bar._kc_light = light


#: pan step, as a fraction of the view
PAN_STEP = 0.12
#: zoom factor per click
ZOOM_STEP = 1.25
#: turn per click of the 3D orbit buttons (degrees)
ORBIT_STEP = 15.0


def set_tip(button, tip):
    """*tip* is a tooltips.TIPS key (rich help) or plain text."""
    from . import tooltips
    if tip in tooltips.TIPS:
        tooltips.apply(button, tip)
    else:
        button.setToolTip(tip)


class NavBar(QWidget):
    """A row of small buttons floating in a view's top-right corner.

    *buttons* is a list of (key, mdi glyph, fallback text, tooltip,
    slot, repeat) tuples, None for a separator; the buttons are kept in
    `self.buttons` by key."""

    def __init__(self, host, buttons):
        super().__init__(host)
        from . import icons
        self._host = host
        self.setObjectName("navBar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(_STYLE)
        row = QHBoxLayout(self)
        row.setContentsMargins(4, 3, 4, 3)
        row.setSpacing(1)
        self.buttons = {}
        for spec in buttons:
            if spec is None:
                line = QFrame(self)
                line.setFrameShape(QFrame.VLine)
                row.addWidget(line)
                continue
            key, glyph, fallback, tip, slot, repeat = spec
            button = QToolButton(self)
            art = icons.icon(glyph, "#e6e9ec")
            if art.isNull():                   # qtawesome missing
                button.setText(fallback)
            else:
                button.setIcon(art)
            set_tip(button, tip)
            if repeat:                         # hold to keep going
                button.setAutoRepeat(True)
                button.setAutoRepeatDelay(350)
                button.setAutoRepeatInterval(70)
            button.clicked.connect(slot)
            row.addWidget(button)
            self.buttons[key] = button
        host.installEventFilter(self)
        self.place()
        self.show()

    def eventFilter(self, obj, event):
        if obj is self._host and event.type() in (QEvent.Resize,
                                                  QEvent.Show):
            self.place()
            # ... and once the host has taken its new size in: this runs
            # BEFORE its own resize, when a scroll area's viewport still
            # has the old one (the bar stood in the middle of the sketch)
            from PyQt5.QtCore import QTimer
            QTimer.singleShot(0, self._place_later)
        return False

    def _place_later(self):
        try:
            self.place()
        except RuntimeError:               # went with its view
            pass

    def _area(self):
        """The part of the host that shows content — a scroll area's
        viewport, so the bar never sits on a scroll bar."""
        host = self._host
        if isinstance(host, QAbstractScrollArea):
            return host.viewport().geometry()
        return host.rect()

    def place(self):
        self.adjustSize()
        area = self._area()
        if area.height() < self.height() + 12 or area.width() < 40:
            # the host has no size yet (hidden, mid-layout): placed now
            # the bar would land off the view — wait for its next resize
            return
        if getattr(self, "anchor", "top-right") == "top-centre":
            # SolidWorks' Heads-up View toolbar: centred along the top
            self.move(area.left() + (area.width() - self.width()) // 2,
                      area.top() + 8)
        elif getattr(self, "anchor", "top-right") == "bottom-centre":
            # Fusion's navigation bar: centred along the canvas' foot
            # (above the Cut Through bar while that one shows)
            y = area.bottom() - self.height() - 10
            cut = getattr(self._host, "cut_bar", None)
            if cut is not None and not cut.isHidden():
                y = min(y, cut.y() - self.height() - 6)
            self.move(area.left() + (area.width() - self.width()) // 2, y)
        else:
            self.move(area.right() - self.width() - 8, area.top() + 8)
        self.raise_()


class MenuButton(QToolButton):
    """A bar button with options: a click on the icon switches the
    feature, the slim arrow beside it opens every option. The look of
    the main toolbar's GroupButton — the theme hides menu arrows, so
    the chevron is painted."""

    ARROW_W = 10

    def __init__(self, parent, menu):
        super().__init__(parent)
        self.setMenu(menu)
        self.setPopupMode(QToolButton.MenuButtonPopup)
        self.setCheckable(True)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor(230, 233, 236, 200), 1.3))
        cx = self.width() - self.ARROW_W / 2.0 - 1.0
        cy = self.height() / 2.0 + 1.0
        painter.drawPolyline(QPolygonF([QPointF(cx - 2.5, cy - 1.3),
                                        QPointF(cx, cy + 1.3),
                                        QPointF(cx + 2.5, cy - 1.3)]))
        painter.end()


def add_menu_button(bar, key, glyph, fallback, tip, actions, on_click):
    """Append a separator and a MenuButton to *bar*. Its menu holds
    *actions* — pass a View menu's own, so a tick in one is a tick in
    the other; *on_click(checked)* runs for a click on the icon."""
    from . import icons
    menu = QMenu(bar)
    menu.addActions(list(actions))
    line = QFrame(bar)
    line.setFrameShape(QFrame.VLine)
    bar.layout().addWidget(line)
    button = MenuButton(bar, menu)
    art = icons.icon(glyph, "#e6e9ec")
    if art.isNull():                           # qtawesome missing
        button.setText(fallback)
    else:
        button.setIcon(art)
    set_tip(button, tip)
    button.clicked.connect(on_click)
    bar.layout().addWidget(button)
    bar.buttons[key] = button
    bar.place()
    return button


def add_options_button(bar, key, glyph, fallback, tip, actions):
    """Append a separator and a plain dropdown button to *bar*: any
    click opens *actions* — a View menu's own checkable actions, so a
    tick in one is a tick in the other. Unlike `add_menu_button` there
    is no single feature to switch from the icon itself (the actions
    are independent looks, not variations of one thing), so the whole
    button is the menu launcher."""
    from . import icons
    menu = QMenu(bar)
    menu.addActions(list(actions))
    line = QFrame(bar)
    line.setFrameShape(QFrame.VLine)
    bar.layout().addWidget(line)
    button = QToolButton(bar)
    button.setMenu(menu)
    button.setPopupMode(QToolButton.InstantPopup)
    art = icons.icon(glyph, "#e6e9ec")
    if art.isNull():                           # qtawesome missing
        button.setText(fallback)
    else:
        button.setIcon(art)
    set_tip(button, tip)
    bar.layout().addWidget(button)
    bar.buttons[key] = button
    bar.place()
    return button


# ------------------------------------------------------------------ 2D
def pan_2d(view, dx, dy):
    """Scroll the sketch by a fraction of its size (dx > 0 shows more to
    the right, dy > 0 more below)."""
    port = view.viewport()
    h, v = view.horizontalScrollBar(), view.verticalScrollBar()
    h.setValue(h.value() + int(round(dx * port.width())))
    v.setValue(v.value() + int(round(dy * port.height())))


def focus_2d(view):
    """Frame the selected part; with nothing selected, everything."""
    if view.scene().selectedItems():
        view.zoom_selection()
    else:
        view.fit_content()


class HandPan(QObject):
    """The sketch bar's hand: while on, a left drag moves the VIEW, never
    the drawing (2026-10-19, the user: "a moving hand ... moving just the
    drawing view"). An event filter on the viewport, so no tool sees the
    press."""

    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.on = False
        self._last = None
        view.viewport().installEventFilter(self)

    def set_on(self, on):
        self.on = bool(on)
        self._last = None
        self.view.viewport().setCursor(Qt.OpenHandCursor if self.on
                                       else Qt.ArrowCursor)

    def eventFilter(self, obj, event):
        if not self.on:
            return False
        kind = event.type()
        if kind == QEvent.MouseButtonPress and \
                event.button() == Qt.LeftButton:
            self._last = event.pos()
            obj.setCursor(Qt.ClosedHandCursor)
            return True
        if kind == QEvent.MouseMove and self._last is not None:
            d = event.pos() - self._last
            self._last = event.pos()
            h = self.view.horizontalScrollBar()
            v = self.view.verticalScrollBar()
            h.setValue(h.value() - d.x())
            v.setValue(v.value() - d.y())
            return True
        if kind == QEvent.MouseButtonRelease and self._last is not None:
            self._last = None
            obj.setCursor(Qt.OpenHandCursor)
            return True
        if kind == QEvent.MouseButtonDblClick:
            return True
        return False


def attach_2d(view):
    view.hand_pan = HandPan(view)
    bar = NavBar(view, [
        ("hand", "mdi6.hand-back-right-outline", "✋", "nav2d_hand",
         lambda: view.hand_pan.set_on(bar.buttons["hand"].isChecked()),
         False),
        None,
        ("zoom_in", "mdi.magnify-plus-outline", "+",
         "nav2d_zoom_in",
         lambda: view.zoom(ZOOM_STEP), True),
        ("zoom_out", "mdi.magnify-minus-outline", "−",
         "nav2d_zoom_out",
         lambda: view.zoom(1 / ZOOM_STEP), True),
        None,
        ("focus", "mdi.image-filter-center-focus", "◎",
         "nav2d_focus",
         lambda: focus_2d(view), False),
        ("fit", "mdi.arrow-expand-all", "⤢",
         "nav2d_fit",
         view.fit_content, False),
    ])
    bar.buttons["hand"].setCheckable(True)
    # along the foot of the sketch, centred, as the 3D view's (the user,
    # 2026-11-10)
    bar.anchor = "bottom-centre"
    view.nav_bar = bar
    bar.place()
    return bar


#: grid spacings offered by the sketch bar's grid menu (document units)
GRID_STEPS = (0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100)


def cube_icon(face, size=20):
    """A little isometric cube with one face lit: "top", "front" (the
    left face) or "side" (the right face) — the plane the sketch shows."""
    from PyQt5.QtGui import QIcon, QPixmap
    ratio = 2
    pix = QPixmap(size * ratio, size * ratio)
    pix.setDevicePixelRatio(ratio)
    pix.fill(Qt.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.Antialiasing)
    c, r = size / 2.0, size * 0.46                 # centre, hex radius
    import math
    k = r * math.sin(math.radians(60))
    top = QPointF(c, c - r)
    ur, lr = QPointF(c + k, c - r / 2), QPointF(c + k, c + r / 2)
    bot, ll = QPointF(c, c + r), QPointF(c - k, c + r / 2)
    ul, mid = QPointF(c - k, c - r / 2), QPointF(c, c)
    faces = {"top": [top, ur, mid, ul], "front": [ul, mid, bot, ll],
             "side": [mid, ur, lr, bot]}
    painter.setPen(QPen(QColor(230, 233, 236, 210), 1.0))
    for name, pts in faces.items():
        lit = name == face
        if face == "iso":                     # the 3D view: three shades
            shade = {"top": 255, "front": 215, "side": 175}[name]
            painter.setBrush(QColor(shade, shade, shade, 255))
        else:
            painter.setBrush(QColor(255, 255, 255, 255) if lit
                             else QColor(150, 158, 168, 70))
        painter.drawPolygon(QPolygonF(pts))
    painter.end()
    return QIcon(pix)


def add_sketch_controls(win, bar):
    """Plane (Top / Front / Side), grid and snap on the 2D view's own
    bar (they used to sit on the main toolbar): the plane buttons are
    exclusive and follow the scene when it jumps plane by itself; the
    grid button switches the grid, its arrow picks the spacing."""
    from PyQt5.QtWidgets import QActionGroup, QInputDialog
    from . import icons
    from .view2d import PLANES
    # SolidWorks' names and order: Front, Top, Right Plane (the user)
    names = {"Top (XY)": ("Top", "Top Plane (XY)"),
             "Front (XZ)": ("Front", "Front Plane (XZ)"),
             "Side (YZ)": ("Right", "Right Plane (YZ)")}
    order = ["Front (XZ)", "Top (XY)", "Side (YZ)"]
    key_of = {"Top (XY)": "plane_top", "Front (XZ)": "plane_front",
              "Side (YZ)": "plane_side"}
    win._plane_buttons = {}
    line = QFrame(bar)
    line.setFrameShape(QFrame.VLine)
    bar.layout().insertWidget(0, line)
    win._plane_line = line
    # in the SolidWorks / Fusion layouts the sketch's plane is the one
    # the 3D view chose: Exit Sketch stands where the planes were
    # (2026-11-11, the user) — sketch_mode._show swaps them
    from . import sketch_mode
    exit_btn = QToolButton(bar)
    exit_btn.setDefaultAction(sketch_mode.create_action(win))
    exit_btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
    exit_btn.setVisible(False)
    bar.layout().insertWidget(0, exit_btn)
    win._exit_sketch_btn = exit_btn
    for plane in reversed([p for p in order if p in PLANES]):
        label, tip = names[plane]
        button = QToolButton(bar)
        button.setIcon(cube_icon({"Top": "top", "Front": "front",
                                  "Right": "side"}[label]))
        set_tip(button, key_of[plane])
        button.setText(label)                  # named, not icons alone
        button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        button.setCheckable(True)
        button.setAutoExclusive(True)
        button.setChecked(plane == win.scene.plane)
        # the switch cross-fades (view_anim) like the 3D views glide
        button.clicked.connect(lambda _=False, p=plane: _plane_click(win, p))
        bar.layout().insertWidget(0, button)
        win._plane_buttons[plane] = button
    menu = QMenu(bar)
    group = QActionGroup(menu)
    win._grid_step_acts = {}
    for step in GRID_STEPS:
        act = menu.addAction("%g mm" % step)
        act.setCheckable(True)
        group.addAction(act)
        act.triggered.connect(lambda _=False, v=step: win._set_grid_step(v))
        win._grid_step_acts[step] = act
    menu.addSeparator()

    def ask():
        v, ok = QInputDialog.getDouble(
            win, "Grid spacing", "Spacing (mm):", win.scene.grid_size,
            0.01, 1000.0, 2)
        if ok:
            win._set_grid_step(v)
    menu.addAction("Custom…").triggered.connect(ask)
    layout = bar.layout()
    layout.addWidget(_vline(bar))
    grid = MenuButton(bar, menu)
    art = icons.icon("mdi.grid", "#e6e9ec")
    if art.isNull():
        grid.setText("#")
    else:
        grid.setIcon(art)
    set_tip(grid, "grid_bar")
    grid.setChecked(win.scene.show_grid)
    grid.clicked.connect(win._grid_act.setChecked)
    win._grid_act.toggled.connect(grid.setChecked)
    layout.addWidget(grid)
    snap = QToolButton(bar)
    art = icons.icon("mdi.magnet", "#e6e9ec")
    if art.isNull():
        snap.setText("⌗")
    else:
        snap.setIcon(art)
    snap.setCheckable(True)
    snap.setChecked(win.scene.snap_enabled)
    set_tip(snap, "snap_bar")
    snap.clicked.connect(win._snap_act.setChecked)
    win._snap_act.toggled.connect(snap.setChecked)
    layout.addWidget(snap)
    bar.buttons["grid"], bar.buttons["snap"] = grid, snap
    # Show Dimensions (the user: "in the toolbar to hide or show
    # dimensions"): the View menu's own action, so both agree
    act = getattr(win, "_dims_act", None)
    if act is not None:
        dims = QToolButton(bar)
        # the 3D bar's ruler: the same switch looks the same in both
        # views (the user looked for it "just like it is for the 3D")
        art = icons.icon("mdi.ruler", "#e6e9ec")
        if art.isNull():
            dims.setText("↔")
        else:
            dims.setIcon(art)
        dims.setCheckable(True)
        set_tip(dims, "dims_bar")
        # the 2D bar's ruler is the SMART DIMENSIONS switch: the only
        # dimensions a sketch needs (2026-10-28, the user — the
        # automatic sizes crowded it; they stay in View as an opt-in)
        smart = getattr(win, "_smart_dims_act", None)
        acts = [smart] if smart is not None else [act]

        def sync(*_):
            dims.setChecked(any(a.isChecked() for a in acts))

        def clicked(_on):
            # any of them hidden: show them all; all shown: hide all
            on = not all(a.isChecked() for a in acts)
            for a in acts:
                a.setChecked(on)
            sync()
        dims.clicked.connect(clicked)
        for a in acts:
            a.toggled.connect(sync)
        sync()
        layout.addWidget(dims)
        bar.buttons["dims"] = dims
    # SolidWorks' Hide/Show Items (the glasses), as on the 3D bar
    from . import hide_show
    show = hide_show.button(win, bar)
    layout.addWidget(show)
    bar.buttons["show"] = show
    win._sync_grid_step()
    bar.place()


def _toggle(bar, glyph, fallback, tip, act):
    """A checkable bar button that is *act* (the View menu's action)."""
    from . import icons
    btn = QToolButton(bar)
    art = icons.icon(glyph, "#e6e9ec")
    if art.isNull():
        btn.setText(fallback)
    else:
        btn.setIcon(art)
    btn.setCheckable(True)
    btn.setChecked(act.isChecked())
    set_tip(btn, tip)
    btn.clicked.connect(act.setChecked)
    act.toggled.connect(btn.setChecked)
    return btn


def add_toggle_button(bar, key, glyph, fallback, tip, act):
    """The same switch on the 3D view's bar."""
    btn = _toggle(bar, glyph, fallback, tip, act)
    bar.layout().addWidget(btn)
    bar.buttons[key] = btn
    bar.place()
    return btn


def _vline(parent):
    line = QFrame(parent)
    line.setFrameShape(QFrame.VLine)
    return line


# ------------------------------------------------------------------ 3D
def pan_3d(view, dx, dy):
    """Slide the camera sideways / up by a fraction of the viewing
    distance (dx > 0 shows more to the right)."""
    _eye, right, up, _fwd = view._camera()
    step = view.distance * PAN_STEP
    for i in range(3):
        view.target[i] += (right[i] * dx + up[i] * dy) * step
    view.user_moved = True
    view.update()


def zoom_3d(view, factor):
    """factor > 1 moves in."""
    view.distance = max(view.MIN_DISTANCE,
                        min(view.MAX_DISTANCE, view.distance / factor))
    view.user_moved = True
    view.update()


def orbit_3d(view, degrees):
    view.yaw = (view.yaw + degrees) % 360.0
    view.user_moved = True
    view.update()


def focus_3d(view):
    """Frame the selected part (the tinted triangles), else the model."""
    verts = [v for tri in view.highlight_mesh for v in tri]
    view.fit(verts or None)
    view.user_moved = True
    view.update()


class HandPan3D(HandPan):
    """The 3D bar's hand: a left drag slides the camera (no orbit) — the
    model follows the cursor at the orbit centre."""

    def __init__(self, view):
        QObject.__init__(self, view)
        self.view = view
        self.on = False
        self._last = None
        view.installEventFilter(self)

    def set_on(self, on):
        self.on = bool(on)
        self._last = None
        self.view.setCursor(Qt.OpenHandCursor if self.on
                            else Qt.ArrowCursor)

    def eventFilter(self, obj, event):
        if not self.on:
            return False
        kind = event.type()
        if kind == QEvent.MouseButtonPress and \
                event.button() == Qt.LeftButton:
            self._last = event.pos()
            obj.setCursor(Qt.ClosedHandCursor)
            return True
        if kind == QEvent.MouseMove and self._last is not None:
            d = event.pos() - self._last
            self._last = event.pos()
            view = self.view
            per_px = view.distance / max(view._focal(), 1e-9)
            _eye, right, up, _fwd = view._camera()
            for i in range(3):
                view.target[i] -= (right[i] * d.x() - up[i] * d.y()) \
                    * per_px
            view.user_moved = True
            view.update()
            return True
        if kind == QEvent.MouseButtonRelease and self._last is not None:
            self._last = None
            obj.setCursor(Qt.OpenHandCursor)
            return True
        return False


def attach_3d(view):
    """The 3D view's bar (viewbar3d.py): a few buttons along the foot of
    the view, the rest under their arrows."""
    from . import view_cube, viewbar3d
    view_cube.attach(view)
    return viewbar3d.attach(view)


#: a repeated click turns the view this much (positive = clockwise as
#: the user sees it; -90 read anticlockwise — the user)
STEP_YAW = 90.0


def view_click(view, name):
    """A view cube (Isometric, Top, Front, Right): from any other view,
    that standard view; already on it (or one of its quarter turns), the
    next quarter turn clockwise (the user) — gliding there, framed."""
    yaw0, pitch0 = view.VIEWS[name]
    # Front, Back, Left and Right are each other's quarter turns: for
    # those only the view itself counts as "on it", or Front picked while
    # on Back turned a quarter instead (2026-12-11, the bird house)
    turn = 360.0 if abs(pitch0) < 10.0 else 90.0
    on_it = abs(view.pitch - pitch0) < 0.5 and \
        abs(((view.yaw - yaw0) % turn + turn / 2) % turn - turn / 2) < 0.5
    if not on_it:
        view.set_view(name)
        return
    start = dict(yaw=view.yaw, pitch=view.pitch, target=list(view.target),
                 distance=view.distance)
    view.yaw = round(view.yaw + STEP_YAW, 6)
    view.fit()
    goal = dict(yaw=view.yaw, pitch=view.pitch, target=list(view.target),
                distance=view.distance)
    view.yaw, view.pitch = start["yaw"], start["pitch"]
    view.target, view.distance = start["target"], start["distance"]
    from . import view_anim
    view_anim.glide_3d(view, goal)


def iso_click(view):
    view_click(view, "Isometric")


def _plane_click(win, plane):
    from . import view_anim
    if getattr(win.view2d.scene(), "plane", None) == plane:
        return
    view_anim.crossfade(win.view2d, lambda: win._set_plane(plane))
