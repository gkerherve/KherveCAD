# KherveCAD - easy CAD GUI on the OpenSCAD engine.
# Copyright (C) 2026 Gwilherm Kerherve. GPL-3.0-or-later; see LICENSE.
"""The left panel and the right task pane laid out like SolidWorks
(2026-12-13, the user: "do the six").

Left, in SolidWorks' order: the part's feature history (FeatureManager)
first and full height, Main (the assembly), Properties
(PropertyManager — it took the lower half under the tree), Configurations
(ConfigurationManager), Display (the Collections, its DisplayManager),
then Variables and Code, hidden until asked for. The file explorer (the
Work tree) moves to a strip of icons at the window's right edge, like
SolidWorks' Task Pane: File Explorer, Design Library, Appearances."""

from PyQt5.QtCore import QSize, Qt
from PyQt5.QtWidgets import (QDockWidget, QToolBar, QToolButton,
                             QWidget)

from . import language

#: the property each panel page carries for its tab icon (icons_cad)
KEY = "kc_tab_key"


def apply(win):
    """Rebuild the left panel's tabs and add the right task pane."""
    b = win.builder
    from . import configurations
    win._config_page = configurations.page(win)
    pages = [
        (b.object_tab, "tab_object", "Part",
         "The part's feature history, in the order it was built "
         "(SolidWorks' FeatureManager)"),
        (b._main_page, "tab_main", "Main",
         "The assembly: every part in the document"),
        (win.properties, "tab_properties", "Properties",
         "The selected item's sizes and settings "
         "(SolidWorks' PropertyManager)"),
        (win._config_page, "tab_configurations", "Configurations",
         "Named sets of the document's variable values "
         "(SolidWorks' ConfigurationManager)"),
        (b.collections, "tab_collections", "Display",
         "Show, hide or lock sets of parts together "
         "(SolidWorks' DisplayManager)"),
        (b.variables, "tab_variables", "Variables",
         "Document and per-Object variables"),
        (b._code_page, "tab_code", "Code",
         "The OpenSCAD program, editable"),
    ]
    current = b.currentWidget()
    b.blockSignals(True)
    while b.count():
        b.removeTab(0)
    for page, key, label, tip in pages:
        page.setProperty(KEY, key)
        b.setTabToolTip(b.addTab(page, language.tr(label)),
                        language.tr(tip))
    b.blockSignals(False)
    win._side_panel = True
    from . import browser_tabs
    browser_tabs.apply(b)
    if current is not None and b.indexOf(current) >= 0:
        b.setCurrentWidget(current)
    _task_pane(win)


def show_properties(win):
    """Bring the Properties tab forward (a double-click on a row)."""
    win.builder.setCurrentWidget(win.properties)


# ----------------------------------------------------------- task pane
def _task_pane(win):
    """A thin strip of icons at the right edge; each opens its page in a
    dock beside it (one at a time), as SolidWorks' Task Pane does."""
    from . import icons
    dock = QDockWidget(language.tr("File Explorer"), win)
    dock.setObjectName("task_pane_dock")
    dock.setAllowedAreas(Qt.RightDockWidgetArea)
    dock.setFeatures(QDockWidget.DockWidgetClosable)
    dock.setWidget(win.builder.worktree)
    win.addDockWidget(Qt.RightDockWidgetArea, dock)
    dock.hide()
    bar = QToolBar(language.tr("Task Pane"), win)
    bar.setObjectName("task_pane")
    bar.setOrientation(Qt.Vertical)
    bar.setMovable(False)
    bar.setIconSize(QSize(22, 22))
    win.addToolBar(Qt.RightToolBarArea, bar)

    def files():
        dock.setVisible(not dock.isVisible())

    def library():
        win.open_library()

    def looks():
        """The selection's colour and material (the tree's Color…)."""
        tree = win.builder.active_tree()
        nodes = tree.selected_nodes()
        if not nodes:
            win.statusBar().showMessage(language.tr(
                "Appearances: select a part first, then click here."),
                6000)
            return
        tree._pick_color(nodes)

    for glyph, text, slot in (
            ("mdi.folder-open-outline", "File Explorer", files),
            ("mdi.bookshelf", "Design Library", library),
            ("mdi.palette-outline", "Appearances", looks)):
        act = bar.addAction(icons.icon(glyph, "#2f5f99"),
                            language.tr(text))
        act.setToolTip(language.tr(text))
        act.triggered.connect(lambda _=False, f=slot: f())
    win._task_pane = bar
    win._task_dock = dock
