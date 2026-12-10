# KherveCAD — a parametric CAD GUI on OpenSCAD.
# Copyright (C) 2026 the KherveCAD authors. GPL-3.0-or-later; see LICENSE.
"""Analyse ▸ Compare with Drawing: the window over drawing_overlay.

Open the drawing's picture, drag a box round the part in ONE of its
views, say which view it is (and, for a section, where it is cut), and
press Compare: the model's lines are laid over that view — green where
both agree, red where only the model has a line, orange where only the
drawing has one.
"""

import os

from PyQt5.QtCore import QPoint, QRect, QSettings, Qt
from PyQt5.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PyQt5.QtWidgets import (QCheckBox, QComboBox, QDialog, QDoubleSpinBox,
                             QFileDialog, QHBoxLayout, QLabel, QPushButton,
                             QScrollArea, QVBoxLayout, QWidget)

from . import drawing_overlay, language

_SETTINGS = ("Kherve", "KherveCAD")
VIEWS = ["Front", "Top", "Right", "Left", "Back", "Bottom"]


class SheetView(QWidget):
    """The sheet, shown to fit; a drag draws the box (sheet pixels)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.image = QImage()
        self.pixmap = QPixmap()
        self.box = None                   # (x0, y0, x1, y1) sheet pixels
        self._start = None
        self.setMinimumSize(420, 300)
        self.setCursor(Qt.CrossCursor)

    def set_image(self, image):
        self.image = image
        self.pixmap = QPixmap.fromImage(image)
        self.box = None
        self.update()

    def set_box(self, box):
        self.box = tuple(float(c) for c in box) if box else None
        self.update()

    def _frame(self):
        """(scale, x offset, y offset) of the sheet inside the widget."""
        if self.image.isNull():
            return 1.0, 0.0, 0.0
        k = min(self.width() / self.image.width(),
                self.height() / self.image.height())
        return (k, (self.width() - self.image.width() * k) / 2.0,
                (self.height() - self.image.height() * k) / 2.0)

    def _sheet(self, pos):
        k, ox, oy = self._frame()
        return ((pos.x() - ox) / k, (pos.y() - oy) / k)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#f2f2f2"))
        if self.image.isNull():
            p.setPen(QColor("#666666"))
            p.drawText(self.rect(), Qt.AlignCenter, language.tr(
                "Open the drawing's picture, then drag a box round the "
                "part in one view."))
            return
        k, ox, oy = self._frame()
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawPixmap(QRect(int(ox), int(oy), int(self.image.width() * k),
                           int(self.image.height() * k)), self.pixmap)
        if self.box:
            x0, y0, x1, y1 = self.box
            p.setPen(QPen(QColor(230, 20, 30), 2, Qt.DashLine))
            p.drawRect(QRect(QPoint(int(ox + x0 * k), int(oy + y0 * k)),
                             QPoint(int(ox + x1 * k), int(oy + y1 * k))))

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and not self.image.isNull():
            self._start = self._sheet(event.pos())
            self.box = (*self._start, *self._start)
            self.update()

    def mouseMoveEvent(self, event):
        if self._start is not None:
            x, y = self._sheet(event.pos())
            sx, sy = self._start
            self.box = (min(sx, x), min(sy, y), max(sx, x), max(sy, y))
            self.update()

    def mouseReleaseEvent(self, _event):
        self._start = None
        if self.box and (self.box[2] - self.box[0] < 8
                         or self.box[3] - self.box[1] < 8):
            self.box = None
        self.update()


class OverlayDialog(QDialog):
    def __init__(self, window, path=None):
        super().__init__(window)
        self.window_ = window
        self.facts = None
        self.setModal(False)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle(language.tr("Compare with drawing"))
        self.resize(1180, 680)
        layout = QVBoxLayout(self)
        bar = QHBoxLayout()
        open_btn = QPushButton(language.tr("Open drawing…"))
        self.view_combo = QComboBox()
        self.view_combo.addItems(VIEWS)
        self.section = QCheckBox(language.tr("Section, cut at"))
        self.axis = QComboBox()
        self.axis.addItems(["x", "y", "z"])
        self.at = QDoubleSpinBox()
        self.at.setRange(-1e6, 1e6)
        self.at.setDecimals(3)
        self.hidden = QCheckBox(language.tr("Hidden edges"))
        self.hidden.setChecked(True)
        self.selection = QCheckBox(language.tr("Selected parts only"))
        run = QPushButton(language.tr("Compare"))
        run.setDefault(True)
        save = QPushButton(language.tr("Save picture…"))
        bar.addWidget(open_btn)
        bar.addWidget(QLabel(language.tr("View")))
        bar.addWidget(self.view_combo)
        bar.addWidget(self.section)
        bar.addWidget(self.axis)
        bar.addWidget(QLabel("="))
        bar.addWidget(self.at)
        bar.addWidget(self.hidden)
        bar.addWidget(self.selection)
        bar.addStretch(1)
        bar.addWidget(run)
        bar.addWidget(save)
        layout.addLayout(bar)
        panes = QHBoxLayout()
        self.sheet = SheetView()
        self.result = QLabel(language.tr(
            "Green: the model and the drawing agree.\n"
            "Red: a line only the model has.\n"
            "Orange: a line only the drawing has."))
        self.result.setAlignment(Qt.AlignCenter)
        scroll = QScrollArea()
        scroll.setWidget(self.result)
        scroll.setWidgetResizable(True)
        panes.addWidget(self.sheet, 1)
        panes.addWidget(scroll, 1)
        layout.addLayout(panes, 1)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self._picture = None
        open_btn.clicked.connect(self.choose)
        run.clicked.connect(self.compare)
        save.clicked.connect(self.save)
        if path:
            self.load(path)

    # ------------------------------------------------------------ actions
    def choose(self):
        settings = QSettings(*_SETTINGS)
        start = str(settings.value("overlay/folder", ""))
        path, _f = QFileDialog.getOpenFileName(
            self, language.tr("Open drawing"), start,
            language.tr("Pictures (*.png *.jpg *.jpeg *.webp *.bmp *.tif)"))
        if path:
            settings.setValue("overlay/folder", os.path.dirname(path))
            self.load(path)

    def load(self, path):
        image = QImage(path)
        if image.isNull():
            self.summary.setText(language.tr(
                "That picture cannot be read."))
            return
        self.sheet.set_image(image)
        self.summary.setText(language.tr(
            "Drag a box round the part in one view, choose the view, "
            "then Compare."))

    def compare(self):
        try:
            self._compare()
        except drawing_overlay.OverlayError as exc:
            self.summary.setText(language.tr(str(exc)))
        except Exception as exc:              # never out of a Qt slot
            self.summary.setText(str(exc))

    def _compare(self):
        if self.sheet.image.isNull():
            raise drawing_overlay.OverlayError(
                "Open the drawing's picture first.")
        if not self.sheet.box:
            raise drawing_overlay.OverlayError(
                "Drag a box round the part in one view first.")
        win = self.window_
        nodes = None
        if self.selection.isChecked():
            nodes = win.builder.active_tree().selected_nodes() or None
        tris = drawing_overlay.model_tris(win, nodes)
        cut = ({"axis": self.axis.currentText(), "at": self.at.value()}
               if self.section.isChecked() else None)
        picture, facts = drawing_overlay.compare(
            self.sheet.image, tris, self.view_combo.currentText(),
            self.sheet.box, cut=cut, hidden=self.hidden.isChecked(),
            unit=win.model.unit)
        self.facts, self._picture = facts, picture
        self.sheet.set_box(facts["box"])
        self.result.setPixmap(QPixmap.fromImage(picture))
        text = (language.tr("The view matches the model.")
                if facts["match"] else
                language.tr("The view does NOT match the model."))
        text += " " + language.tr(
            "Model lines the drawing lacks: {a} %. Drawing lines the "
            "model lacks: {b} %.").format(a=facts["model_only_percent"],
                                          b=facts["drawing_only_percent"])
        if facts["differences"]:
            d = facts["differences"][0]
            text += " " + language.tr(
                "Largest difference near {u} = {x}, {v} = {y}.").format(
                u=facts["axes"]["u"], x=d["at"][0],
                v=facts["axes"]["v"], y=d["at"][1])
        self.summary.setText(text)

    def save(self):
        if self._picture is None:
            return
        path, _f = QFileDialog.getSaveFileName(
            self, language.tr("Save picture"), "comparison.png",
            "PNG (*.png)")
        if path:
            self._picture.save(path)


def open_window(window, path=None):
    dialog = OverlayDialog(window, path)
    dialog.show()
    return dialog
