"""The TOOL PANEL: one window per tool that says what to do and holds its
options — SolidWorks' PropertyManager, SolidCraft's tool windows
(2026-10-28, the user: "very easy, very descriptive ... I would like this
for many types of tools").

`ToolPanel(window, view, title)` stands BESIDE *view* (over the tree
column) in the main window — on the drawing it hid what to click — or
inside a bare view. It is themed from the app's own tokens (`style.
tokens`), so it looks like the rest of the program in every theme, and is
built from rows:

- `selection(key, caption, empty)` — a box filled by clicks in the view;
  the active one is outlined in the accent colour, a click makes a box
  active (`on_activate`);
- `choice(caption, options, value, on_change)` — a drop-down;
- `number(caption, value, on_change, suffix)` — a spin box;
- `check(caption, value, on_change)`, `section(title)`, `hint(text)`;
- `picklist(caption, on_remove)` — what was clicked, one named row each,
  taken out again by Remove, Delete or a double-click;
- OK / Cancel (`set_ok_enabled`), Enter / Esc are the view's.

Copyright (C) 2026 Gwilherm Kerherve

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.
"""

from PyQt5.QtCore import QEvent, QObject, QPoint, Qt
from PyQt5.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFrame,
                             QGridLayout, QHBoxLayout, QLabel, QLayout,
                             QPushButton, QVBoxLayout, QWidget)

WIDTH = 290


def _qss():
    from .style import tokens
    t = tokens()
    accent = t.get("select", "#2176c7")
    return f"""
QFrame#toolPanel {{ background: {t['card']}; border: 1px solid {t['border']};
    border-radius: 8px; }}
QFrame#toolPanel QLabel {{ color: {t['text']}; background: transparent; }}
QLabel#toolTitle {{ font-weight: 700; font-size: 14px; }}
QLabel#toolHint {{ color: {t['icon']}; }}
QLabel#toolSection {{ font-weight: 700; color: {t['icon']};
    letter-spacing: 1px; }}
QFrame#toolBox {{ background: {t['editor']}; border: 1px solid {t['border']};
    border-radius: 6px; }}
QLabel#toolBoxCaption {{ font-weight: 700; }}
QPushButton#toolOk {{ background: {accent}; color: white; border: none;
    border-radius: 5px; padding: 6px 18px; font-weight: 700; }}
QPushButton#toolOk:disabled {{ background: {t['border']};
    color: {t['card']}; }}
QPushButton#toolCancel {{ background: {t['window']}; color: {t['text']};
    border: 1px solid {t['border']}; border-radius: 5px;
    padding: 6px 14px; }}
QPushButton#toolCancel:hover {{ background: {t['hover']}; }}
"""


def language_tr(text):
    from . import language
    return language.tr(text)


class _Box(QFrame):
    """A selection box: caption and what it holds; a click activates."""

    def __init__(self, panel, key, caption, on_activate):
        super().__init__(panel)
        self.key, self._on_activate = key, on_activate
        self.setObjectName("toolBox")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 5, 8, 6)
        lay.setSpacing(2)
        self.caption = QLabel(caption, self)
        self.caption.setObjectName("toolBoxCaption")
        self.body = QLabel(self)
        self.body.setWordWrap(True)
        self.body.setFixedWidth(WIDTH - 44)
        lay.addWidget(self.caption)
        lay.addWidget(self.body)
        self.setCursor(Qt.PointingHandCursor)

    def set_text(self, text):
        self.body.setText(text)
        # a wrapped label in a fixed-width box kept ONE line's height, so
        # a long text ("— select lines, or click an edge of the part")
        # was cut off (the user, 2026-11-15): give it the lines it needs
        w = self.body.width() or self.body.maximumWidth()
        self.body.setMinimumHeight(max(
            self.body.fontMetrics().height(),
            self.body.heightForWidth(w)))
        self.updateGeometry()
        panel = self.parent()
        if panel is not None and panel.isVisible():
            panel.adjustSize()

    def set_active(self, on):
        # its own small stylesheet: re-polishing through self.style()
        # handed PyQt the panel's style-sheet style, which Qt replaces
        # when a sheet is set again — the stale handle crashed PyQt's
        # clean-up at exit
        if on:
            from .style import tokens
            t = tokens()
            self.setStyleSheet(
                "QFrame#toolBox { border: 2px solid %s; background: %s; }"
                % (t.get("select", "#2176c7"), t["hover"]))
        else:
            self.setStyleSheet("")

    def mousePressEvent(self, event):
        if self._on_activate is not None:
            self._on_activate(self.key)
        event.accept()


class ToolPanel(QFrame):
    """A tool's window: title, rows, OK / Cancel."""

    _last_pos = None           # a moved window opens there next time

    def __init__(self, view, title, on_ok=None, on_cancel=None):
        win = view.window()
        # the drawing area: a QGraphicsView's viewport, else the widget
        # itself (the 3D view)
        area = view.viewport() if hasattr(view, "viewport") else view
        self._beside = win is not None and win is not view
        super().__init__(win if self._beside else area)
        self.view, self.area = view, area
        if self._beside:
            # a real window, moved by its title bar (2026-11-01, the user);
            # it does not take the keyboard from the view
            self.setWindowFlags(Qt.Tool)
            self.setAttribute(Qt.WA_ShowWithoutActivating, True)
            self.setWindowTitle(title)
        self.setObjectName("toolPanel")
        self.setStyleSheet(_qss())
        self.boxes, self.fields, self._rows = {}, {}, {}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 12)
        lay.setSpacing(7)
        lay.setSizeConstraint(QLayout.SetFixedSize)   # always fits
        self.title = QLabel(title, self)
        self.title.setObjectName("toolTitle")
        lay.addWidget(self.title)
        self._body = lay
        self._grid = None
        row = QHBoxLayout()
        row.addStretch(1)
        self.cancel = QPushButton("Cancel", self)
        self.cancel.setObjectName("toolCancel")
        self.ok = QPushButton("OK", self)
        self.ok.setObjectName("toolOk")
        for b in (self.cancel, self.ok):
            b.setFocusPolicy(Qt.NoFocus)          # keys stay with the view
            b.setCursor(Qt.PointingHandCursor)
            row.addWidget(b)
        for b in (self.cancel, self.ok):
            # the keyboard goes back to the main window after a click on
            # the tool window (macOS: Return and Esc went nowhere, and the
            # next click in the view was spent bringing the window back)
            b.clicked.connect(self._give_back_focus)
        if on_ok is not None:
            self.ok.clicked.connect(on_ok)
        if on_cancel is not None:
            self.cancel.clicked.connect(on_cancel)
        self._buttons = row
        self.hide()
        area.installEventFilter(self)
        if self._beside:
            self.parentWidget().installEventFilter(self)

    # ------------------------------------------------------------ rows
    def hint(self, text):
        label = QLabel(text, self)
        label.setObjectName("toolHint")
        label.setWordWrap(True)
        label.setFixedWidth(WIDTH - 24)
        self._body.addWidget(label)
        self._grid = None
        return label

    def section(self, title):
        label = QLabel(title.upper(), self)
        label.setObjectName("toolSection")
        self._body.addWidget(label)
        self._grid = None
        return label

    def selection(self, key, caption, empty="", on_activate=None):
        box = _Box(self, key, caption, on_activate)
        box.set_text(empty)
        self._body.addWidget(box)
        self.boxes[key] = box
        self._grid = None
        return box

    def picklist(self, key, caption, on_remove, on_current=None):
        """A box listing what was picked, one row each (2026-12-12, the
        user: the Fillet's edges were clicked but never shown, so a wrong
        one could not be seen or taken out — "a bit like the Mirror").
        `set_picks(key, [(label, data)])` fills it; Remove, the Delete
        key or a double-click calls *on_remove(data)*; *on_current(data
        or None)* follows the row selected."""
        from PyQt5.QtWidgets import (QHBoxLayout, QListWidget,
                                     QPushButton)
        box = QFrame(self)
        box.setObjectName("toolBox")
        lay = QVBoxLayout(box)
        lay.setContentsMargins(8, 5, 8, 6)
        lay.setSpacing(3)
        head = QHBoxLayout()
        cap = QLabel(caption, box)
        cap.setObjectName("toolBoxCaption")
        head.addWidget(cap)
        head.addStretch(1)
        remove = QPushButton(language_tr("Remove"), box)
        remove.setEnabled(False)
        head.addWidget(remove)
        lay.addLayout(head)
        lst = QListWidget(box)
        lst.setFixedWidth(WIDTH - 44)
        lst.setMaximumHeight(150)
        lst.setFocusPolicy(Qt.ClickFocus)
        lay.addWidget(lst)

        def take(item=None):
            item = item or lst.currentItem()
            if item is not None:
                on_remove(item.data(Qt.UserRole))
        remove.clicked.connect(lambda: take())
        lst.itemDoubleClicked.connect(take)

        def menu(pos):
            """Right-click a row: Remove it (2026-12-12, the user)."""
            from PyQt5.QtWidgets import QMenu
            item = lst.itemAt(pos)
            if item is None or item.data(Qt.UserRole) is None:
                return None
            lst.setCurrentItem(item)
            m = QMenu(lst)
            m.addAction(language_tr("Remove “{name}”").format(
                name=item.text().split("  ·  ")[0]),
                lambda: take(item))
            lst._menu = m
            m.popup(lst.viewport().mapToGlobal(pos))
            return m
        lst.setContextMenuPolicy(Qt.CustomContextMenu)
        lst.customContextMenuRequested.connect(menu)
        lst.row_menu = menu

        def current(item, _prev=None):
            remove.setEnabled(item is not None)
            if on_current is not None:
                on_current(item.data(Qt.UserRole) if item else None)
        lst.currentItemChanged.connect(current)

        class _Keys(QObject):
            def eventFilter(self, obj, event):
                if event.type() == QEvent.ShortcutOverride and \
                        event.key() in (Qt.Key_Delete, Qt.Key_Backspace):
                    event.accept()         # not Edit ▸ Delete's: ours
                    return True
                if event.type() == QEvent.KeyPress and event.key() in (
                        Qt.Key_Delete, Qt.Key_Backspace):
                    take()
                    return True
                return False
        lst._keys = _Keys(lst)
        lst.installEventFilter(lst._keys)
        self._body.addWidget(box)
        self.lists = getattr(self, "lists", {})
        self.lists[key] = lst
        lst.remove_button = remove
        self._grid = None
        return lst

    def set_picks(self, key, rows):
        """Fill the picklist *key* with [(label, data)]; the selected
        row stays selected when its data is still there."""
        lst = getattr(self, "lists", {}).get(key)
        if lst is None:
            return
        cur = lst.currentItem()
        keep = cur.data(Qt.UserRole) if cur is not None else None
        lst.blockSignals(True)
        lst.clear()
        again = None
        for label, data in rows:
            from PyQt5.QtWidgets import QListWidgetItem
            item = QListWidgetItem(label, lst)
            item.setData(Qt.UserRole, data)
            if keep is not None and data == keep:
                again = item
        if again is not None:
            lst.setCurrentItem(again)
        lst.blockSignals(False)
        lst.remove_button.setEnabled(lst.currentItem() is not None)
        if not rows:
            lst.addItem(language_tr("— nothing picked yet"))
            lst.item(0).setFlags(Qt.NoItemFlags)
        if self.isVisible():
            self.adjustSize()

    def _grid_row(self, caption, widget, key):
        if self._grid is None:
            holder = QWidget(self)
            self._grid = QGridLayout(holder)
            self._grid.setContentsMargins(0, 0, 0, 0)
            self._grid.setHorizontalSpacing(10)
            self._grid.setVerticalSpacing(6)
            self._grid.setColumnMinimumWidth(1, 150)
            self._body.addWidget(holder)
        r = self._grid.rowCount()
        label = QLabel(caption, self)
        self._grid.addWidget(label, r, 0)
        self._grid.addWidget(widget, r, 1)
        self.fields[key] = widget
        self._rows[key] = (label, widget)
        return widget

    def choice(self, key, caption, options, value, on_change):
        """*options* [(value, label)]."""
        combo = QComboBox(self)
        for v, text in options:
            combo.addItem(text, v)
        i = max(0, combo.findData(value))
        combo.setCurrentIndex(i)
        combo.currentIndexChanged.connect(
            lambda _i: on_change(combo.currentData()))
        return self._grid_row(caption, combo, key)

    def number(self, key, caption, value, on_change, suffix=" mm",
               minimum=0.0, maximum=1e6, step=1.0, decimals=2):
        spin = QDoubleSpinBox(self)
        spin.setRange(minimum, maximum)
        spin.setDecimals(decimals)
        spin.setSingleStep(step)
        spin.setSuffix(suffix)
        spin.setKeyboardTracking(False)        # one change per value typed
        spin.setValue(float(value))
        spin.valueChanged.connect(on_change)
        return self._grid_row(caption, spin, key)

    def check(self, key, caption, value, on_change):
        box = QCheckBox(caption, self)
        box.setChecked(bool(value))
        box.toggled.connect(on_change)
        self._body.addWidget(box)
        self.fields[key] = box
        self._rows[key] = (box, box)
        self._grid = None
        return box

    def finish(self):
        """Adds OK / Cancel under the rows; call once the rows are in."""
        self._body.addLayout(self._buttons)

    # ---------------------------------------------------------- state
    def set_value(self, key, value):
        """Show *value* in a field without calling its handler."""
        w = self.fields.get(key)
        if w is None:
            return
        w.blockSignals(True)
        try:
            if isinstance(w, QDoubleSpinBox):
                w.setValue(float(value))
            elif isinstance(w, QComboBox):
                i = w.findData(value)
                if i >= 0:
                    w.setCurrentIndex(i)
            elif isinstance(w, QCheckBox):
                w.setChecked(bool(value))
        finally:
            w.blockSignals(False)

    def show_row(self, key, on):
        for w in self._rows.get(key, ()):
            w.setVisible(on)

    def set_active(self, key):
        for k, box in self.boxes.items():
            box.set_active(k == key)

    def set_ok_enabled(self, on):
        self.ok.setEnabled(bool(on))

    def open(self):
        self.setStyleSheet(_qss())             # the theme of the moment
        self._begin_step()
        self.show()
        self.adjustSize()
        self.place()

    def place(self):
        if self._beside:
            if ToolPanel._last_pos is not None:   # where it was left
                self.move(ToolPanel._last_pos)
            else:
                vp = self.area
                if not vp.isVisible():
                    return
                # first beside the view, over the tree, not on the drawing
                at = vp.mapToGlobal(QPoint(0, 8))
                x = at.x() - self.width() - 6
                win = self.parentWidget().mapToGlobal(QPoint(0, 0))
                self.move(x if x >= win.x() else at.x() + 12, at.y())
            self._placed = True
        else:
            self.move(12, 12)
        self.raise_()

    def moveEvent(self, event):
        super().moveEvent(event)
        if self._beside and getattr(self, "_placed", False) and \
                self.isVisible():
            ToolPanel._last_pos = self.pos()

    def _give_back_focus(self, *_a):
        """Keys back to the view after a button, without stealing the
        front from another app."""
        try:
            win = self.view.window()
            if win is not None and win is not self and app_is_active():
                # Only while kCAD is the app in front: activateWindow
                # brings the whole app forward on macOS, so a mouse
                # script pressing OK took the keyboard (and the front)
                # from whatever the user was doing in another app.
                win.activateWindow()
                win.raise_()
            self.view.setFocus(Qt.OtherFocusReason)
        except RuntimeError:               # the view is already gone
            pass

    # ------------------------------------------------- one undo step
    # Everything done while the window is open — the feature it made,
    # each typed value, OK — is ONE undo step, as in SolidWorks
    # (2026-12-11, the user's snow globe: undo after an Extruded Cut only
    # took back its last typed depth, the cut stayed).
    def _model(self):
        try:
            return getattr(self.view.window(), "model", None)
        except RuntimeError:
            return None

    def _begin_step(self):
        if getattr(self, "_step_open", False):
            return
        model = self._model()
        if model is None or not hasattr(model, "undo_stack"):
            return
        import time
        # (the feature's own capture is still waiting on its 0 ms timer:
        # it is pushed after this, and every later one merges into it)
        model._merge_since = time.monotonic()
        self._step_open = True

    def _end_step(self):
        if not getattr(self, "_step_open", False):
            return
        self._step_open = False
        model = self._model()
        if model is None:
            return
        try:
            model._capture()                   # the last typed value
        except Exception:
            pass
        model._merge_since = None

    def hideEvent(self, event):
        super().hideEvent(event)
        self._end_step()
        if getattr(self, "_beside", False):
            self._give_back_focus()

    def closeEvent(self, event):
        """The window's own close button is Cancel."""
        event.ignore()
        self.cancel.click()

    def eventFilter(self, obj, event):
        # (asked while the window is being taken down, its Python half
        # is already gone: an AttributeError out of a Qt callback aborts
        # the app — the crash at exit the drag tests showed now and then)
        if not getattr(self, "_beside", True) and event.type() in (
                QEvent.Resize, QEvent.Move, QEvent.Show) and self.isVisible():
            self.place()
        return False


def app_is_active() -> bool:
    """True when kCAD is the application the user has in front."""
    from PyQt5.QtWidgets import QApplication
    app = QApplication.instance()
    return app is not None and \
        app.applicationState() == Qt.ApplicationActive


def activate(window) -> None:
    """activateWindow, but only while kCAD is already in front: a
    window opened by a mouse script must not take the user's keyboard
    from another app."""
    if app_is_active():
        window.activateWindow()
