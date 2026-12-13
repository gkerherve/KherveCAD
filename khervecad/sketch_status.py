# KherveCAD - easy CAD GUI on the OpenSCAD engine.
# Copyright (C) 2026 Gwilherm Kerherve. GPL-3.0-or-later; see LICENSE.
"""The status bar while a sketch is edited, as SolidWorks shows it
(2026-12-13, the user: "make it like SolidWorks"): "Under Defined ·
Editing Sketch 3" at the right of the status bar — Fully Defined once
every shape is held, Over Defined when relations fight.

`text(window)` is the words (Qt-free apart from the window), `install`
puts one permanent label on the status bar, kept up to date by a light
timer that only works while a sketch is open."""

INTERVAL_MS = 400

WORDS = {"free": "Under Defined", "defined": "Fully Defined",
         "over": "Over Defined"}


def definedness(states) -> str:
    """'over' if any shape is over defined, else 'free' if any can move,
    else 'defined'. An empty sketch is 'free'."""
    vals = set(states.values())
    if "over" in vals:
        return "over"
    if not vals or "free" in vals:
        return "free"
    return "defined"


def container_of(window):
    """The node holding the sketch being edited, or None."""
    from . import sketch_focus
    focus = sketch_focus.current(window)
    if focus is None:
        return None
    return focus.group or focus.container or window._render_scope()[0]


def text(window) -> str:
    cont = container_of(window)
    if cont is None:
        return ""
    from . import language, sketch_state
    try:
        st = sketch_state.states(window.model, cont)
    except Exception:
        st = {}
    word = WORDS[definedness(st)]
    return "%s   ·   %s %s" % (language.tr(word), language.tr("Editing"),
                               cont.name)


def install(window):
    """One permanent label on the window's status bar."""
    if getattr(window, "_sketch_status", None) is not None:
        return window._sketch_status
    from PyQt5.QtCore import QTimer
    from PyQt5.QtWidgets import QLabel
    label = QLabel("")
    label.setObjectName("sketchStatus")
    window.statusBar().addPermanentWidget(label)
    label.hide()
    timer = QTimer(label)
    timer.setInterval(INTERVAL_MS)

    def tick():
        try:
            words = text(window)
        except Exception:
            words = ""
        label.setText(words)
        label.setVisible(bool(words))
        if not words:
            timer.stop()
    timer.timeout.connect(tick)
    label._kc_tick = tick
    label._kc_timer = timer
    window._sketch_status = label
    return label


def start(window):
    """A sketch was opened: show and keep the label current."""
    label = install(window)
    label._kc_tick()
    label._kc_timer.start()
