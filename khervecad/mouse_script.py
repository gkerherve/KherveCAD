# KherveCAD — a parametric CAD GUI on OpenSCAD.
# Copyright (C) 2026 the KherveCAD authors. GPL-3.0-or-later; see LICENSE.
"""Mouse scripts: a list of clicks played in the live window.

An assistant building a part "like a person" used to drive the screen
from outside: a screenshot, a decision, one click, another screenshot —
half a minute a click, and a Rotate that took four tries. A mouse script
is the same clicks sent from INSIDE the app, a whole feature in one
call: the pointer glides to the Sketch tab, presses Sketch, clicks the
Top plane, draws the circle, types the dimension, opens Extruded Boss,
types the depth and presses OK — while the user watches.

They are REAL Qt mouse and key events on the real buttons, views and
tool windows (the tutorial films are made the same way), so what works
here works by hand and a click that does nothing is an app bug, named
in the answer. Nothing is done behind the interface: no model call, no
MCP edit.

A step is ``{"do": ..., ...}``:

- tab      {name}                      a ribbon (or browser) tab
- press    {button}                    a tool button, by key or by name
- click    {in: "3d", world: [x,y,z]}  a point of the model
           {in: "3d", plane: "Top"}    a main plane while they are shown
           {in: "3d", px: [x, y]}      a pixel of the 3D view
           {in: "sketch", at: [x, y]}  a point of the 2D sketch (mm)
           + double / right / shift / ctrl
- drag     {in, from, to}              the same points, button held
- values   {list: ["88", "50"]}        typed into the next value boxes
- type     {field, text}               a number of the open tool window
- choose   {field, text}               a drop-down of the tool window
- check    {field, on}                 a tick box of the tool window
- box      {name}                      a selection box of the tool window
- ok / cancel                          the open tool window's button
- prop     {field, text}               a Properties field of the selection
           {field, row, col, text}     a cell of its table
           {field, add: true}          the table's + (a fillet: pick more)
           {field, remove: true, row}  the table's − on that row
- tree     {node_id | name}            a row of the tree
- key      {key}                       Escape, Enter, Delete, a letter…
- answer   {button}                    how to answer the next question
- frame    {rect: [x, y, w, h]}        show that part of the 2D sketch
           {box: [x0, y0, x1, y1]}     the same by two corners
- fit                                  Zoom to fit the view on screen
                                       (the sketch while it is shown)
           {in: "top"}                 a flat view's Fit (rescale) button
- views    {four: true}                the four views on (false: off)
- wheel    {in, world | px, notches}   zoom there (+ in, − out)
click / drag / wheel also take in: "top", "front" or "right" (the four
views' flat panes) with world points seen from that pane's camera.
- wait     {seconds}

``describe`` says what is on screen now — tabs, buttons, tool windows,
their fields — which is what a script is written from.
"""

import math
import zlib

from PyQt5 import sip
from PyQt5.QtCore import (QEvent, QObject, QPoint, QPointF, QRectF, Qt,
                          QTimer)
from PyQt5.QtGui import QColor, QKeySequence, QMouseEvent, QPainter, QPen
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import (QAbstractButton, QAction, QApplication,
                             QCheckBox, QComboBox, QDialog, QDoubleSpinBox,
                             QLineEdit, QMenu, QMessageBox, QPushButton,
                             QSpinBox,
                             QTabBar, QToolButton, QWidget)

#: the pace a script plays at unless told otherwise: 3 = quick but
#: still followable (2026-12-11, the user chose it over 1)
DEFAULT_SPEED = 1.0          # the user, 2026-12-11: a speed you can follow
#: seconds, at speed 1
GLIDE = 0.45
PAUSE = 0.30
MAX_STEPS = 200
PLANES = {"top": "Top (XY)", "front": "Front (XZ)", "right": "Side (YZ)",
          "side": "Side (YZ)"}
_KEYS = {"escape": Qt.Key_Escape, "esc": Qt.Key_Escape,
         "enter": Qt.Key_Return, "return": Qt.Key_Return,
         "delete": Qt.Key_Delete, "backspace": Qt.Key_Backspace,
         "tab": Qt.Key_Tab, "space": Qt.Key_Space, "up": Qt.Key_Up,
         "down": Qt.Key_Down, "left": Qt.Key_Left, "right": Qt.Key_Right,
         "pageup": Qt.Key_PageUp, "pagedown": Qt.Key_PageDown,
         "home": Qt.Key_Home, "end": Qt.Key_End, "f5": Qt.Key_F5}


def _arc_middle(node, ent):
    """The middle of an arc (a line with a bulge) for entity '', 'o' or
    'l', else None. Bulge is DXF's tan(sweep / 4): the arc bows to the
    LEFT of p1 -> p2 when negative, by a sagitta of bulge x half chord."""
    if node.type != "line" or ent not in ("", "o", "l"):
        return None
    p = node.params
    try:
        bulge = float(p.get("bulge") or 0)
        x1, y1, x2, y2 = (float(p[k]) for k in ("x1", "y1", "x2", "y2"))
    except (TypeError, ValueError, KeyError):
        return None
    if not bulge:
        return None
    dx, dy = x2 - x1, y2 - y1
    c = (dx * dx + dy * dy) ** 0.5
    if c == 0:
        return None
    s = -bulge * c / 2
    return ((x1 + x2) / 2 - dy / c * s, (y1 + y2) / 2 + dx / c * s)


class ScriptError(Exception):
    pass


def _near_triangle(p, a, b, c, tol):
    """*p* lies within *tol* of triangle abc (its plane, inside it)."""
    u = [b[i] - a[i] for i in range(3)]
    v = [c[i] - a[i] for i in range(3)]
    n = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2],
         u[0] * v[1] - u[1] * v[0]]
    nn = math.sqrt(sum(k * k for k in n))
    if nn < 1e-12:
        return False
    w = [p[i] - a[i] for i in range(3)]
    if abs(sum(w[i] * n[i] for i in range(3))) / nn > tol:
        return False
    uu = sum(k * k for k in u)
    vv = sum(k * k for k in v)
    uv = sum(u[i] * v[i] for i in range(3))
    wu = sum(w[i] * u[i] for i in range(3))
    wv = sum(w[i] * v[i] for i in range(3))
    den = uv * uv - uu * vv
    if abs(den) < 1e-18:
        return False
    s = (uv * wv - vv * wu) / den
    t = (uv * wu - uu * wv) / den
    e = tol / math.sqrt(max(uu, vv))
    return s >= -e and t >= -e and s + t <= 1 + e


def _plain(text):
    return str(text or "").replace("&", "").replace("…", "") \
        .replace("...", "").strip().lower()


class _Pointer(QWidget):
    """The drawn pointer, so the clicks can be watched.

    A small window of its own floating over the main one, not a child
    covering it: a transparent child made every glide step repaint
    whatever lay beneath — the whole 3D view, ~0.5 s a frame on a real
    part — so the pointer jerked across the screen. Moving a window
    repaints nothing under it."""

    SIZE = 64          # px square; the tip sits at its centre
    TIP = SIZE // 2

    def __init__(self, win):
        super().__init__(None, Qt.ToolTip | Qt.FramelessWindowHint
                         | Qt.WindowStaysOnTopHint
                         | Qt.WindowDoesNotAcceptFocus)
        self.win = win
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.pos_ = QPoint(win.width() // 2, win.height() // 2)
        self.ring = 0.0
        self.resize(self.SIZE, self.SIZE)
        self.place()
        self.show()

    def place(self):
        """Put the tip over pos_ (window coordinates of the main one)."""
        self.move(self.win.mapToGlobal(self.pos_)
                  - QPoint(self.TIP, self.TIP))
        key = self._cursor_key()
        if key != getattr(self, "_shown", None):
            self._shown = key
            self.update()

    def _cursor(self):
        """The bitmap cursor of the widget under the tip (a sketch tool's
        pencil, Smart Dimension's or a relation's pointer), else None
        (2026-12-11, the user: the same pen in mouse mode as in the
        app)."""
        try:
            w = self.win.childAt(self.pos_)
            cur = w.cursor() if w is not None else None
        except RuntimeError:
            return None
        if cur is None or cur.shape() != Qt.BitmapCursor or \
                cur.pixmap().isNull():
            return None
        return cur

    def _cursor_key(self):
        cur = self._cursor()
        return None if cur is None else cur.pixmap().cacheKey()

    def paintEvent(self, _event):
        from .tutorial_video import pointer_path
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        tip = QPointF(self.TIP, self.TIP)
        if self.ring > 0.0:
            r = 6 + 22 * (1.0 - self.ring)
            p.setPen(QPen(QColor(255, 140, 0, int(230 * self.ring)), 3))
            p.drawEllipse(tip, r, r)
        cur = self._cursor()
        if cur is not None:              # the app's own pen / dimension
            pm = cur.pixmap()
            hot = cur.hotSpot()
            ratio = pm.devicePixelRatio() or 1.0
            p.drawPixmap(QPointF(tip.x() - hot.x() / ratio,
                                 tip.y() - hot.y() / ratio), pm)
            return
        p.translate(tip)
        p.setPen(QPen(QColor(255, 255, 255), 1.6))
        p.setBrush(QColor(20, 20, 20))
        p.drawPath(pointer_path())


class _NoActivate(QObject):
    """While a script plays, a window it opens (a value box, a question,
    a tool window, a builder) shows WITHOUT activating kCAD: the user
    may be typing in another app, and a click that brought kCAD to the
    front took their keyboard away (typing in Outlook stopped)."""

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Polish and isinstance(obj, QWidget) \
                and obj.isWindow():
            obj.setAttribute(Qt.WA_ShowWithoutActivating, True)
        return False


#: a point this close (mm) to a sketch click is the one clicked
NEAR_SAME_MM = 0.05

class Player:
    def __init__(self, win, speed=1.0, show_pointer=True):
        self.win = win
        self.speed = max(0.0, float(speed))
        self.values, self.answers = [], []
        self.menus = []                 # right-click menu items to pick
        self._context = False           # the tree's own menu is opening
        self.problems = []
        self.notes, self.errors = [], []
        self._handled = None
        self.pointer = _Pointer(win) if show_pointer else None
        self.pos = QPoint(win.width() // 2, win.height() // 2)
        self.timer = QTimer(win)
        self.timer.setInterval(60)
        self.timer.timeout.connect(self._watch)
        self._quiet = _NoActivate()
        QApplication.instance().installEventFilter(self._quiet)
        #: kCAD was not in front when the script started: keep it so.
        self.background = QApplication.instance().applicationState() \
            != Qt.ApplicationActive

    # ------------------------------------------------------------ timing
    def wait(self, seconds):
        ms = int(1000 * seconds / self.speed) if self.speed else 0
        if ms > 0:
            QTest.qWait(ms)
        else:
            QApplication.processEvents()

    def _show(self):
        if self.pointer is not None:
            ring = self.pointer.ring
            self.pointer.pos_ = QPoint(self.pos)
            self.pointer.place()
            self.pointer.raise_()
            if ring != getattr(self.pointer, "_painted_ring", None):
                self.pointer._painted_ring = ring
                self.pointer.update()

    def close(self):
        self.timer.stop()
        QApplication.instance().removeEventFilter(self._quiet)
        if self.pointer is not None:
            self.pointer.hide()
            self.pointer.close()
            self.pointer.deleteLater()
            self.pointer = None

    # ----------------------------------------------- questions that block
    def _watch(self):
        """A value box or a question opened by a click runs its own event
        loop: the click would never return. Answer it from here."""
        try:
            w = QApplication.activePopupWidget() \
                or QApplication.activeModalWidget()
            if isinstance(w, QMenu) and w is not self._handled and \
                    (self.menus or self._context):
                self._handled = w
                self._pick_menu(w)
                return
            if not isinstance(w, QDialog) or w is self._handled:
                return
            self._handled = w
            edit = w.findChild(QLineEdit)
            if isinstance(w, QMessageBox) or edit is None:
                self._answer(w)
                return
            if self.values:
                value = str(self.values.pop(0))
                edit.selectAll()
                QTest.keyClicks(edit, value)
                self.notes.append(f"typed {value}")
            else:
                # a size typed by nobody is a wrong size: stop the script
                # here (the tire's R30 went in as the 32.5 shown)
                self.problems.append(
                    f"a value box opened with no value queued, so the "
                    f"value shown ({edit.text()}) was kept — add a "
                    "`values` step before this click")
            QTest.qWait(int(250 / self.speed) if self.speed else 0)
            QTest.keyClick(edit, Qt.Key_Return)
        except Exception as exc:                 # never out of a Qt slot
            self.errors.append(f"while answering a box: {exc}")

    def _pick_menu(self, menu):
        """A right-click menu runs its own loop too: trigger the queued
        item (searched in its submenus, the start of its text is enough),
        or close it and say what it offered. Only with a `menu` step
        queued: a ribbon flyout is a menu the script opens itself."""
        def items(m):
            for a in m.actions():
                if a.menu() is not None:
                    yield from items(a.menu())
                elif a.isEnabled() and _plain(a.text()):
                    yield a
        found = list(items(menu))
        if not self.menus:
            self.notes.append("a menu opened and was closed — queue a "
                              "`menu` step before the right-click")
        else:
            want = _plain(self.menus.pop(0))
            hit = next((a for a in found if _plain(a.text()) == want),
                       None) or next((a for a in found if
                                      _plain(a.text()).startswith(want)),
                                     None)
            if hit is not None:
                self.notes.append("chose " + hit.text().replace("&", ""))
                menu.close()
                QTimer.singleShot(0, hit.trigger)
                return
            self.problems.append(f"the menu has no item {want!r}")
        self.notes.append("menu items: " + ", ".join(
            a.text().replace("&", "") for a in found[:40]))
        menu.close()

    def _answer(self, dialog):
        title = dialog.windowTitle() or type(dialog).__name__
        text = dialog.text() if isinstance(dialog, QMessageBox) else ""
        buttons = [b for b in dialog.findChildren(QAbstractButton)
                   if b.isVisible() and _plain(b.text())]
        if self.answers:
            want = _plain(self.answers.pop(0))
            for b in buttons:
                if _plain(b.text()) == want:
                    self.notes.append(f"answered '{title}' with "
                                      f"{b.text().replace('&', '')}")
                    b.click()
                    return
        self.notes.append(
            f"a question opened and was cancelled: '{title}' {text!r} "
            f"(buttons: {[b.text().replace('&', '') for b in buttons]}) — "
            "queue an `answer` step before the click that opens it")
        dialog.reject()

    # ------------------------------------------------------------- mouse
    def _to_win(self, widget, point):
        return widget.mapTo(self.win, QPoint(point)) \
            if widget is not self.win and widget.window() is self.win \
            else self.win.mapFromGlobal(widget.mapToGlobal(QPoint(point)))

    def _send_move(self, widget, local, buttons=Qt.NoButton,
                   mods=Qt.NoModifier):
        QApplication.sendEvent(widget, QMouseEvent(
            QEvent.MouseMove, QPointF(local), Qt.NoButton, buttons, mods))

    def glide(self, widget, point, buttons=Qt.NoButton, mods=Qt.NoModifier):
        target = self._to_win(widget, point)
        a = QPointF(self.pos)
        d = math.hypot(target.x() - a.x(), target.y() - a.y())
        seconds = min(GLIDE, 0.12 + d / 2500.0)
        n = max(1, int(seconds * 50 / self.speed)) if self.speed else 1
        for i in range(1, n + 1):
            s = i / float(n)
            e = s * s * (3 - 2 * s)
            self.pos = QPoint(int(round(a.x() + (target.x() - a.x()) * e)),
                              int(round(a.y() + (target.y() - a.y()) * e)))
            self._show()
            local = QPointF(point) if i == n else QPointF(
                widget.mapFromGlobal(self.win.mapToGlobal(self.pos)))
            # the app hears the mouse ALL the way once it is over the
            # widget, as a hand moves it: a line being drawn stretches
            # under the pen on its way to the second click (2026-12-12,
            # the user), the hover highlights follow; only the end used
            # to be sent, and the line jumped out at once
            if buttons != Qt.NoButton or i == n or (
                    self.speed and widget.rect().contains(local.toPoint())):
                self._send_move(widget, local, buttons, mods)
            if self.speed:
                QTest.qWait(20)
        self.pos = target
        self._show()

    def click(self, widget, point=None, button=Qt.LeftButton,
              mods=Qt.NoModifier, double=False):
        if not widget.isVisible():
            raise ScriptError("that is not on screen now")
        if point is None:
            point = widget.rect().center()
        point = QPoint(point)
        self.glide(widget, point, mods=mods)
        if self.pointer is not None:
            self.pointer.ring = 1.0
            self._show()
        self._handled = None
        if double:
            QTest.mouseDClick(widget, button, mods, point)
        else:
            QTest.mouseClick(widget, button, mods, point)
        if self.pointer is not None:
            self.pointer.ring = 0.0
        self.wait(PAUSE)
        self._show()

    def drag(self, widget, a, b, mods=Qt.NoModifier):
        if not widget.isVisible():
            raise ScriptError("that is not on screen now")
        a, b = QPoint(a), QPoint(b)
        self.glide(widget, a, mods=mods)
        self._handled = None
        QTest.mousePress(widget, Qt.LeftButton, mods, a)
        self.glide(widget, b, buttons=Qt.LeftButton, mods=mods)
        QTest.mouseRelease(widget, Qt.LeftButton, mods, b)
        self.wait(PAUSE)

    # ----------------------------------------------------------- targets
    def _action(self, name):
        want = _plain(name)
        acts = self.win.findChildren(QAction)
        for a in acts:
            if isinstance(a.data(), str) and a.data() == name:
                return a
        for a in acts:
            if _plain(a.text()) == want and (a.isVisible()):
                return a
        return None

    def _button_for(self, action):
        for b in self.win.findChildren(QToolButton):
            if b.isVisible() and b.defaultAction() is action:
                return b
        return None

    def press(self, name):
        """A button, by its action key or by the words on it."""
        want = _plain(name)
        action = self._action(name)
        if action is not None:
            button = self._button_for(action)
            if button is not None:
                if not button.isEnabled():
                    raise ScriptError(f"'{name}' is greyed out now")
                self.click(button)
                return "clicked"
            # a variant in a ribbon flyout (Rectangle ▾ holds the centre
            # rectangle): the arrow, then the menu item
            from . import ribbon_flyout
            flyout = ribbon_flyout.flyout_holding(self.win, action)
            if flyout is not None:
                if not flyout.isEnabled() or not action.isEnabled():
                    raise ScriptError(f"'{name}' is greyed out now")
                try:
                    return ribbon_flyout.pick(self, flyout, action)
                except RuntimeError as exc:
                    raise ScriptError(str(exc))
        for b in self._buttons():
            if _plain(b.text()) == want or _plain(b.toolTip()) == want \
                    or _plain(b.objectName()) == want:
                if not b.isEnabled():
                    raise ScriptError(f"'{name}' is greyed out now")
                self.click(b)
                return "clicked"
        # the views' own bars (zoom_in, zoom_out, focus, fit, hand on the
        # 2D sketch; the 3D view's): their tooltips are rich text, so by
        # key. "zoom_in" alone is the bar on show, the sketch's first.
        from .viewnav import NavBar
        bars = sorted((b for b in self.win.findChildren(NavBar)
                       if b.isVisible()),
                      key=lambda b: b.parent() is not self.win.view2d)
        for bar in bars:
            b = getattr(bar, "buttons", {}).get(want.replace(" ", "_"))
            if b is not None and b.isVisible():
                self.click(b)
                return "clicked"
        if action is not None:
            raise ScriptError(
                f"'{name}' has no button on screen now: open the ribbon "
                "tab that holds it first (a `tab` step) — describe lists "
                "the tabs and the buttons in view")
        raise ScriptError(f"no button called '{name}' — describe lists "
                          "the buttons in view")

    def _buttons(self):
        out = []
        for top in QApplication.topLevelWidgets():
            if not top.isVisible():
                continue
            for b in top.findChildren(QAbstractButton):
                if b.isVisible() and b.window().isVisible():
                    out.append(b)
        return out

    def tab(self, name):
        want = _plain(name)
        for bar in self.win.findChildren(QTabBar):
            if not bar.isVisible():
                continue
            names = _tab_names(self.win, bar)
            for i in range(bar.count()):
                if _plain(names[i]) == want \
                        or _plain(bar.tabToolTip(i)) == want:
                    self.click(bar, bar.tabRect(i).center())
                    return
        raise ScriptError(f"no tab called '{name}'")

    def _why_greyed(self):
        """The tool window's choices as they stand: a depth is greyed
        because an end condition (Through All...) needs none."""
        try:
            panel = self.panel()
        except ScriptError:
            return ""
        now = [f"{k} = '{w.currentText()}'"
               for k, w in getattr(panel, "fields", {}).items()
               if isinstance(w, QComboBox)]
        return (" (the window has " + ", ".join(now) +
                " — choose another first, e.g. extent Blind)") if now else ""

    def panel(self):
        from .tool_panel import ToolPanel
        found = [p for p in self.win.findChildren(ToolPanel)
                 if p.isVisible()]
        if not found:
            raise ScriptError("no tool window is open")
        return found[-1]

    def _object_combo(self):
        """The Part tab's Object drop-down (a reopened document opens on
        "(no object)", and nothing else picks the part to edit)."""
        from .objecttab import ObjectTab
        for tab in self.win.findChildren(ObjectTab):
            if tab.combo.isVisible():
                return tab.combo
        raise ScriptError("the Part tab is not on show: open it first "
                          "(a `tab` step, name Part)")

    def _field(self, key):
        panel = self.panel()
        if key in panel.fields:
            return panel.fields[key]
        want = _plain(key)
        for k, (label, widget) in panel._rows.items():
            if _plain(k) == want or _plain(label.text()) == want:
                return widget
        raise ScriptError(f"the tool window has no field '{key}' "
                          f"(it has {sorted(panel.fields)})")

    def pane(self, where):
        """The four views' Top / Front / Right pane named *where*, else
        None (2026-12-11: the flat views had no way in)."""
        where = str(where or "").lower()
        host = getattr(self.win, "_quad_host", None)
        for pane in getattr(host, "panes", []) if host else []:
            if pane.name.lower() == where:
                if not pane.isVisible():
                    raise ScriptError(
                        f"the {pane.name} view is not on screen: turn the "
                        "four views on first (step views, four: true)")
                return pane
        return None

    def view(self, where):
        where = str(where or "3d").lower()
        pane = self.pane(where)
        if pane is not None:
            return pane
        if where in ("3d", "model"):
            return self.win.view3d
        if where in ("sketch", "2d"):
            view = self.win.view2d
            if not view.isVisible():
                raise ScriptError(
                    "the 2D sketch is not on screen: the sketch is open "
                    "in the 3D view — click with in: '3d' and world "
                    "points")
            return view.viewport()
        raise ScriptError("in must be '3d', 'sketch', 'top', 'front' "
                          "or 'right'")

    def _clear_snap(self, x, y):
        """Zoom the sketch in about (x, y) when another shape's point
        lies inside the snap circle there, as a person would: zoomed
        out, a click 3 mm from a line end snapped onto it and drew a
        line of no length."""
        from .view2d import FEATURE_SNAP_PX
        view = self.win.view2d
        scene = view.scene()
        try:
            pts = list(scene.feature_points()) + [QPointF(0, 0)]
        except Exception:
            return
        near = min((((p.x() - x) ** 2 + (p.y() - y) ** 2) ** 0.5
                    for p in pts), default=None)
        if near is None or near < NEAR_SAME_MM:
            # the point itself (typed to a few decimals): snap is wanted.
            # 1e-3 zoomed x1438 onto a slot end typed 0.005 mm off
            return
        ppm = view.px_per_mm()
        need = 2.5 * FEATURE_SNAP_PX / near      # px a mm to clear it
        if ppm >= need:
            spot = view.mapFromScene(QPointF(x, y))
            if not view.viewport().rect().adjusted(8, 8, -8, -8).contains(
                    spot):
                view.centerOn(QPointF(x, y))     # zoomed in earlier
                self.wait(PAUSE)
            return
        f = need / max(ppm, 1e-9)
        view.scale(f, f)
        view.centerOn(QPointF(x, y))
        self.notes.append(f"zoomed the sketch in x{f:.1f}: a point "
                          f"{near:.2f} mm away would have snapped")
        self.wait(PAUSE)

    def point(self, step, key=None):
        """(widget, QPoint) of a click / drag end."""
        where = str(step.get("in") or "3d").lower()
        widget = self.view(where)
        spot = step.get(key) if key else None
        if where in ("sketch", "2d"):
            on = step.get("on") if spot is None else None
            if on:
                return widget, self._entity_point(on)
            xy = spot if spot is not None else step.get("at")
            if xy is None or len(xy) != 2:
                raise ScriptError("a sketch click needs at: [x, y]")
            if key is None:              # a click, never mid-drag
                self._clear_snap(float(xy[0]), float(xy[1]))
            return widget, self.win.view2d.mapFromScene(
                QPointF(float(xy[0]), float(xy[1])))
        pane = self.pane(where)
        if pane is not None:
            return widget, self._pane_point(pane, spot, step)
        v3 = self.win.view3d
        if not v3.isVisible():
            raise ScriptError("the 3D view is not on screen (a 2D sketch "
                              "is open: click with in: 'sketch')")
        if spot is None:
            if step.get("plane"):
                return widget, self._plane_point(step["plane"])
            spot = step.get("world") or step.get("px")
            if step.get("px") is not None and step.get("world") is None:
                return widget, QPoint(int(spot[0]), int(spot[1]))
        if spot is None or len(spot) not in (2, 3):
            raise ScriptError("a 3D click needs world: [x, y, z], "
                              "plane: 'Top' or px: [x, y]")
        if len(spot) == 2:
            return widget, QPoint(int(spot[0]), int(spot[1]))
        q = v3._project(*v3._camera(), tuple(float(c) for c in spot))
        p = QPoint(int(round(q[0])), int(round(q[1])))
        if not v3.rect().contains(p):
            raise ScriptError(f"{list(spot)} is outside the 3D view: "
                              "a `fit` step first")
        if step.get("world") is not None and \
                self._hidden(v3, [float(c) for c in spot]):
            raise ScriptError(
                f"{list(spot)} is hidden behind the part from this side: "
                "turn the view first ({do: 'view', name: 'Front'})")
        if step.get("world") is not None:
            off = self._off_model(v3, [float(c) for c in spot])
            if off:
                self.notes.append(off)
        return widget, p

    def _off_model(self, v3, spot):
        """A sentence when *spot* lies on no surface of the part: the
        click lands on empty space or something behind (2026-12-13: a
        Front-plane extrude goes to -y, and clicks at +y on the bracket
        silently did nothing)."""
        tris = list(getattr(v3, "model_mesh", None) or
                    getattr(v3, "mesh", None) or [])
        if not tris or len(tris) > 60000:
            return ""
        tol = 0.05
        for a, b, c in tris:
            if _near_triangle(spot, a, b, c, tol):
                return ""
        lo = [min(p[i] for t in tris for p in t) for i in range(3)]
        hi = [max(p[i] for t in tris for p in t) for i in range(3)]
        span = ", ".join("%s %g to %g" % (n, round(lo[i], 2),
                                          round(hi[i], 2))
                         for i, n in enumerate("xyz"))
        return (f"{list(spot)} is on no surface of the part (it spans "
                f"{span}): the click may land on empty space")

    def _entity_point(self, on):
        """The view pixel of a sketch shape's entity AS IT IS NOW:
        {shape: name, entity: 'e2' | 'v0' | 'c' | 'o' | 'p1' | 'l'}. A
        line or side is clicked a third of the way along (its middle is
        its midpoint), a circle on its rim at
        45 degrees. Coordinates typed beforehand go stale as each
        dimension moves the shape (the cavity's 16.5 missed its edge)."""
        from . import sketch_constraints as sc
        if not isinstance(on, dict) or not on.get("shape"):
            raise ScriptError("on: {shape: 'Rectangle 1', entity: 'e0'}")
        name = str(on["shape"])
        from .model import SHAPE_2D
        # a 2D shape first: the Object holding a sketch is often named
        # after its first shape ("Rectangle 1" twice)
        named = [n for n in self.win.model.root.walk() if n.name == name]
        node = next((n for n in named if n.category == SHAPE_2D),
                    named[0] if named else None)
        if node is None:
            raise ScriptError(f"no shape named {name!r}")
        ent = str(on.get("entity") or "")
        arc = _arc_middle(node, ent)
        try:
            kind = "arc" if arc is not None else sc.kind_of(node, ent)
            if kind == "arc":
                x, y = arc
            elif kind == "point":
                x, y = sc._point(node, ent, {})
            elif kind == "line":
                # a third of the way along, never the middle: the middle
                # fifth of a line is its MIDPOINT for Smart Dimension, so
                # "the line" clicked there gave a point (2026-12-12: two
                # lines meant for an angle became a midpoint distance)
                a, b = sc._line(node, ent, {})
                x, y = a[0] + (b[0] - a[0]) / 3, a[1] + (b[1] - a[1]) / 3
            else:
                (cx, cy), r = sc._circle(node, ent, {})
                x, y = cx + r * 0.7071, cy + r * 0.7071
        except (KeyError, ValueError, IndexError, TypeError):
            raise ScriptError(
                f"{name} has no entity {ent!r} (rect: v0-v3 corners, "
                "e0-e3 sides; polygon: v<i>, e<i>; line: p1, p2, l; "
                "circle: c centre, o rim; arc: o or nothing = its middle)")
        scene = self.win.view2d.scene()
        item = getattr(scene, "_items", {}).get(node.id)
        if item is None:
            raise ScriptError(f"{name} is not drawn in the sketch view")
        frame = item.parentItem()
        q = QPointF(x, y)
        if frame is not None:
            q = frame.mapToScene(q)
        return self.win.view2d.mapFromScene(q)

    def _pane_point(self, pane, spot, step):
        """A pane pixel from px: [x, y] or world: [x, y, z] seen from
        that pane's own camera (its zoom and pan too)."""
        from . import quadview
        if spot is None:
            spot = step.get("world") or step.get("px")
            if step.get("px") is not None and step.get("world") is None:
                return QPoint(int(spot[0]), int(spot[1]))
        if spot is None:
            return QPoint(pane.width() // 2, pane.height() // 2)
        if len(spot) == 2:
            return QPoint(int(spot[0]), int(spot[1]))
        if pane.camera is None:
            pane.refresh()
        if pane.camera is None:
            raise ScriptError(f"the {pane.name} view shows nothing yet")
        with quadview._Borrow(pane, quiet=True) as b:
            q = b.project(tuple(float(c) for c in spot))
            p = b.back(q)
        p = QPoint(int(round(p.x())), int(round(p.y())))
        if not pane.rect().contains(p):
            raise ScriptError(f"{list(spot)} is outside the {pane.name} "
                              "view: a `fit` step with in first")
        return p

    def settle(self, limit=3.0):
        """Wait while the view still turns: a click on a plane turns the
        3D view square on and only THEN opens the 2D sketch, and the
        next clicks used to land in the turning view (a second's wait
        had to be scripted by hand)."""
        from PyQt5.QtCore import QElapsedTimer
        clock = QElapsedTimer()
        clock.start()
        while clock.elapsed() < limit * 1000:
            busy = False
            for w in (self.win.view3d, getattr(self.win, "view2d", None)):
                anim = getattr(w, "_kc_anim", None) if w is not None \
                    else None
                try:
                    busy = busy or bool(anim is not None and anim.isActive())
                except RuntimeError:       # finished and deleted
                    pass
            if not busy:
                break
            QTest.qWait(20)
        for _ in range(3):                  # the 0 ms hand-overs after it
            QApplication.processEvents()

    def turn_view(self, name):
        """The 3D view's orientation button (the cube on its bar), then
        Front / Top / Right / Isometric... from its menu."""
        from .viewbar3d import ORIENTATIONS
        bar = getattr(self.win.view3d, "nav_bar", None)
        key = next((k for k, n, _l in ORIENTATIONS
                    if _plain(n) == _plain(name)), None)
        if bar is None or key is None or key not in bar.actions:
            raise ScriptError(f"no view called '{name}' (Isometric, "
                              "Front, Back, Left, Right, Top, Bottom)")
        button = bar.buttons.get("orientation")
        if button is not None and button.isVisible():
            self.glide(button, button.rect().center())
        bar.actions[key].trigger()
        self.settle()
        self.wait(PAUSE)

    def _zoom(self, step, mods):
        """Zoom the 3D view like a hand on the wheel: one notch at a time
        on a world point (or the view's centre), the pointer kept on that
        point, `times` notches (negative = out). A narrow face seen at an
        angle (a tooth's side) is a few pixels wide until zoomed, and a
        click there lands on its edge (the Round Spacer, 2026-12-12)."""
        from PyQt5.QtGui import QWheelEvent
        v3 = self.win.view3d
        if not v3.isVisible():
            raise ScriptError("the 3D view is not on screen")
        times = int(step.get("times", 4))
        spot = step.get("world")
        for _ in range(abs(times)):
            if spot is not None:
                q = v3._project(*v3._camera(),
                                tuple(float(c) for c in spot))
                p = QPoint(int(round(q[0])), int(round(q[1])))
                if not v3.rect().contains(p):
                    raise ScriptError(f"{list(spot)} left the 3D view "
                                      "while zooming")
            else:
                p = QPoint(v3.width() // 2, v3.height() // 2)
            self.glide(v3, p)
            QApplication.sendEvent(v3, QWheelEvent(
                QPointF(p), QPointF(v3.mapToGlobal(p)), QPoint(0, 0),
                QPoint(0, 120 if times > 0 else -120), Qt.NoButton, mods,
                Qt.NoScrollPhase, False))
            self.wait(PAUSE / 3)
        self.wait(PAUSE)

    def _hidden(self, v3, spot):
        """Something of the part lies between the eye and *spot*: a
        click there would land on that, not on the point (a click on the
        front face from behind picked the right wall)."""
        from . import analysis
        tris = list(getattr(v3, "mesh", None) or [])
        if not tris or len(tris) > 60000:
            return False
        eye, _r, _u, forward = v3._camera()
        if v3.projection == "Orthographic":
            far = 4.0 * max(v3.distance, 1.0)
            origin = tuple(spot[i] - forward[i] * far for i in range(3))
        else:
            origin = eye
        d = [spot[i] - origin[i] for i in range(3)]
        dist = sum(c * c for c in d) ** 0.5
        if dist < 1e-9:
            return False
        hits = analysis.surface_hits(origin, d, [("part", tris)], limit=1)
        tol = max(1e-3, 1e-4 * dist)
        return bool(hits) and hits[0]["distance"] < dist - tol

    def _plane_point(self, name):
        from . import plane_pick
        want = PLANES.get(_plain(name).split()[0], name)
        state = getattr(self.win, "_plane_pick", None) or {}
        if not state.get("polys") and \
                getattr(self.win, "_feature_pick", None):
            # the planes start hidden once a part stands (2026-12-13):
            # switch them on with the bar's Planes button, as a person
            from . import feature_pick
            bar = feature_pick.bars(self.win).get("view3d")
            btn = bar.buttons.get("planes") if bar is not None else None
            if btn is not None and not btn.isChecked():
                self._real_click(btn) if hasattr(self, "_real_click") \
                    else btn.click()
                QTest.qWait(200)
            state = getattr(self.win, "_plane_pick", None) or {}
        if not state.get("polys"):
            raise ScriptError("the main planes are not offered now: "
                              "press Sketch (or the tool that asks for a "
                              "plane) first")
        v3 = self.win.view3d
        behind = None
        for gy in range(12, v3.height() - 12, 14):
            for gx in range(12, v3.width() - 12, 14):
                p = QPoint(gx, gy)
                if plane_pick.hit(self.win, p) != want:
                    continue
                # where the part is under the pointer a click picks ITS
                # face (a face in front beats the plane — the bird
                # house's Top plane click sketched on the right wall):
                # take a spot with nothing of the part under it, else one
                # where the part lies behind the plane
                cover = self._part_under(p, want)
                if cover == "none":
                    return p
                if cover == "behind" and behind is None:
                    behind = p
        if behind is not None:
            return behind
        raise ScriptError(f"the {name} plane is not clickable in this "
                          "view (seen edge-on, or hidden by the part or "
                          "another plane): turn the view (a 'view' step) "
                          "or click its row in the tree")

    def _part_under(self, p, plane):
        """'none' when the part is not under pixel *p*, 'behind' when it
        lies beyond *plane* there, 'front' when a face of it is nearer
        the eye than the plane (a click would take that face)."""
        from . import analysis, plane_pick
        tris = list(getattr(self.win.view3d, "mesh", None) or [])
        if not tris or len(tris) > 60000:      # too slow to test: as before
            return "none"
        got = plane_pick.ray(self.win, p)
        if got is None:
            return "front"
        origin, d = got
        hits = analysis.surface_hits(origin, d, [("part", tris)], limit=1)
        if not hits:
            return "none"
        t = plane_pick._depths(self.win, p).get(plane)
        if t is None:
            return "front"
        length = sum(c * c for c in d) ** 0.5
        return ("behind" if hits[0]["distance"] > t * length + 1e-6
                else "front")

    # -------------------------------------------------------------- steps
    def run_step(self, step):
        do = str(step.get("do") or "").lower()
        mods = Qt.NoModifier
        if step.get("shift"):
            mods |= Qt.ShiftModifier
        if step.get("ctrl"):
            mods |= Qt.ControlModifier
        if step.get("alt"):
            mods |= Qt.AltModifier
        if do == "tab":
            self.tab(step["name"])
        elif do == "press":
            return self.press(step.get("button") or step.get("name"))
        elif do == "click":
            widget, p = self.point(step)
            self.click(widget, p, mods=mods,
                       button=Qt.RightButton if step.get("right")
                       else Qt.LeftButton, double=bool(step.get("double")))
            self.settle()
        elif do == "view":
            self.turn_view(str(step.get("name") or "Isometric"))
        elif do == "drag":
            widget, a = self.point(step, "from")
            _w, b = self.point(step, "to")
            self.drag(widget, a, b, mods)
        elif do == "values":
            self.values.extend(str(v) for v in step.get("list") or [])
        elif do == "answer":
            self.answers.append(str(step.get("button") or ""))
        elif do == "menu":
            self.menus.append(str(step.get("item") or ""))
        elif do == "type":
            self._type(step)
        elif do == "prop":
            self._prop(step)
        elif do == "choose":
            combo = (self._object_combo()
                     if _plain(step["field"]) in ("object", "part")
                     else self._field(step["field"]))
            if not isinstance(combo, QComboBox):
                raise ScriptError(f"'{step['field']}' is not a drop-down")
            text = step.get("text", step.get("value", step.get("option")))
            if text is None:
                raise ScriptError("choose needs the item: {text: ...}")
            want = _plain(text)
            i = next((i for i in range(combo.count())
                      if _plain(combo.itemText(i)) == want
                      or _plain(combo.itemData(i)) == want), -1)
            if i < 0:
                raise ScriptError(
                    f"'{step['field']}' has no '{text}' "
                    f"(it has {[combo.itemText(i) for i in range(combo.count())]})")
            self.click(combo)
            combo.hidePopup()
            combo.setCurrentIndex(i)
            self.wait(PAUSE)
        elif do == "check":
            box = self._field(step["field"])
            if not isinstance(box, QCheckBox):
                raise ScriptError(f"'{step['field']}' is not a tick box")
            on = step.get("on", step.get("value", True))
            if box.isChecked() != bool(on):
                self.click(box, QPoint(9, box.height() // 2))
        elif do == "box":
            panel = self.panel()
            name = step.get("name")
            if name not in panel.boxes:
                raise ScriptError(f"the tool window has no box '{name}' "
                                  f"(it has {sorted(panel.boxes)})")
            self.click(panel.boxes[name])
        elif do in ("ok", "cancel"):
            panel = self.panel()
            button = panel.ok if do == "ok" else panel.cancel
            if not button.isEnabled():
                raise ScriptError("the tool window's OK is greyed out: it "
                                  "is still missing something")
            self.click(button)
        elif do == "tree":
            self._tree(step)
        elif do == "key":
            self._key(step, mods)
        elif do == "frame":
            # rect = [x, y, width, height]; box = two corners. Corners given
            # as a rect framed another area without a word (2026-12-12)
            if step.get("box") is not None:
                x0, y0, x1, y1 = (float(c) for c in step["box"])
                x, y = min(x0, x1), min(y0, y1)
                w, h = abs(x1 - x0), abs(y1 - y0)
            else:
                x, y, w, h = (float(c) for c in step["rect"])
            if w <= 0 or h <= 0:
                raise ScriptError("frame needs a width and height above 0: "
                                  "rect is [x, y, width, height] — for two "
                                  "corners use box [x0, y0, x1, y1]")
            self.win.view2d.frame_rect(QRectF(x, y, w, h))
            self.notes.append("framed x %g to %g, y %g to %g"
                              % (x, x + w, y, y + h))
            self.wait(PAUSE)
        elif do == "views":
            from . import quadview
            quadview.set_on(self.win, bool(step.get("four", True)))
            self.wait(0.6)
        elif do == "wheel":
            widget, p = self.point(step)
            self.glide(widget, p)
            from PyQt5.QtGui import QWheelEvent
            notches = float(step.get("notches", 1))
            QApplication.sendEvent(widget, QWheelEvent(
                QPointF(p), QPointF(widget.mapToGlobal(p)), QPoint(0, 0),
                QPoint(0, int(120 * notches)), Qt.NoButton, mods,
                Qt.NoScrollPhase, False))
            self.wait(PAUSE)
        elif do == "zoom":
            self._zoom(step, mods)
        elif do == "fit" and self.pane(step.get("in")) is not None:
            self.click(self.pane(step.get("in")).fit_button)
            self.wait(PAUSE)
        elif do == "fit" and self.win.view2d.isVisible() and \
                not self.win.view3d.isVisible():
            # the 2D sketch is what is on screen: fit THAT (it fitted the
            # hidden 3D view, 2026-12-12)
            self.win.view2d.fit_content()
            self.notes.append("fitted the sketch")
            self.wait(PAUSE)
        elif do == "fit":
            bar = getattr(self.win.view3d, "nav_bar", None)
            button = getattr(bar, "buttons", {}).get("fit") if bar else None
            if button is not None and button.isVisible():
                self.click(button)
            else:
                self.win.view3d.fit()
            self.wait(PAUSE)
        elif do == "wait":
            self.wait(float(step.get("seconds", 0.5)))
        else:
            raise ScriptError(f"unknown step '{do}'")
        return None

    def _type(self, step):
        text = step.get("text", step.get("value"))
        if text is None:
            raise ScriptError("type needs `text` (what to type)")
        text = str(text)
        if step.get("field") is None:
            widget = QApplication.focusWidget()
            if widget is None:
                raise ScriptError("nothing has the keyboard: give `field`")
            QTest.keyClicks(widget, text)
            if step.get("enter", True):
                QTest.keyClick(widget, Qt.Key_Return)
            self.wait(PAUSE)
            return
        field = self._field(step["field"])
        if not isinstance(field, (QDoubleSpinBox, QSpinBox, QLineEdit)):
            raise ScriptError(f"'{step['field']}' is not typed into: use "
                              "choose or check")
        edit = field.lineEdit() if hasattr(field, "lineEdit") else field
        if not field.isEnabled():
            raise ScriptError(f"'{step['field']}' is greyed out now"
                              + self._why_greyed())
        self.click(edit)
        edit.selectAll()
        for ch in text:
            QTest.keyClicks(edit, ch)
            if self.speed:
                QTest.qWait(int(40 / self.speed))
        QTest.keyClick(edit, Qt.Key_Return)
        self.wait(PAUSE)

    def _prop(self, step):
        """Type a value into the Properties panel of the selected node:
        {field, text}, or a polygon's point {field: 'points', row, col}."""
        panel = self.win.properties
        b = self.win.builder
        i = b.indexOf(panel)
        if i >= 0 and b.currentIndex() != i:
            # Properties is a tab of the left panel (SolidWorks' order):
            # click its tab first, as a person would
            bar = b.tabBar()
            self.click(bar, bar.tabRect(i).center())
            QTest.qWait(150)
        key = str(step.get("field") or "")
        editors = getattr(panel, "_editors", {})
        editor = editors.get(key)
        if editor is None:
            want = _plain(key)
            editor = next((e for k, e in editors.items()
                           if _plain(k) == want), None)
        if editor is None:
            raise ScriptError(
                f"Properties has no field '{key}' for the selected node; "
                f"it has: {', '.join(sorted(editors)) or 'nothing'}")
        table = getattr(editor, "table", None)
        if "text" not in step and "value" in step:
            step = dict(step, text=step["value"])
        if "text" not in step and not any(step.get(v) for v in (
                "add", "remove")):
            # it typed nothing and said ok: a radius 'set' to 4 stayed 2
            raise ScriptError(f"'{key}': give the value as text")
        text = str(step.get("text", ""))
        for verb in ("add", "remove"):
            if table is not None and step.get(verb):
                # the table's + / − (a fillet's + picks more edges on the
                # model), clicked like any button; a row to remove is
                # selected first
                button = getattr(editor, verb + "_button", None)
                if button is None:
                    raise ScriptError(f"'{key}' has no {verb} button")
                if verb == "remove":
                    item = table.item(int(step.get("row", 0)), 0)
                    if item is None:
                        raise ScriptError(f"'{key}' has no row "
                                          f"{step.get('row', 0)}")
                    table.setCurrentItem(item)
                panel.ensureWidgetVisible(button)
                self.click(button, button.rect().center())
                self.wait(PAUSE)
                return
        if table is not None:
            row, col = int(step.get("row", 0)), int(step.get("col", 0))
            item = table.item(row, col)
            if item is None:
                raise ScriptError(f"'{key}' has no cell {row}, {col}")
            panel.ensureWidgetVisible(editor)
            table.scrollToItem(item)
            spot = table.visualItemRect(item).center()
            self.click(table.viewport(), spot)
            self.click(table.viewport(), spot, double=True)
            edit = QApplication.focusWidget()
            if not isinstance(edit, QLineEdit):
                # (the window is not the active one, or the double-click
                # only selected the row: open the cell as F2 would)
                table.setCurrentItem(item)
                table.editItem(item)
                QApplication.processEvents()
                edit = next((e for e in table.viewport().findChildren(
                    QLineEdit) if e.isVisible()), None)
            if edit is None:
                raise ScriptError(f"the cell {row}, {col} did not open")
            edit.selectAll()
            QTest.keyClicks(edit, text)
            QTest.keyClick(edit, Qt.Key_Return)
            self.wait(PAUSE)
            return
        panel.ensureWidgetVisible(editor)
        if isinstance(editor, QCheckBox):
            if editor.isChecked() != bool(step.get("on", True)):
                self.click(editor)
            return
        # The glide lets the event loop run, and an earlier commit may
        # rebuild the panel meanwhile: aim at the field, then find it
        # again before the click (a deleted QLineEdit stopped a script).
        self.glide(editor, editor.rect().center())
        fresh = getattr(panel, "_editors", {})
        editor = fresh.get(key) or next(
            (e for k, e in fresh.items() if _plain(k) == _plain(key)),
            editor)
        if sip.isdeleted(editor):
            raise ScriptError(f"'{key}' went away while the panel was "
                              "rebuilt: select the node again")
        panel.ensureWidgetVisible(editor)
        edit = editor.lineEdit() if hasattr(editor, "lineEdit") and \
            editor.lineEdit() is not None else editor
        self.click(edit)
        if hasattr(edit, "selectAll"):
            edit.selectAll()
        QTest.keyClicks(edit, text)
        QTest.keyClick(edit, Qt.Key_Return)
        self.wait(PAUSE)
        if sip.isdeleted(editor):
            return
        if hasattr(editor, "maximum") and hasattr(editor, "value"):
            # a spin box refuses the keys past its range: 1024 typed into
            # a 3..512 box stayed "102" without a word (2026-12-11)
            try:
                wanted = float(text)
            except ValueError:
                return
            got = editor.value()
            if abs(got - wanted) > 1e-9:
                raise ScriptError(
                    f"'{key}' took {got:g}, not {text}: the field allows "
                    f"{editor.minimum():g} to {editor.maximum():g}")

    def _tree(self, step):
        tree = self.win.builder.active_tree()
        node = None
        if step.get("node_id") is not None:
            node = next((n for n in self.win.model.root.walk()
                         if n.id == int(step["node_id"])), None)
        elif step.get("name"):
            want = _plain(step["name"])
            node = next((n for n in self.win.model.root.walk()
                         if _plain(n.name) == want), None)
        item = tree._item_of(node) if node is not None else None
        if item is None and step.get("name"):
            want = _plain(step["name"])      # a row that is no node
            stack = [tree.invisibleRootItem()]
            while stack and item is None:
                it = stack.pop()
                for i in range(it.childCount()):
                    child = it.child(i)
                    if _plain(child.text(0)).startswith(want):
                        item = child
                        break
                    stack.append(child)
        if item is None:
            raise ScriptError("no such row in the tree")
        tree.scrollToItem(item)
        rect = tree.visualItemRect(item)
        at = QPoint(rect.left() + 30, rect.center().y())
        self.click(tree.viewport(), at,
                   double=bool(step.get("double")),
                   button=Qt.RightButton if step.get("right")
                   else Qt.LeftButton,
                   mods=Qt.ControlModifier if step.get("ctrl")
                   else Qt.NoModifier)
        if step.get("right"):
            # a real right click is followed by Qt's context-menu event;
            # QTest's is not, so no menu ever opened
            from PyQt5.QtGui import QContextMenuEvent
            vp = tree.viewport()
            self._handled = None
            self._context = True
            try:
                QApplication.sendEvent(vp, QContextMenuEvent(
                    QContextMenuEvent.Mouse, at, vp.mapToGlobal(at)))
            finally:
                self._context = False
            self.wait(PAUSE)

    def _key(self, step, mods):
        name = str(step.get("key") or "")
        key = _KEYS.get(name.lower())
        if key is None and len(name) == 1 and name.isalnum() and \
                name.isascii():
            # a letter or digit as a key code, so Ctrl+Z reaches the
            # window's shortcut like Delete does (it went in as text)
            key = ord(name.upper())        # Qt.Key_A.. / Key_0.. = ASCII
        where = str(step.get("in") or "").lower()
        if where in ("3d", "sketch", "2d"):
            widget = self.view(where)
        else:
            widget = QApplication.focusWidget() or (
                self.win.view3d if self.win.view3d.isVisible()
                else self.win.view2d.viewport())
        if key is not None and self._shortcut(widget, key, mods):
            pass
        elif key is not None:
            QTest.keyClick(widget, key, mods)
        elif len(name) == 1:
            QTest.keyClick(widget, name, mods)
        else:
            raise ScriptError(f"unknown key '{name}'")
        self.wait(PAUSE)


    def _shortcut(self, widget, key, mods):
        """Run the window's action that owns *key* when the window is not
        the active one: Qt fires a menu shortcut (Delete, Ctrl+Z) only for
        the active window, and a script often drives kCAD from behind
        another app — Delete on a tree row did nothing (2026-12-11).
        Never while a text field has the key."""
        from PyQt5.QtWidgets import (QAbstractSpinBox, QLineEdit,
                                     QPlainTextEdit, QTextEdit)
        if self.win.isActiveWindow() or isinstance(
                widget, (QLineEdit, QTextEdit, QPlainTextEdit,
                         QAbstractSpinBox)):
            return False
        seq = QKeySequence(int(mods) | int(key))
        for act in self.win.findChildren(QAction):
            if act.isEnabled() and any(s == seq for s in act.shortcuts()):
                act.trigger()
                self.notes.append(f"ran {act.text().replace('&', '')!r}")
                return True
        # the window's own QShortcuts too (Esc: stop the tool, else
        # unselect — a script's Esc on the 3D view left the selection,
        # 2026-12-12), unless the widget claims the key first, as Qt
        # asks it with a ShortcutOverride
        from PyQt5.QtCore import QEvent
        from PyQt5.QtGui import QKeyEvent
        from PyQt5.QtWidgets import QShortcut
        for sc in self.win.findChildren(QShortcut):
            if not sc.isEnabled() or sc.key() != seq:
                continue
            ev = QKeyEvent(QEvent.ShortcutOverride, int(key), mods)
            ev.ignore()
            QApplication.sendEvent(widget, ev)
            if ev.isAccepted():
                return False
            sc.activated.emit()
            self.notes.append("ran the window's %s" % seq.toString())
            return True
        return False


# ------------------------------------------------------------ what is there
def _signature(win):
    """What a step may change, to say whether it did anything."""
    from .tool_panel import ToolPanel
    try:
        code = zlib.crc32(win.model.to_scad().encode("utf-8"))
    except Exception:
        code = 0
    tree = win.builder.active_tree()
    panels = tuple(p.title.text() for p in win.findChildren(ToolPanel)
                   if p.isVisible())
    checked = tuple(sorted(str(a.data()) for a in win.findChildren(QAction)
                           if a.isCheckable() and a.isChecked()
                           and isinstance(a.data(), str)))
    scene = win.view2d.scene()
    tabs = tuple(b.currentIndex() for b in win.findChildren(QTabBar)
                 if b.isVisible())
    return (code, tabs, tuple(n.id for n in tree.selected_nodes()), panels,
            checked, len(scene.items()) if scene is not None else 0,
            win.view2d.isVisible(), win.view3d.isVisible(),
            bool((getattr(win, "_plane_pick", None) or {}).get("polys")))


def _tab_names(win, bar):
    """The names of *bar*'s tabs. The browser's are icons in the
    SolidWorks and Fusion looks, their tooltips long sentences: the
    names they had are kept on the window (`_tab_texts`)."""
    names = [bar.tabText(i).replace("&", "") for i in range(bar.count())]
    builder = getattr(win, "builder", None)
    saved = getattr(win, "_tab_texts", None)
    if builder is not None and saved and bar is builder.tabBar():
        names = [n or (saved[i][0].replace("&", "") if i < len(saved)
                       else "") for i, n in enumerate(names)]
    return names


def describe(win):
    """What is on screen: what a script can press, click and type."""
    from . import sketch_mode
    from .tool_panel import ToolPanel
    tabs = []
    for bar in win.findChildren(QTabBar):
        if bar.isVisible() and bar.count():
            names = _tab_names(win, bar)
            tabs.append({"tabs": names,
                         "current": names[bar.currentIndex()]
                         if 0 <= bar.currentIndex() < len(names) else ""})
    buttons, seen = [], set()
    for b in win.findChildren(QToolButton):
        act = b.defaultAction()
        if not b.isVisible() or act is None:
            continue
        key = act.data() if isinstance(act.data(), str) else None
        name = act.text().replace("&", "")
        ident = key or name
        if not ident or ident in seen:
            continue
        seen.add(ident)
        row = {"button": ident, "name": name}
        if not b.isEnabled():
            row["greyed"] = True
        if act.isCheckable() and act.isChecked():
            row["on"] = True
        buttons.append(row)
        menu = b.menu() if b.objectName() == "flyout" else None
        for other in (menu.actions() if menu is not None else []):
            okey = other.data() if isinstance(other.data(), str) else None
            oname = other.text().replace("&", "")
            oident = okey or oname
            if not oident or oident in seen:
                continue
            seen.add(oident)
            orow = {"button": oident, "name": oname, "in_flyout": ident}
            if not other.isEnabled():
                orow["greyed"] = True
            buttons.append(orow)
    panels = []
    for p in win.findChildren(ToolPanel):
        if not p.isVisible():
            continue
        fields = {}
        for key, w in p.fields.items():
            if not w.isVisible():
                continue
            if isinstance(w, QComboBox):
                fields[key] = {"choose": [w.itemText(i)
                                          for i in range(w.count())],
                               "now": w.currentText()}
            elif isinstance(w, QCheckBox):
                fields[key] = {"check": w.isChecked()}
            elif isinstance(w, (QDoubleSpinBox, QSpinBox)):
                fields[key] = {"type": w.value()}
            elif isinstance(w, QLineEdit):
                fields[key] = {"type": w.text()}
        panels.append({"title": p.title.text(), "fields": fields,
                       "boxes": sorted(p.boxes),
                       "ok_enabled": p.ok.isEnabled()})
    dialogs = []
    for top in QApplication.topLevelWidgets():
        if isinstance(top, QDialog) and top.isVisible():
            dialogs.append({
                "title": top.windowTitle(),
                "buttons": [b.text().replace("&", "")
                            for b in top.findChildren(QPushButton)
                            if b.isVisible() and b.text()]})
    tree = win.builder.active_tree()
    try:
        # a sketch OPEN (2D, or drawn in the 3D view) — not "this style
        # has one canvas", which is always true in the SolidWorks style
        sketching = bool(sketch_mode.sketching(win)
                         or sketch_mode._in_3d(win))
    except Exception:
        sketching = False
    return {
        "tabs": tabs, "buttons": buttons[:160], "tool_windows": panels,
        "dialogs": dialogs, "sketch_mode": sketching,
        "on_screen": {"3d": win.view3d.isVisible(),
                      "sketch": win.view2d.isVisible()},
        "planes_offered": bool((getattr(win, "_plane_pick", None)
                                or {}).get("polys")),
        "selected": [n.name for n in tree.selected_nodes()],
    }


def play(win, steps, speed=1.0, show_pointer=True, stop_on_error=True):
    """Play *steps*; the log, one row a step, and whether all ran."""
    import sys
    if not isinstance(steps, list):
        raise ScriptError("steps must be a list of {do: ...}")
    if len(steps) > MAX_STEPS:
        raise ScriptError(f"at most {MAX_STEPS} steps a call")
    player = Player(win, speed, show_pointer)
    log, done = [], True
    old_hook = sys.excepthook

    def hook(kind, value, tb):
        player.errors.append(f"{kind.__name__}: {value}")
        old_hook(kind, value, tb)
    sys.excepthook = hook
    said = []          # the status bar's words during the current step

    def heard(text):
        if text:
            said.append(text)
    bar = win.statusBar() if hasattr(win, "statusBar") else None
    if bar is not None:
        bar.messageChanged.connect(heard)
    player.timer.start()
    try:
        for i, step in enumerate(steps):
            row = {"step": i + 1, "do": (step or {}).get("do")}
            if not isinstance(step, dict):
                row.update(ok=False, error="a step is {do: ...}")
                log.append(row)
                done = False
                break
            before = _signature(win)
            player.notes, n_err = [], len(player.errors)
            del said[:]
            try:
                how = player.run_step(step)
                QApplication.processEvents()
                row["ok"] = True
                if how:
                    row["how"] = how
            except ScriptError as exc:
                row.update(ok=False, error=str(exc))
            except (KeyError, TypeError, ValueError) as exc:
                row.update(ok=False, error=f"bad step: {exc!r}")
            if player.background and QApplication.instance(
                    ).applicationState() == Qt.ApplicationActive:
                player.background = False
                player.notes.append(
                    "kCAD came to the front here (it was behind another "
                    "app): this step steals the user's keyboard")
            if player.notes:
                row["notes"] = list(player.notes)
            if len(player.errors) > n_err:
                row["ok"] = False
                row["app_error"] = player.errors[n_err:]
            if player.problems:
                row.update(ok=False, error="; ".join(player.problems))
                del player.problems[:]
            if row["ok"] and row["do"] in (
                    "press", "click", "drag", "ok", "cancel", "tree",
                    "type", "choose", "check", "tab", "key", "box"):
                row["changed"] = _signature(win) != before
                if not row["changed"] and said:
                    # what the app answered: a relation or dimension it
                    # refused is said only there (a Vertical refused
                    # twice read as two plain clicks)
                    row["status"] = said[-1]
                if step.get("expect") == "changed" and not row["changed"]:
                    row.update(ok=False, error="nothing changed after "
                               "this step (the click did nothing)")
            log.append(row)
            if not row["ok"]:
                done = False
                if stop_on_error:
                    break
        player.wait(0.4)
        if player.values or player.answers:
            # a step that stopped the script left its sizes unused: say
            # so, or the next call types the wrong number into the box
            done = False
            log.append({"step": "end", "do": "unused", "ok": False,
                        "error": "queued values / answers were not used",
                        "unused_values": list(player.values),
                        "unused_answers": list(player.answers),
                        "note": "these queued values / answers were never "
                                "used and are dropped: queue them again "
                                "before the click that needs them"})
    finally:
        sys.excepthook = old_hook
        if bar is not None:
            try:
                bar.messageChanged.disconnect(heard)
            except TypeError:
                pass
        player.close()
    return log, done


# ------------------------------------------------------------------- MCP
def mcp_mouse(ex, params):
    from .mcp_server import IMAGE_KEY
    win = ex._w
    steps = params.get("steps")
    out = {}
    if steps:
        log, done = play(win, steps,
                         float(params.get("speed", DEFAULT_SPEED)),
                         params.get("show_pointer", True),
                         params.get("stop_on_error", True))
        out["steps"] = log
        out["completed"] = done
        out["ran"] = len(log)
        out["of"] = len(steps)
        if not done:
            out["stopped"] = (
                f"Stopped at step {log[-1]['step']}: "
                f"{log[-1].get('error') or log[-1].get('app_error')}. "
                "The steps after it were not run. A click that does "
                "nothing or an app_error is a KherveCAD bug to report, "
                "not a reason to edit the model another way.")
        idle = [r["step"] for r in log if r.get("changed") is False]
        if idle:
            out["no_change_seen"] = idle
            out["no_change_note"] = (
                "These steps changed nothing this tool can see (model, "
                "selection, tool windows, buttons). Normal for the first "
                "click of a two-click tool; otherwise look at the "
                "picture — the click may have missed.")
    out["screen"] = describe(win)
    if params.get("picture", True):
        QApplication.processEvents()
        image = win.grab().toImage()
        width = int(params.get("max_width") or 1300)
        if image.width() > width:
            image = image.scaledToWidth(width, Qt.SmoothTransformation)
        out[IMAGE_KEY] = ex._png(image)
    return out
