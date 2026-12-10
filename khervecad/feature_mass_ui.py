# KherveCAD — a parametric CAD GUI on OpenSCAD.
# Copyright (C) 2026 the KherveCAD authors. GPL-3.0-or-later; see LICENSE.
"""Analyse ▸ Mass by Feature: the window over feature_mass.

A table — feature, adds / removes, volume, mass, share of the part —
largest effect first. A click on a row selects that feature in the tree
(so it lights up in the 3D view); rows heavier than the typed tolerance
are marked, since a misread size on one of those is what loses a mass.
"""

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QBrush, QColor
from PyQt5.QtWidgets import (QAbstractItemView, QDialog, QDoubleSpinBox,
                             QFormLayout, QHBoxLayout, QHeaderView, QLabel,
                             QPushButton, QTableWidget, QTableWidgetItem,
                             QVBoxLayout)

from . import feature_mass, language

_ADDS, _REMOVES = QColor("#2e8b57"), QColor("#c0392b")


class FeatureMassDialog(QDialog):
    def __init__(self, window, nodes=None):
        super().__init__(window)
        self.window_ = window
        self.nodes = list(nodes) if nodes else None
        self.rows = []
        self.setModal(False)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle(language.tr("Mass by feature"))
        self.resize(620, 460)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.density = QDoubleSpinBox()
        self.density.setRange(0.0, 30000.0)
        self.density.setDecimals(0)
        self.density.setSuffix(" kg/m³")
        self.density.setSpecialValueText(language.tr("volume only"))
        self.density.setValue(feature_mass.density_of(window) or 0.0)
        self.density.setKeyboardTracking(False)
        self.tolerance = QDoubleSpinBox()
        self.tolerance.setRange(0.0, 100000.0)
        self.tolerance.setDecimals(3)
        self.tolerance.setSuffix(" g")
        self.tolerance.setSpecialValueText(language.tr("none"))
        self.tolerance.setKeyboardTracking(False)
        form.addRow(language.tr("Density"), self.density)
        form.addRow(language.tr("Mark features heavier than"),
                    self.tolerance)
        layout.addLayout(form)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels([
            language.tr("Feature"), language.tr("Effect"),
            language.tr("Volume (mm³)"), language.tr("Mass (g)"),
            language.tr("% of part")])
        self.table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.Stretch)
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        layout.addWidget(self.table, 1)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        buttons = QHBoxLayout()
        again = QPushButton(language.tr("Measure again"))
        close = QPushButton(language.tr("Close"))
        buttons.addWidget(again)
        buttons.addStretch(1)
        buttons.addWidget(close)
        layout.addLayout(buttons)
        again.clicked.connect(self.refresh)
        close.clicked.connect(self.close)
        self.density.valueChanged.connect(self.refresh)
        self.tolerance.valueChanged.connect(self.refresh)
        self.table.itemSelectionChanged.connect(self._picked)
        self.refresh()

    def refresh(self, *_):
        try:
            out = feature_mass.report(
                self.window_, self.nodes,
                density=self.density.value() or None,
                tolerance_g=self.tolerance.value() or None)
        except Exception as exc:            # never out of a Qt slot
            self.summary.setText(str(exc))
            return
        self.rows = out["features"]
        risky = set(out.get("check_first", []))
        self.table.blockSignals(True)
        self.table.setRowCount(len(self.rows))
        for r, row in enumerate(self.rows):
            adds = row["effect"] == "adds"
            cells = ["    " * max(0, row["depth"] - 1) + row["feature"],
                     language.tr("adds") if adds
                     else language.tr("removes"),
                     f"{row['volume_mm3']:,.1f}",
                     f"{row['mass_g']:,.3f}" if "mass_g" in row else "—",
                     f"{row['percent']:.2f}"]
            for c, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if c:
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                if c == 1:
                    item.setForeground(QBrush(_ADDS if adds else _REMOVES))
                if row["feature"] in risky:
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
                self.table.setItem(r, c, item)
        self.table.blockSignals(False)
        text = language.tr("Part: {volume} mm³").format(
            volume=f"{out['total_volume_mm3']:,.1f}")
        if "total_mass_g" in out:
            text += " · " + f"{out['total_mass_g']:,.3f} g"
        if risky:
            text += " — " + language.tr(
                "{n} feature(s) in bold each weigh more than the "
                "tolerance: check them against the drawing first."
            ).format(n=len(risky))
        if out.get("warning"):
            text += "\n" + language.tr(out["warning"])
        self.summary.setText(text)

    def _picked(self):
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return
        try:
            wanted = self.rows[rows[0].row()]["node_id"]
            node = next((n for n in self.window_.model.root.walk()
                         if n.id == wanted), None)
            if node is not None:
                self.window_.builder.active_tree().select_nodes([node])
        except Exception:
            pass


def open_window(window, nodes=None):
    if nodes is None:
        nodes = window.builder.active_tree().selected_nodes() or None
    if not feature_mass.scope_nodes(window, nodes):
        message = language.tr(
            "Nothing to analyse — select a part, or build one.")
        window.statusBar().showMessage(message, 4000)
        window.view3d.flash(message)
        return None
    dialog = FeatureMassDialog(window, nodes)
    dialog.show()
    return dialog
