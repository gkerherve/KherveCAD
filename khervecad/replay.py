# KherveCAD - easy CAD GUI on the OpenSCAD engine.
# Copyright (C) 2026 Gwilherm Kerherve. GPL-3.0-or-later; see LICENSE.
"""Replay build: the part put together on screen piece by piece
(2026-12-13, the user: a program applied in fast mode appears all at
once — "show the assembly without the mouse").

The pieces are the leaves of the part's CSG tree, in program order:
through unions, groups, Objects, differences (body first, then each
cut), intersections and loops (each shape of a loop body: every copy
at once), and through a single-child placement / colour round one of those.
Any other node is one piece. Every piece is
hidden, then shown one by one on a timer; the document never changes —
the visible flags are set without a signal (no undo step, no dirty
flag) and put back at the end."""

from PyQt5.QtCore import QTimer

#: what is opened to find the pieces
OPEN = {"union", "difference", "component", "variables", "for_loop",
        "intersection"}
#: a one-child wrapper looked through when it holds one of OPEN
THROUGH = {"translate", "rotate", "scale", "mirror", "color", "multmatrix"}
STEP_MS = 700
MAX_PIECES = 60


def _opens(node):
    if node.type in OPEN:
        return True
    return node.type in THROUGH and len(node.children) == 1 and \
        _opens(node.children[0])


def pieces(root):
    """The leaf pieces under *root*, in program order."""
    out = []

    def walk(node):
        for child in node.children:
            if not child.visible:
                continue
            if child.type == "assign":
                continue
            if _opens(child):
                walk(child)
            else:
                out.append(child)
    walk(root)
    return out


def start(window, step_ms=STEP_MS):
    """Replay the render scope's build. Returns how many pieces."""
    stop(window)
    root = window._render_scope()[0]
    parts = pieces(root)
    if len(parts) > MAX_PIECES:          # too many: group the tail
        parts = parts[:MAX_PIECES]
    if not parts:
        return 0
    for p in parts:
        p.visible = False
    state = {"parts": parts, "shown": 0}
    timer = QTimer(window)
    window._replay = (timer, state)

    def tick():
        if state["shown"] >= len(parts):
            stop(window)
            return
        parts[state["shown"]].visible = True
        state["shown"] += 1
        window._refresh_preview()
    timer.timeout.connect(tick)
    window._refresh_preview()
    timer.start(int(step_ms))
    return len(parts)


def stop(window):
    """End a replay, every piece shown again."""
    running = getattr(window, "_replay", None)
    if not running:
        return
    timer, state = running
    timer.stop()
    timer.deleteLater()
    for p in state["parts"]:
        p.visible = True
    window._replay = None
    window._refresh_preview()


def running(window):
    return bool(getattr(window, "_replay", None))
