"""Code folding for the Code tab (2026-12-14, the user: "a tree like
structure in the code so we could minimise some parts"). Every line that
opens a `{` (or a `[` it does not close, like kcad_constraints) is a fold:
a triangle in the gutter hides the lines down to the matching close, the
closing line kept. Folds survive the program being written again when
the opening line still reads the same.

Copyright (C) 2026 Gwilherm Kerherve

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.
"""

#: gutter width kept for the triangles, px
WIDTH = 14


def _strip(line):
    """The line without its strings and // comment."""
    out, quote, i = [], False, 0
    while i < len(line):
        ch = line[i]
        if quote:
            if ch == "\\":
                i += 2
                continue
            if ch == '"':
                quote = False
        elif ch == '"':
            quote = True
        elif line.startswith("//", i):
            break
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def ranges(lines):
    """{start line: end line}: a bracket opened on one line and closed
    two or more lines further down makes a fold (the outermost one if a
    line opens several)."""
    out, stack = {}, []
    for n, line in enumerate(lines):
        for ch in _strip(line):
            if ch in "{[(":
                stack.append(n)
            elif ch in "}])" and stack:
                start = stack.pop()
                if n - start >= 2:
                    out[start] = max(out.get(start, n), n)
    return out


class Folding:
    """Fold state of one CodeView."""

    def __init__(self, editor):
        self.editor = editor
        self.folded = {}          # start line -> its text when folded
        self._ranges = {}
        editor.document().contentsChanged.connect(self._dirty)
        self._stale = True

    def _dirty(self):
        self._stale = True

    def current(self):
        if self._stale:
            self._ranges = ranges(self.editor.toPlainText().split("\n"))
            self._stale = False
        return self._ranges

    # ------------------------------------------------------------ edits
    def toggle(self, line):
        if line not in self.current():
            return False
        if line in self.folded:
            self._show(line)
        else:
            self._hide(line)
        self._relayout()
        return True

    def fold_all(self):
        for start in sorted(self.current()):
            if start not in self.folded:
                self._hide(start)
        self._relayout()

    def unfold_all(self):
        for start in list(self.folded):
            self._show(start)
        self._relayout()

    def reapply(self):
        """After the text was written again: fold the same openings."""
        doc = self.editor.document()
        keep = dict(self.folded)
        self.folded = {}
        self._stale = True
        rng = self.current()
        for start, text in sorted(keep.items()):
            block = doc.findBlockByNumber(start)
            if start in rng and block.isValid() and block.text() == text:
                self._hide(start)
        self._relayout()

    def _hide(self, start):
        end = self.current().get(start)
        if end is None:
            return
        doc = self.editor.document()
        self.folded[start] = doc.findBlockByNumber(start).text()
        for n in range(start + 1, end):
            block = doc.findBlockByNumber(n)
            if block.isValid():
                block.setVisible(False)

    def _show(self, start):
        end = self.current().get(start, start)
        doc = self.editor.document()
        self.folded.pop(start, None)
        for n in range(start + 1, end):
            # a fold inside stays folded
            inner = [s for s in self.folded if s < n < self._ranges.get(s, 0)]
            block = doc.findBlockByNumber(n)
            if block.isValid() and not inner:
                block.setVisible(True)

    def _relayout(self):
        ed = self.editor
        doc = ed.document()
        doc.markContentsDirty(0, doc.characterCount())
        ed.viewport().update()
        ed._gutter.update()
        ed._update_gutter_width(0)

    # ------------------------------------------------------------ paint
    def paint(self, painter, block_number, top, height, colour):
        """The triangle beside a fold's first line."""
        from PyQt5.QtCore import QPointF, Qt
        from PyQt5.QtGui import QPolygonF
        if block_number not in self.current():
            return
        x = self.editor._gutter.width() - WIDTH + 3
        cy = top + height / 2.0
        s = 4.0
        if block_number in self.folded:          # ▸
            pts = [QPointF(x, cy - s), QPointF(x + s * 1.6, cy),
                   QPointF(x, cy + s)]
        else:                                    # ▾
            pts = [QPointF(x - 1, cy - s * 0.7),
                   QPointF(x + s * 1.8, cy - s * 0.7),
                   QPointF(x + s * 0.4, cy + s)]
        painter.save()
        painter.setPen(Qt.NoPen)
        painter.setBrush(colour)
        painter.drawPolygon(QPolygonF(pts))
        painter.restore()
