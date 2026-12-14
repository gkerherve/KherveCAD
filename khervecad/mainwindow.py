"""MainWindow shell: panels, toolbars, menus, selection sync.

Layout (the classic 3D-builder arrangement):

- left column — the object builder: Objects tree / Code tabs on top,
  the Properties panel below;
- right column — the 2D sketch view on top, the 3D preview below;
- vertical toolbar — shape tools (select, line, rectangle, circle,
  polygon, text) and 3D primitives (cube, sphere, cylinder);
- horizontal toolbar — file ops, the operations that wrap selected
  objects (linear/rotate extrude, transforms, booleans) and grid
  controls.

Copyright (C) 2026 Gwilherm Kerherve

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.
"""

import sys
from pathlib import Path

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QKeySequence
from PyQt5.QtWidgets import (QAction, QActionGroup, QApplication,
                             QDockWidget, QFileDialog, QLabel,
                             QMainWindow, QMessageBox, QSplitter)

from . import APP_NAME, SHORT_NAME, __version__, document, icons, language, mesh, units
from .engine import ScadEngine, set_openscad_path
from .model import NODE_TYPES, DocumentModel
from .properties import PropertiesPanel
from .style import THEMES, apply_style, current_theme
from .treepanel import BuilderPanel
from .toolbars import build_options_bar, build_tool_bar
from .view2d import PLANES, SketchScene, SketchView
from .view3d import View3D

class MainWindow(QMainWindow):
    #: every open window, so a second instance isn't garbage-collected.
    _windows = []

    def __init__(self):
        super().__init__()
        self.setWindowIcon(icons.app_icon())
        self.resize(1400, 900)
        self.setAcceptDrops(True)             # drop .kcad/.scad/.stl to open

        self.model = DocumentModel()
        self.engine = ScadEngine(self)
        # exact part meshes survive the session: a document reopened is
        # shown exact at once instead of re-rendered part by part
        from PyQt5.QtCore import QStandardPaths as _QStandardPaths
        _cache_root = _QStandardPaths.writableLocation(
            _QStandardPaths.CacheLocation)
        if _cache_root:
            self.engine.cache_dir = str(Path(_cache_root) / "exact_parts")
            self.engine.prune_cache()
        self._path = None
        self._dirty = False
        self._syncing = False
        self._fitted = False
        # exploded view (explode.py): a display, remembered between runs
        from PyQt5.QtCore import QSettings as _QSettings
        from . import explode as _explode
        _saved = _QSettings("Kherve", "KherveCAD")
        _mode = str(_saved.value("explode/mode", _explode.DEFAULT_MODE))
        try:
            _amount = float(_saved.value("explode/amount",
                                         _explode.DEFAULT_AMOUNT))
        except (TypeError, ValueError):
            _amount = _explode.DEFAULT_AMOUNT
        self._explode = dict(
            on=False, amount=_amount,
            mode=_mode if _mode in _explode.MODES else _explode.DEFAULT_MODE)

        # ---- panels
        self.builder = BuilderPanel(self.model)
        self.properties = PropertiesPanel(self.model)
        self.scene = SketchScene(self.model)
        self.view2d = SketchView(self.scene)
        self.view3d = View3D()
        from . import sketch_dims3d       # sketch dimensions in 3D too
        from . import cut_ghost, plane_pick
        self.view3d.overlay_painters = [
            lambda painter, project: cut_ghost.paint(self, painter,
                                                     project),
            lambda painter, project: __import__(
                "khervecad.cut_feature", fromlist=["x"]).paint_chosen_face(
                    self, painter, project),
            lambda painter, project: sketch_dims3d.paint(self, painter,
                                                         project),
            # an extrude's depth, a revolve's angle (feature_dims)
            lambda painter, project: __import__(
                "khervecad.feature_dims", fromlist=["paint"]).paint(
                    self, painter, project),
            lambda painter, project: plane_pick.paint(self, painter,
                                                      project),
            # Wireframe (3D toolbar): every sketch as its lines
            lambda painter, project: __import__(
                "khervecad.wireframe", fromlist=["paint"]).paint(
                    self, painter, project)]
        from . import free_sketch3d       # unused sketches as lines
        free_sketch3d.install(self)
        from . import dim_link, feature_dims
        self.view3d.click_hooks = [
            lambda pos: plane_pick.press(self, pos),
            lambda pos: dim_link.press(self, pos),     # link while typing
            lambda pos: sketch_dims3d.press(self, pos),
            lambda pos: feature_dims.press(self, pos)]
        self.view3d.outside_hook = lambda pos: dim_link.outside(self, pos)
        self.view3d.double_click_hook = \
            lambda pos: feature_dims.double_click(self, pos)
        self.view3d.move_hooks = [
            lambda pos: plane_pick.move(self, pos),
            lambda pos: sketch_dims3d.move(self, pos),
            lambda pos: feature_dims.move(self, pos)]
        self.view3d.release_hooks = [
            lambda pos: plane_pick.release(self, pos),
            lambda pos: dim_link.release(self, pos),
            lambda pos: sketch_dims3d.release(self, pos),
            lambda pos: feature_dims.release(self, pos)]

        left = QSplitter(Qt.Vertical)
        left.addWidget(self.builder)
        left.addWidget(self.properties)
        # give the Properties panel roughly the same height as the tree
        # (it holds a tall form + point tables), and let both grow
        left.setStretchFactor(0, 1)
        left.setStretchFactor(1, 1)
        left.setSizes([380, 470])

        right = QSplitter(Qt.Vertical)
        right.addWidget(self.view2d)
        right.addWidget(self.view3d)
        # give the 3D preview the larger share of the right column
        right.setStretchFactor(0, 2)
        right.setStretchFactor(1, 3)
        right.setSizes([360, 500])

        split = QSplitter(Qt.Horizontal)
        split.addWidget(left)
        split.addWidget(right)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        # a wider left column so property fields (often expressions like
        # "seat_w - inset - leg_t") are readable
        split.setSizes([250, 1150])
        self.setCentralWidget(split)
        self._left_column = left              # folded away by Vibe Model
        # zoom / pan / focus buttons floating on both views
        from . import viewnav
        viewnav.attach_2d(self.view2d)
        viewnav.attach_3d(self.view3d)

        # ---- wiring
        self.builder.tree.selection_changed.connect(self._tree_selected)
        self.builder.object_tab.tree.selection_changed.connect(
            self._tree_selected)
        # the Object tab isolates both viewers to the active Object
        # a face sketch (face_sketch.py) isolates the sketch to its
        # Group, drawn in the Group's own frame; else the Object tab's
        from . import face_sketch as _fs
        from . import sketch_dims3d as _sd3
        self.scene.assembly_mode = lambda: _sd3.assembly_mode(self)
        self.scene.isolation_resolver = lambda: _fs.current(self) or \
            self.builder.isolated_component()
        from . import sketch_focus as _sf   # which sketch is on show
        self.scene.sketch_focus = lambda: _sf.current(self)
        self.builder.active_component_changed.connect(
            lambda _n: self._isolation_changed())
        self.builder.currentChanged.connect(
            lambda _i: self._isolation_changed())
        self.builder.tree.pick_anchor.connect(self._start_anchor_pick)
        self.builder.code.show_in_model.connect(self._code_line_picked)
        self.builder.object_tab.tree.pick_anchor.connect(
            self._start_anchor_pick)
        self.builder.tree.snap_objects.connect(self._start_snap)
        self.builder.tree.plane_picked.connect(self._set_plane)
        self.builder.object_tab.tree.plane_picked.connect(self._set_plane)
        self.builder.object_tab.tree.snap_objects.connect(
            self._start_snap)
        self.scene.selection_changed.connect(self._scene_selected)
        self.scene.node_created.connect(self._node_created)
        self.scene.plane_changed.connect(self._on_plane_auto_changed)
        self.properties.point_selected.connect(
            self.scene.set_point_highlight)
        self.view2d.cursor_moved.connect(self._cursor_moved)
        self.view2d.zoom_changed.connect(
            lambda ppm: self._zoom_label.setText(
                f"1 {self._unit()} = {ppm:.2f} px"))
        self.scene.status.connect(
            lambda text: self.statusBar().showMessage(text, 6000))
        self.scene.measure_changed.connect(
            lambda text: self._measure_label.setText(text))
        self.view2d.clipboard_op.connect(
            lambda op: self._tree_command(op))
        self.view2d.step_object.connect(
            lambda step: self._tree_command("step", step))
        self.model.structure_changed.connect(self._model_edited)
        self.model.structure_changed.connect(self._view_after_delete)
        # undo / redo rebuilt the tree: a region pick or the Boss / Cut
        # bar holding the old one lets go (stop_tool.restored)
        self.model.restored.connect(self._after_restore)
        self._edit_session = None          # meshedit_ui.EditSession, if open
        self.view3d.tab_pressed.connect(lambda: self.set_edit_mode(None))
        self.model.node_changed.connect(self._note_sketch_edit)
        from . import stop_tool
        stop_tool.install_escape(self)
        from . import view3d_menu
        self.view3d.context_requested.connect(
            lambda pos: view3d_menu.context_menu(self, pos))
        self.view3d.empty_clicked.connect(
            lambda: stop_tool.unselect(self))
        self.model.node_changed.connect(lambda _n: self._model_edited())
        self.model.references_changed.connect(self._model_edited)
        self.model.drawing_changed.connect(self._drawing_edited)
        self.model.unit_changed.connect(self._unit_changed)
        self.model.scale_changed.connect(self._scale_changed)
        self.model.mate_released.connect(
            lambda n: self.statusBar().showMessage(
                language.tr(
                    "{name} detached — its position is now yours to "
                    "set (the mate would have overwritten it).")
                .format(name=n.name), 5000))
        self.view3d.lighting_bar.refresh_requested.connect(
            self.force_refresh)
        self.engine.mesh_ready.connect(self._engine_mesh)
        self.engine.part_ready.connect(self._part_mesh_ready)
        self.engine.render_failed.connect(self._engine_failed)
        self.engine.busy_changed.connect(self._engine_busy)

        self._build_chat_dock()
        from . import customizer_panel
        customizer_panel.attach(self)
        self._build_tool_bar()
        self._build_options_bar()
        self._build_menus()
        self._build_status_bar()
        from . import massbar, refgeom_ui
        refgeom_ui.install(self)          # planes / axes / points in 3D
        massbar.install(self)             # mass of the selection, live
        self._status_bar_one_font()
        # help you can see while using the menus (macOS menus never show
        # tooltips) and a clear word when an operation needs a selection
        from . import toolguide
        toolguide.install(self)
        # Fusion / SolidWorks look (View ▸ Interface Style): toolbars,
        # menus, windows — after the menus and their hover help exist
        # the left panel and the right task pane in SolidWorks' order
        from . import side_panel
        side_panel.apply(self)
        from . import menu_extras          # SolidWorks' File / Edit extras
        menu_extras.install(self)
        from . import toolbar_style
        if toolbar_style.saved() != toolbar_style.CLASSIC:
            toolbar_style.apply(self, remember=False)
        # start on the Object tab's explorer of every assembly and Object
        self.builder.show_overview()
        self._update_title()
        self._refresh_preview()
        # an installed build looks for a new release once a day
        self.updater.schedule_startup_check()

    def _build_chat_dock(self):
        from .chat import ChatPanel
        self.chat = ChatPanel(self)
        self._chat_dock = QDockWidget("Assistant", self)
        self._chat_dock.setObjectName("chat_dock")
        self._chat_dock.setWidget(self.chat)
        self.addDockWidget(Qt.RightDockWidgetArea, self._chat_dock)
        # Hidden by default: the ChatBox needs the user's own API key,
        # so it stays folded away until they ask for it (AI > ChatBox,
        # Ctrl+/).
        self._chat_dock.hide()

    # ------------------------------------------------------------ chrome
    def _build_tool_bar(self):
        self._tools_bar = build_tool_bar(self)

    def _build_options_bar(self):
        self._options_bar = build_options_bar(self)

    def _build_menus(self):
        m = self.menuBar()

        file_menu = m.addMenu(self.tr("&File"))
        file_menu.addAction(self.tr("&New"), self.new_dialog, "Ctrl+N")
        file_menu.addAction(self.tr("New &Window"), self.new_window,
                            "Ctrl+Shift+N")
        file_menu.addAction(self.tr("&Open..."), self.open_file, "Ctrl+O")
        self.recent_menu = file_menu.addMenu(self.tr("Open &Recent"))
        self.recent_menu.aboutToShow.connect(self._rebuild_recent_menu)
        self._rebuild_recent_menu()
        file_menu.addAction(self.tr("&Save"), self.save_file, "Ctrl+S")
        file_menu.addAction(self.tr("Save &As..."), self.save_file_as,
                            "Ctrl+Shift+S")
        file_menu.addAction(icons.icon("mdi.folder-eye-outline"),
                            self.tr("Show in File E&xplorer"),
                            self._show_in_explorer)
        file_menu.addSeparator()
        file_menu.addAction(self.tr("&Import OpenSCAD..."), self.import_scad,
                            "Ctrl+I")
        file_menu.addAction(self.tr("Import &Mesh (STL/OBJ/OFF/3MF)..."),
                            self.import_stl, "Ctrl+Shift+I")
        from . import cadexchange_ui
        file_menu.addAction(icons.icon("mdi.cube-scan"),
                            self.tr("Import &CAD File (STEP/IGES/Rhino)..."),
                            lambda: cadexchange_ui.import_cad_dialog(self))
        file_menu.addAction(icons.icon("mdi.svg"),
                            self.tr("Import 2D &Drawing (SVG/DXF)..."),
                            self.import_drawing)
        file_menu.addAction(icons.icon("mdi.image-filter-hdr"),
                            self.tr("Import &Height Map (surface)..."),
                            self.import_surface)
        # a TIFF stack (microscope, CT, ImageJ) as a solid (tiffstack.py)
        stack_act = file_menu.addAction(
            icons.icon("mdi.layers-triple-outline"),
            self.tr("Import Image &Stack (TIFF)..."),
            lambda: __import__("khervecad.tiffstack_ui", fromlist=["_"])
            .import_dialog(self))
        stack_act.setStatusTip(self.tr(
            "A multi-page TIFF (or a folder of slices) as a 3D block: what "
            "is brighter than a threshold becomes a solid."))
        from . import character_ui
        file_menu.addAction(icons.icon("mdi.human-handsup"),
                            self.tr("Import Animated C&haracter (GLB)..."),
                            lambda: character_ui.import_character_dialog(
                                self))
        file_menu.addSeparator()
        file_menu.addAction(self.tr("Export Open&SCAD..."), self.export_scad,
                            "Ctrl+E")
        file_menu.addAction(self.tr("Export S&TL..."), self.export_stl,
                            "Ctrl+Shift+E")
        file_menu.addAction(icons.icon("mdi.cube-send"),
                            self.tr("Export for &Other CAD (STEP/IGES/"
                                    "Rhino)..."),
                            lambda: cadexchange_ui.export_cad_dialog(self),
                            "Ctrl+Alt+S")
        file_menu.addAction(icons.icon("mdi.cube-send"),
                            self.tr("Export for &SolidWorks (STEP AP242)..."),
                            lambda: cadexchange_ui.export_solidworks_dialog(
                                self))
        file_menu.addAction(icons.icon("mdi.human-handsup"),
                            self.tr("Export Animated Character (GLB)..."),
                            lambda: character_ui.export_character_dialog(
                                self))
        file_menu.addAction(icons.icon("mdi.run"),
                            self.tr("&Pose Character..."),
                            lambda: character_ui.pose_character_dialog(self))
        from .pngexport import open_dialog as export_png_dialog
        file_menu.addAction(icons.icon("mdi.image-outline"),
                            self.tr("Export PN&G..."),
                            lambda: export_png_dialog(self),
                            "Ctrl+Alt+E")
        from . import movie
        file_menu.addAction(icons.icon("mdi.movie-open-outline"),
                            self.tr("Export Turntable &Movie..."),
                            lambda: movie.open_dialog(self))
        from . import photoreal_ui
        file_menu.addAction(icons.icon("mdi.camera-iris"),
                            self.tr("Render P&hoto (Blender)..."),
                            lambda: photoreal_ui.open_dialog(self))
        file_menu.addAction(icons.icon("mdi.drawing-box"),
                            self.tr("&Blueprint (2D Drawing)..."),
                            self.open_blueprint, "Ctrl+Shift+D")
        file_menu.addAction(icons.icon("mdi.format-list-numbered"),
                            self.tr("Bill of &Materials..."),
                            self.open_bom, "Ctrl+Alt+B")
        file_menu.addAction(icons.icon("mdi.pipe"),
                            self.tr("P&&&ID (Process Diagram)..."),
                            self.open_pid, "Ctrl+Alt+I")
        from . import make2d
        file_menu.addAction(icons.icon("mdi.vector-square"),
                            self.tr("&Make 2D Drawing of This View..."),
                            lambda: make2d.open_dialog(self))
        file_menu.addSeparator()
        file_menu.addAction(icons.icon("mdi.cloud-upload-outline"),
                            self.tr("&Publish to Printables..."),
                            self.publish_to_printables,
                            "Ctrl+Shift+P")

        file_menu.addSeparator()
        # Qt moves an action called "Exit" into the macOS application
        # menu unless told otherwise, so File had no way out on a Mac.
        # There the app menu's own Quit owns Cmd+Q; claiming it twice
        # would make Qt fire neither.
        exit_act = file_menu.addAction(
            self.tr("E&xit"), self.close,
            "" if sys.platform == "darwin" else "Ctrl+Q")
        exit_act.setMenuRole(QAction.NoRole)

        edit_menu = m.addMenu(self.tr("&Edit"))
        undo_act = self.model.undo_stack.createUndoAction(
            self, self.tr("&Undo"))
        undo_act.setIcon(icons.icon("mdi.undo"))
        undo_act.setShortcut("Ctrl+Z")
        edit_menu.addAction(undo_act)
        redo_act = self.model.undo_stack.createRedoAction(
            self, self.tr("&Redo"))
        redo_act.setIcon(icons.icon("mdi.redo"))
        redo_act.setShortcuts(["Ctrl+Y", "Ctrl+Shift+Z"])
        edit_menu.addAction(redo_act)
        edit_menu.addSeparator()
        edit_menu.addAction(icons.icon("mdi.content-cut"),
                            self.tr("Cu&t") + "\tCtrl+X",
                            lambda: self._tree_command("cut"))
        edit_menu.addAction(icons.icon("mdi.content-copy"),
                            self.tr("&Copy") + "\tCtrl+C",
                            lambda: self._tree_command("copy"))
        edit_menu.addAction(icons.icon("mdi.content-paste"),
                            self.tr("&Paste") + "\tCtrl+V",
                            lambda: self._tree_command("paste"))
        edit_menu.addSeparator()
        edit_menu.addAction(self.tr("Move &Up") + "\tCtrl+Up",
                            lambda: self._tree_command("shift", -1))
        edit_menu.addAction(self.tr("Move Dow&n") + "\tCtrl+Down",
                            lambda: self._tree_command("shift", 1))
        edit_menu.addSeparator()
        edit_menu.addAction(self.tr("&Delete"), self._delete_selection,
                            "Delete")
        edit_menu.addAction(self.tr("D&uplicate"),
                            self._duplicate_selection, "Ctrl+D")
        edit_menu.addSeparator()
        edit_menu.addAction(self.tr("&Group"), lambda: self._apply_operation(
            "union"), "Ctrl+G")
        edit_menu.addAction(self.tr("&Ungroup"), self._ungroup_selection,
                            "Ctrl+Shift+G")
        edit_menu.addSeparator()
        # every preference in one window, as SolidWorks' Tools ▸ Options
        from . import options_dialog
        options_dialog.load()
        edit_menu.addAction(options_dialog.action(self))
        options_dialog.add_mac_settings(self, file_menu)
        edit_menu.addAction(self.tr("Document &Units..."), self.choose_unit)
        from . import configurations
        conf_act = edit_menu.addAction(
            self.tr("&Configurations..."),
            lambda: configurations.open_window(self))
        conf_act.setData("configurations")
        from . import tooltips as _tips
        _tips.apply(conf_act, "configurations")
        # the Main tab's $fn row, as a menu item: the Fusion / SolidWorks
        # browser hides that row (2026-10-19, the user: not a browser
        # thing), the setting itself still matters
        edit_menu.addAction(self.tr("Common Se&gments ($fn)..."),
                            self.choose_segments)
        edit_menu.addAction(self.tr("Document &Scale (1 : N)..."),
                            self.choose_scale)
        edit_menu.addAction(self.tr("&Locate OpenSCAD..."),
                            self._locate_openscad)
        edit_menu.addSeparator()
        self._build_language_menu(edit_menu)

        insert_menu = m.addMenu(self.tr("&Insert"))
        insert_menu.addAction(icons.icon("mdi.package-variant-closed"),
                              self.tr("New &Part"), self._new_object,
                              "Ctrl+Alt+N")
        insert_menu.addSeparator()
        insert_menu.addAction(icons.icon("mdi.toy-brick-outline"),
                              self.tr("&Part Library..."), self.open_library,
                              "Ctrl+L")
        insert_menu.addSeparator()
        # every toolbar tool, grouped the way the toolbars group them
        from .toolbars import build_insert_menu
        build_insert_menu(self, insert_menu)

        # what works on the selection rather than adding something
        tools_menu = m.addMenu(self.tr("&Tools"))
        from .toolbars import build_tools_menu
        build_tools_menu(self, tools_menu)

        self._library_menu = self._build_library_menu(m)

        view_menu = m.addMenu(self.tr("&View"))
        customizer_act = self._customizer_dock.toggleViewAction()
        customizer_act.setIcon(icons.icon("mdi.tune-variant"))
        customizer_act.setText(self.tr("&Customizer (sliders)"))
        view_menu.addAction(customizer_act)
        from . import animate
        view_menu.addAction(icons.icon("mdi.play-circle-outline"),
                            self.tr("&Animate ($t)..."),
                            lambda: animate.open_panel(self))
        view_menu.addAction(self._grid_act)
        view_menu.addAction(self._snap_act)
        view_menu.addAction(self._vibe_act)
        from PyQt5.QtCore import QSettings
        # automatic sizes are OFF unless asked for (2026-10-28, the
        # user: only the Smart Dimensions are needed); a new key, so an
        # old "on" does not bring them back
        show_dims = QSettings("Kherve", "KherveCAD").value(
            "show_auto_dims", False, type=bool)
        self.scene.show_dims = show_dims
        self._dims_act = QAction(icons.icon("mdi.ruler-square"),
                                 self.tr("Show Dimensions"), self)
        self._dims_act.setCheckable(True)
        self._dims_act.setChecked(show_dims)
        self._dims_act.setToolTip(self.tr(
            "Show the sizes of every shape in the 2D view"))
        self._dims_act.toggled.connect(self._set_show_dims)
        view_menu.addAction(self._dims_act)
        smart = QSettings("Kherve", "KherveCAD").value(
            "show_sketch_dims", True, type=bool)
        self.scene.show_sketch_dims = smart
        self._smart_dims_act = QAction(icons.icon("mdi.ruler"),
                                       self.tr("Show Smart Dimensions"), self)
        self._smart_dims_act.setCheckable(True)
        self._smart_dims_act.setChecked(smart)
        self._smart_dims_act.setToolTip(self.tr(
            "Show the sketch's Smart Dimensions in the 2D and 3D views"))
        self._smart_dims_act.toggled.connect(self._set_show_smart_dims)
        view_menu.addAction(self._smart_dims_act)
        from . import relation_marks
        view_menu.addAction(relation_marks.action(self))
        from . import hide_show
        view_menu.addAction(hide_show.construction_action(self))
        view_menu.addAction(self.tr("Clear &Dimensions"),
                            lambda: self._clear_said(
                                self.model.dimensions,
                                self.model.clear_dimensions,
                                self.tr("Dimensions cleared."),
                                self.tr("No dimensions to clear.")))
        view_menu.addAction(icons.icon("mdi.image-outline"),
                            self.tr("Add &Reference Image…"),
                            self._add_reference_image)
        view_menu.addAction(self.tr("Clear Reference &Images"),
                            lambda: self._clear_said(
                                self.model.reference_images,
                                self.model.clear_reference_images,
                                self.tr("Reference images removed."),
                                self.tr("No reference images to clear.")))
        view_menu.addSeparator()
        # Cmd + / Cmd - zoom the view you are working in, 3D or 2D
        # (2026-11-01, the user); Cmd = too, the + key unshifted
        zin = view_menu.addAction(self.tr("Zoom &In"),
                                  lambda: self._zoom(1.25))
        zin.setShortcuts([QKeySequence("Ctrl++"), QKeySequence("Ctrl+=")])
        zout = view_menu.addAction(self.tr("Zoom &Out"),
                                   lambda: self._zoom(1 / 1.25))
        zout.setShortcuts([QKeySequence("Ctrl+-")])
        view_menu.addAction(self.tr("&Reset 2D Zoom"), self.view2d.zoom_reset,
                            "Ctrl+0")
        view_menu.addAction(self.tr("Fit &Sketch"), self.view2d.fit_content,
                            "Ctrl+Shift+F")
        view_menu.addAction(self.tr("Zoom to Se&lection"),
                            self.view2d.zoom_selection)
        view_menu.addAction(self.tr("&Fit 3D View"), self.view3d.fit,
                            "Ctrl+F")
        views_menu = view_menu.addMenu(self.tr("3D &Camera"))
        for name in self.view3d.VIEWS:
            views_menu.addAction(
                self.tr(name),
                lambda _=False, n=name: self.view3d.set_view(n))
        from .view3d import PROJECTIONS
        proj_menu = view_menu.addMenu(self.tr("3D &Projection"))
        self._proj_group = QActionGroup(self)
        for name in PROJECTIONS:
            act = QAction(self.tr(name), self, checkable=True)
            act.setChecked(name == self.view3d.projection)
            act.triggered.connect(
                lambda _, n=name: self.set_projection(n))
            self._proj_group.addAction(act)
            proj_menu.addAction(act)
        view_menu.addSeparator()
        from .view3d import BACKGROUNDS, RENDER_STYLES
        style_menu = view_menu.addMenu(self.tr("3D &Render Style"))
        style_group = QActionGroup(self)
        for name in RENDER_STYLES:
            act = QAction(self.tr(name), self, checkable=True)
            act.setChecked(name == self.view3d.style)
            act.triggered.connect(
                lambda _, n=name: self.view3d.set_style(n))
            style_group.addAction(act)
            style_menu.addAction(act)
        bg_menu = view_menu.addMenu(self.tr("3D &Background"))
        bg_group = QActionGroup(self)
        # (kept by name: the 3D bar's glasses show them as swatches)
        self._bg_actions = {}
        from .hide_show import background_icon
        for name in BACKGROUNDS:
            act = QAction(self.tr(name), self, checkable=True)
            self._bg_actions[name] = act
            if BACKGROUNDS[name] is not None:
                act.setIcon(background_icon(BACKGROUNDS[name]))
            act.setChecked(name == self.view3d.background)
            # every entry explains itself — the interface styles add
            # their own (Fusion, SolidWorks) once used
            act.setStatusTip(self.tr(
                "Paint the 3D view's background in the {name} look"
            ).format(name=name))
            act.triggered.connect(
                lambda _, n=name: self.view3d.set_background(n))
            bg_group.addAction(act)
            bg_menu.addAction(act)
        # the model on a surface with a soft shadow (stage.py)
        self._stage_act = QAction(self.tr("3D &Surface and Shadow"), self,
                                  checkable=True)
        self._stage_act.setChecked(self.view3d.stage)
        self._stage_act.setStatusTip(self.tr(
            "Stand the model on a surface with a soft shadow from a "
            "light at the top left, instead of the ground grid"))
        self._stage_act.triggered.connect(self.view3d.set_stage)
        self.view3d.stage_toggled.connect(self._stage_act.setChecked)
        view_menu.addAction(self._stage_act)
        # Blender-style looks (shading.py): valleys darker, edges drawn
        self._cavity_act = QAction(self.tr("3D &Cavity Shading"), self,
                                   checkable=True)
        self._cavity_act.setChecked(self.view3d.cavity)
        self._cavity_act.setStatusTip(self.tr(
            "Darken valleys and lighten ridges so the shape reads at a "
            "glance"))
        self._cavity_act.triggered.connect(self.view3d.set_cavity)
        self._edges_act = QAction(self.tr("3D &Edge Lines"), self,
                                  checkable=True)
        self._edges_act.setChecked(self.view3d.edges)
        self._edges_act.setStatusTip(self.tr(
            "Draw the model's edges and outline as thin lines"))
        self._edges_act.triggered.connect(self.view3d.set_edges)
        self._smooth_act = QAction(self.tr("3D &Smooth Shading"), self,
                                   checkable=True)
        self._smooth_act.setChecked(self.view3d.smooth)
        self._smooth_act.setStatusTip(self.tr(
            "Shade curved surfaces smoothly (a normal per vertex) instead "
            "of showing their facets; edges sharper than 40° stay hard"))
        self._smooth_act.triggered.connect(self.view3d.set_smooth)
        self._overlay_act = QAction(
            self.tr("Compare to &Reference Image (overlay)"),
            self, checkable=True)
        self._overlay_act.setChecked(self.view3d.overlay)
        self._overlay_act.setStatusTip(self.tr(
            "Draw the reference pictures over the model as well as behind "
            "it: from the plane's square-on view (Front, Top, Right) the "
            "model's outline is checked against the photo"))
        self._overlay_act.triggered.connect(self._overlay_clicked)
        self._gl_act = QAction(self.tr("3D &Hardware Rendering (OpenGL)"),
                               self, checkable=True)
        self._gl_act.setChecked(self.view3d.hardware)
        self._gl_act.setStatusTip(self.tr(
            "Draw the model with OpenGL: exact occlusion at any size, "
            "anti-aliased. Off, the built-in painter draws it"))
        self._gl_act.triggered.connect(self.view3d.set_hardware)
        # a bar in the document's unit, true at the orbit centre
        self.view3d.unit = self.model.unit
        self.view3d.real_scale = self.model.real_scale
        self._scale_bar_act = QAction(self.tr("3D Scale &Bar"), self,
                                      checkable=True)
        self._scale_bar_act.setChecked(self.view3d.scale_bar)
        self._scale_bar_act.setStatusTip(self.tr(
            "Show a scale bar in the document's unit in the 3D view — "
            "true at the point the camera orbits (everywhere in "
            "orthographic)"))
        self._scale_bar_act.triggered.connect(self.view3d.set_scale_bar)
        self._axes_act = QAction(self.tr("3D &Axes (X Y Z)"), self,
                                 checkable=True)
        self._axes_act.setChecked(self.view3d.axes)
        self._axes_act.setStatusTip(self.tr(
            "Show the red X, green Y and blue Z axis lines at the origin "
            "of the 3D view"))
        self._axes_act.triggered.connect(self.view3d.set_axes)
        self._grid3d_act = QAction(self.tr("3D Ground &Grid"), self,
                                   checkable=True)
        self._grid3d_act.setChecked(self.view3d.grid)
        self._grid3d_act.setStatusTip(self.tr(
            "Draw the square ground grid under the model in the 3D view"))
        self._grid3d_act.triggered.connect(self.view3d.set_grid)
        self.view3d.look_toggled.connect(
            lambda key, on: {"cavity": self._cavity_act,
                             "edges": self._edges_act,
                             "smooth": self._smooth_act,
                             "overlay": self._overlay_act,
                             "scale_bar": self._scale_bar_act,
                             "grid": self._grid3d_act,
                             "axes": self._axes_act,
                             "hardware": self._gl_act}[key].setChecked(on))
        view_menu.addAction(self._cavity_act)
        view_menu.addAction(self._edges_act)
        view_menu.addAction(self._scale_bar_act)
        view_menu.addAction(self._grid3d_act)
        view_menu.addAction(self._axes_act)
        from . import sketch_mode as _sm     # off unless ticked
        view_menu.addAction(_sm.corner_action(self))
        view_menu.addAction(self._smooth_act)
        view_menu.addAction(self._overlay_act)
        view_menu.addAction(self._gl_act)
        from . import gumball
        self._gumball_act = QAction(icons.icon("mdi.axis-arrow"),
                                    self.tr("&Gumball (move / turn handles)"),
                                    self, checkable=True)
        self._gumball_act.setShortcut("Ctrl+Alt+G")
        self._gumball_act.toggled.connect(
            lambda on: gumball.toggle(self, on))
        view_menu.addAction(self._gumball_act)
        self._build_explode_menu(view_menu)
        self._build_cut_menu(view_menu)
        self._add_view_toggles()
        view_menu.addSeparator()
        from . import toolbar_style
        # Theme and Interface Style live in Tools ▸ Options (the user,
        # 2026-10-29, as SolidWorks keeps them): built off the menu bar,
        # so their actions still tick and the assistant still finds them
        from PyQt5.QtWidgets import QMenu
        self._ui_menu = QMenu(self)
        theme_menu = self._ui_menu.addMenu(self.tr("&Theme"))
        theme_group = QActionGroup(self)
        for name in THEMES:
            act = QAction(self.tr(name), self, checkable=True)
            act.setChecked(name == current_theme())
            act.triggered.connect(
                lambda _, n=name: (apply_style(QApplication.instance(),
                                               n),
                                   self.builder.refresh_theme(),
                                   toolbar_style.restyle(self)))
            theme_group.addAction(act)
            theme_menu.addAction(act)
        toolbar_style.build_menu(self, self._ui_menu)

        analyse_menu = m.addMenu(self.tr("A&nalyse"))
        from .analysis_dialog import open_analysis
        analyse_menu.addAction(
            icons.icon("mdi.scale-balance"), self.tr("&Mass properties..."),
            lambda: open_analysis(self, "mass"))
        analyse_menu.addAction(
            icons.icon("mdi.vector-square"),
            self.tr("&Section properties..."),
            lambda: open_analysis(self, "section"))
        from . import drawing_overlay_ui, feature_mass_ui
        analyse_menu.addAction(
            icons.icon("mdi.format-list-numbered"),
            self.tr("Mass by &feature..."),
            lambda: feature_mass_ui.open_window(self))
        analyse_menu.addAction(
            icons.icon("mdi.layers-search-outline"),
            self.tr("Compare with &drawing..."),
            lambda: drawing_overlay_ui.open_window(self))
        analyse_menu.addAction(
            icons.icon("mdi.printer-3d-nozzle-outline"),
            self.tr("Check for 3D &printing..."),
            lambda: open_analysis(self, "print"))
        analyse_menu.addAction(
            icons.icon("mdi.set-center"), self.tr("Check &interference..."),
            lambda: open_analysis(self, "interference"))
        from .engcheck_dialog import open_check
        analyse_menu.addAction(
            icons.icon("mdi.knife"), self.tr("Check &sharp edges..."),
            lambda: open_check(self, "sharp"))
        analyse_menu.addAction(
            icons.icon("mdi.ruler"), self.tr("Check &fits && tolerances..."),
            lambda: open_check(self, "fit"))
        analyse_menu.addAction(
            icons.icon("mdi.fire"), self.tr("Check &welds..."),
            lambda: open_check(self, "weld"))
        from . import heatmap_ui
        heatmap_ui.add_menu(self, analyse_menu)

        ai_menu = m.addMenu(self.tr("&AI"))
        mcp_act = ai_menu.addAction(
            self.tr("&Connect to Claude (Simple)\u2026"),
            self._open_mcp_dialog)
        mcp_act.setIcon(icons.icon("mdi.lan-connect"))
        mcp_act.setToolTip(self.tr(
            "Let Claude Desktop, Claude Code or another assistant build "
            "in this document \u2014 no API key, it uses the login you "
            "already have"))
        chat_act = self._chat_dock.toggleViewAction()
        chat_act.setText(self.tr("Chat&Box (requires API key)"))
        chat_act.setIcon(icons.icon("mdi.robot-outline"))
        chat_act.setShortcut("Ctrl+/")
        chat_act.setToolTip(self.tr(
            "A chat box docked in the window; it needs your own Claude, "
            "Mistral or Ollama API key"))
        ai_menu.addAction(chat_act)
        photo_act = ai_menu.addAction(
            icons.icon("mdi.camera-outline"), self.tr("Mesh from &Photo\u2026"),
            self._open_photo3d)
        photo_act.setToolTip(self.tr(
            "Turn one picture into a 3D surface with an image-to-3D "
            "model (Tripo, Meshy, or a command you run locally) and "
            "import it"))

        git_menu = m.addMenu(self.tr("&Git"))
        git_menu.addAction(icons.icon("mdi.source-commit"),
                           self.tr("&Commit..."), self._git_commit, "Ctrl+K")
        git_menu.addAction(icons.icon("mdi.cloud-upload-outline"),
                           self.tr("&Push"), self._git_push)
        git_menu.addAction(icons.icon("mdi.cloud-download-outline"),
                           self.tr("P&ull"), self._git_pull)
        git_menu.addSeparator()
        git_menu.addAction(icons.icon("mdi.github"),
                           self.tr("Connect to Git&Hub / GitLab..."),
                           self._git_connect)

        help_menu = m.addMenu(self.tr("&Help"))
        help_menu.addAction(self.tr("&User Guide"), self._user_guide, "F1")
        help_menu.addSeparator()
        from .updater import Updater
        self.updater = Updater(self)
        self.updater.add_menu_actions(help_menu)
        help_menu.addSeparator()
        from . import feedback
        for act in feedback.actions(self):
            help_menu.addAction(act)
        help_menu.addSeparator()
        help_menu.addAction(self.tr("&About"), self._about)

    def _build_language_menu(self, edit_menu):
        """Edit \u25b8 Language: English / \u4e2d\u6587 / Fran\u00e7ais / Espa\u00f1ol.

        Takes effect on the next launch (see language.py) \u2014 a running
        window's widgets already hold their built text and KherveCAD
        does not re-translate live."""
        lang_menu = edit_menu.addMenu(self.tr("&Language"))
        group = QActionGroup(self)
        current = language.current_language()
        for code, label in language.LANGUAGES.items():
            act = QAction(label, self, checkable=True)
            act.setChecked(code == current)
            act.triggered.connect(
                lambda _, c=code: self._set_language(c))
            group.addAction(act)
            lang_menu.addAction(act)

    def _set_language(self, code):
        if code == language.current_language():
            return
        language.set_language(code)
        QMessageBox.information(
            self, "KherveCAD",
            self.tr("The new language takes effect the next time "
                    "KherveCAD starts."))

    def _build_library_menu(self, menubar):
        """Library: parts to ADD, in themed sections (library_menu.py)."""
        from .library_menu import build_library_menu
        return build_library_menu(self, menubar)

    def _open_scad_libraries(self):
        """Library ▸ OpenSCAD Libraries: install BOSL2, MCAD, NopSCADlib…
        and insert the include line (scadlib_dialog.py)."""
        from . import scadlib_dialog
        scadlib_dialog.open_dialog(self)

    def _insert_library_part(self, part_id):
        from .library import (default_dims, default_part, insert_hook,
                              prepare_document)
        note = prepare_document(self.model, part_id,
                                default_dims(part_id))
        hook = insert_hook(part_id)
        if hook is not None:               # builds itself (a house)
            try:
                nodes = hook(self.model, default_dims(part_id))
            except Exception as exc:
                QMessageBox.warning(self, APP_NAME,
                                    language.tr("Could not build the part:\n{exc}").format(exc=exc))
                return
            self.builder.tree.select_nodes([])
            self.view3d.fit()
            return
        try:
            node = default_part(part_id)
        except Exception as exc:
            QMessageBox.warning(self, APP_NAME,
                                language.tr("Could not build the part:\n{exc}").format(exc=exc))
            return
        target = self.library_target()
        target.add(node)
        self.model.structure_changed.emit()
        if target is self.model.root:
            self.builder.tree.select_nodes([])
        else:
            note = (note + "  " if note else "") + language.tr(
                "Added inside '{name}'.").format(name=target.name)
        self.view3d.fit()
        if note:
            self.statusBar().showMessage(note, 10000)

    def library_target(self):
        """Where a Library part lands: the Object open in the Object tab
        (2026-11-12, the user: "when I am in an object ... I expect the
        part from the library to go inside the object"), else the Main
        assembly."""
        try:
            obj = self.builder.isolated_component()
        except Exception:
            obj = None
        return obj if obj is not None else self.model.root

    def _load_example(self, build):
        if not self._confirm_discard():
            return
        from .examples import load_example
        load_example(self.model, build)
        self._path = None
        self._dirty = False
        self._fitted = False
        self.view3d.fit()
        self._update_title()

    def _build_status_bar(self):
        u = self._unit()
        from . import recent_combo
        recent_combo.install(self)
        self._cursor_label = QLabel(f"x: 0.0 {u}  y: 0.0 {u}")
        self.statusBar().addWidget(self._cursor_label)
        self._measure_label = QLabel("")
        self.statusBar().addWidget(self._measure_label)
        # a drawing tool's live size is stale once any message comes: it
        # stayed and the two were painted over each other
        self.statusBar().messageChanged.connect(
            lambda text: text and self._measure_label.clear())
        # ...and the cursor's x / y was painted through a message (Qt
        # hides it, then shows it again at its next layout): hidden for
        # as long as a message is up
        def cursor_shows(text, label=self._cursor_label):
            try:
                label.setVisible(False)  # x / y not shown (the user)
            except RuntimeError:         # the window is going: no label
                pass
        self.statusBar().messageChanged.connect(cursor_shows)
        self._dims_label = QLabel("")          # selected object's size
        self.statusBar().addWidget(self._dims_label)
        self._file_label = QLabel()            # current document path
        self.statusBar().addPermanentWidget(self._file_label)
        self._zoom_label = QLabel(
            f"1 {u} = {self.view2d.px_per_mm():.2f} px")
        self.statusBar().addPermanentWidget(self._zoom_label)
        self._engine_label = QLabel()
        self.statusBar().addPermanentWidget(self._engine_label)
        self._refresh_engine_label()
        # the scale and engine readouts are kept up to date but not shown:
        # the status bar is for the model (size, volume, material, mass)
        self._zoom_label.hide()
        self._engine_label.hide()
        self._cursor_label.hide()        # x / y: mostly zero, not needed
        self._update_title()                   # fills the file label

    def _cursor_moved(self, p):
        _axes, (kx, ky) = PLANES[self.scene.plane]
        u = self._unit()
        self._cursor_label.setText(
            f"{kx}: {p.x():.1f} {u}  {ky}: {p.y():.1f} {u}")

    # ---------------------------------------------------------- units
    def _unit(self) -> str:
        """The document unit's symbol for a readout ("mm", "nm", ...)."""
        return units.symbol(self.model.unit)

    def choose_unit(self):
        from . import units_ui
        units_ui.choose(self)

    def choose_scale(self):
        from . import units_ui
        units_ui.choose_scale(self)

    def _scale_changed(self, n):
        from . import units_ui
        units_ui.scale_changed(self, n)

    def _unit_changed(self, unit):
        from . import units_ui
        units_ui.changed(self, unit)

    def _on_plane_auto_changed(self, plane):
        """The 2D view jumped planes to expose a primitive's edit handles;
        reflect it in the Plane combo without re-triggering a rebuild."""
        button = self._plane_buttons.get(plane)
        if button is not None:
            button.setChecked(True)

    def _set_plane(self, plane):
        self.scene.set_plane(plane)
        from . import section_outline     # the part cut by this plane
        section_outline.schedule(self)
        button = getattr(self, "_plane_buttons", {}).get(plane)
        if button is not None:
            button.setChecked(True)
        self.view2d.viewport().update()

    def _status_bar_one_font(self):
        """Every readout in the status bar (file, size, mass...) takes the
        x / y label's font: a QToolButton (the mass readout) is otherwise
        drawn in macOS's smaller control font."""
        from PyQt5.QtWidgets import QAbstractButton, QLabel
        font = self._cursor_label.font()
        bar = self.statusBar()
        for w in bar.findChildren(QLabel) + bar.findChildren(QAbstractButton):
            w.setAttribute(Qt.WA_MacSmallSize, False)
            w.setAttribute(Qt.WA_MacMiniSize, False)
            w.setFont(font)

    def _refresh_engine_label(self, busy=False):
        if self.engine.available:
            state = language.tr("rendering…") if busy \
                else language.tr("ready")
            self._engine_label.setText(
                language.tr("Engine: OpenSCAD ({state})")
                .format(state=state))
        else:
            self._engine_label.setText(language.tr(
                "Engine: built-in preview — OpenSCAD not found "
                "(Edit > Locate OpenSCAD)"))

    # ---------------------------------------------------------- editing
    def _zoom(self, factor):
        """Zoom the view being worked in: the 3D model unless sketching
        (SolidWorks / Fusion: one canvas), else the one under the mouse
        or with the focus — the 2D sketch otherwise."""
        from PyQt5.QtGui import QCursor
        from . import sketch_mode, viewnav
        v3, v2 = self.view3d, self.view2d
        if sketch_mode.active(self) and not sketch_mode.sketching(self) \
                and v3.isVisible():
            target = v3
        elif v3.isVisible() and (v3.hasFocus() or v3.rect().contains(
                v3.mapFromGlobal(QCursor.pos()))):
            target = v3
        elif not v2.isVisible() and v3.isVisible():
            target = v3
        else:
            target = v2
        if target is v3:
            viewnav.zoom_3d(v3, factor)
        else:
            v2.zoom(factor)

    def _set_tool(self, tool):
        self.view2d.set_tool(tool)
        from . import sketch_mode         # Fusion: drawing = sketching
        sketch_mode.tool_chosen(self, tool)

    def _add_primitive(self, type: str):
        # while the Object tab edits an Object, new geometry lands
        # inside it — matching what both viewers show
        parent = self.builder.isolated_component()
        node = self.model.add_node(type, parent=parent)
        if parent is None:
            self._geometry_created_in_main(node)
            return
        self.builder.object_tab.tree.select_nodes([node])

    def _geometry_created_in_main(self, node):
        """Raw geometry created while the Main tab is current: the Main
        assembly lists only whole parts, so wrap it in a new visible
        Object and continue in the Object tab — the part is already
        placed in Main as a single row."""
        top = node
        while top.parent is not None and top.parent is not self.model.root:
            top = top.parent             # a Front / Side sketch's turn
        name = ""
        from . import sketch_tools2
        parts = sketch_tools2.origin_parts(node)
        if parts is not None and parts[1].parent is self.model.root:
            # an origin: its point AND both centerlines into the new
            # Object, with their relations (only the point went, and the
            # origin was split in two — 2026-11-11)
            top = self.model.wrap_nodes(list(parts[1:]), "union")
            name = "Sketch part"
        comp = self.model.enclose_as_part(top, name)
        self.builder.open_component(comp)
        self.builder.object_tab.tree.select_nodes([node])
        self.statusBar().showMessage(
            language.tr(
                "New Object '{name}' — it shows as one part in Main; "
                "keep building it here, then switch back to Main to "
                "place or snap it.").format(name=comp.name), 8000)

    def _new_object(self):
        """Insert > New Object: create an empty Object and open it for
        editing in the Object tab. New Objects start hidden in the
        Main assembly — show them (Space) when they are ready."""
        self.builder.open_component(
            self.model.new_component(visible=False))

    def _tree_command(self, op: str, step: int = 0):
        """Run a selection command on whichever tree is in front — the
        Object tab's while it is current, else Main."""
        tree = self.builder.active_tree()
        if op == "step":                     # walk to the next object
            tree.step_selection(step)
        elif op == "shift":                  # reorder within the parent
            tree.shift_selection(step)
        else:
            {"cut": tree.cut_selection, "copy": tree.copy_selection,
             "paste": tree.paste_clipboard}[op]()

    def _view_after_delete(self, *_):
        """What the 2D view framed has been DELETED: back to the view it
        had before (the user: it zoomed onto the part that no longer
        exists, or onto the row the tree selected next). True when it
        went back."""
        ids = getattr(self, "_focus_ids", None)
        if not ids:
            return False
        if ids & {n.id for n in self.model.root.walk()}:
            return False
        self._focus_ids = set()
        # the selection the tree moves on to after it is not framed
        self._just_deleted = True
        from PyQt5.QtCore import QTimer
        QTimer.singleShot(0, lambda: setattr(self, "_just_deleted", False))
        before = getattr(self, "_view_before_focus", None)
        self._view_before_focus = None
        if before is not None:
            tr, centre = before
            self.view2d.setTransform(tr)
            self.view2d.centerOn(centre)
        return True

    def _boss_elsewhere(self, nodes, kind="extruded_boss"):
        """A Boss (Extruded, Revolved, Swept, Lofted): with nothing
        selected, the toggle bar over the 3D view and one click on a
        numbered face, a sketch region or a plane (`feature_pick`, via
        `sketch_choice`) — as every Cut (2026-11-13, the user). True when
        that started (or was cancelled): nothing more to do here. Not
        asked while a sketch is open: the Boss then uses that sketch."""
        from . import cut_feature, sketch_choice, sketch_mode
        if sketch_mode.sketching(self) or sketch_mode._in_3d(self) or \
                getattr(self, "_face_sketch", None) is not None:
            return False
        label = cut_feature.ALL[kind][0]
        usable = sketch_choice.describe(nodes) if nodes else None
        choice = sketch_choice.ask(self, label, usable)
        if choice is False:
            self.statusBar().showMessage(
                language.tr("{name} cancelled.").format(name=label), 4000)
            return True
        if not choice or choice["source"] == "selection":
            return False                 # as before: the selection
        cut_feature.start(self, kind, choice)
        return True

    def _apply_operation(self, op: str):
        tree = self.builder.active_tree()
        nodes = tree.selected_nodes()
        if op == "mirror":
            # SolidWorks' Mirror: the parts (selected, or clicked in 3D)
            # KEPT and mirrored about a chosen plane or face (the user)
            from . import mirror_feature
            mirror_feature.start(self)
            return
        if op == "sweep":
            # Swept Boss: a profile sketch along a path sketch, both
            # clicked in the tree (sweep_feature, the candlestick's bars)
            from . import sweep_feature
            sweep_feature.start(self)
            return
        if op == "curve_deform":
            # SolidWorks' Deform, curve to curve: initial curve, target
            # curve and bodies clicked in the tree (curve_deform_panel)
            from . import curve_deform_panel
            curve_deform_panel.start(self)
            return
        if op == "shell":
            # a Shell (or something inside one) selected: its window
            # opens again to change it, SolidWorks' Edit Feature
            for n in nodes:
                s = n
                while s is not None and s.type != "shell":
                    s = s.parent
                if s is not None:
                    from . import shell_pick
                    shell_pick.start(self, s)
                    return
        if op == "pattern":
            # the Circular Pattern window (pattern_feature, 2026-11-13, the
            # user: the bare pattern wrapper "not working as well")
            from . import pattern_feature
            pattern_feature.start(self, pattern_feature.CIRCULAR)
            return
        from . import toolbar_style
        if op == "bevel" and \
                toolbar_style.current(self) != toolbar_style.CLASSIC:
            # Fusion / SolidWorks call this button Chamfer: like their
            # Chamfer it must pick edges as Fillet does, not bevel every
            # edge at once (the user could not pick a line with it)
            from . import round_ui
            self._rounding = True
            try:
                round_ui.start(self, "fillet", "chamfer")
            finally:
                self._rounding = False
            return
        if op in ("fillet", "push_pull") and nodes and \
                not getattr(self, "_rounding", False):
            # a 2D shape or a piece inside a part: round the part
            from . import round_ui
            self._rounding = True
            try:
                round_ui.start(self, op, "round")
            finally:
                self._rounding = False
            return
        if not nodes and op in ("fillet", "push_pull"):
            # nothing selected: click the edge / face in the 3D view
            from . import round_ui
            round_ui.start(self, op, "round")
            return
        from . import cut_feature
        boss = cut_feature.BOSS_OF_OP.get(op)
        implicit = False         # the sketch just left, not a selection
        if boss and not nodes and op in ("linear_extrude", "rotate_extrude"):
            # the sketch just left, as SolidWorks keeps it selected: the
            # Extrude window opens on it, no tree click (the user)
            from . import sketch_regions
            nodes = sketch_regions.last_sketch(self)
            if nodes:
                tree.select_nodes(nodes)
                implicit = True
        if boss and self._boss_elsewhere(nodes, boss):
            return
        if op in ("linear_extrude", "rotate_extrude") and nodes:
            # the 2D content inside the sketch plane's rotate, never the
            # rotate itself (the user's Front-plane lever: an extrude round
            # rotate([90, ...]) made nothing)
            from . import sketch_regions
            nodes = sketch_regions.extrude_targets(nodes)

            # never an extrude round what is already extruded or cut: a
            # slot's Extruded Cut wrapped in a second extrude made the
            # cut empty (the user's hole that did not appear). A Regions
            # with no extrude above it is NOT extruded (Create Region's,
            # waiting for one — it was refused as "already extruded")
            def extruded(n):
                while n is not None:
                    if n.type in ("linear_extrude", "rotate_extrude",
                                  "sweep", "section_loft"):
                        return True
                    n = n.parent
                return False
            done = [n for n in nodes if extruded(n)]
            if done and op == "linear_extrude":
                # an extruded SKETCH selected (its Regions, a shape of
                # it): its other areas, for another feature — SolidWorks'
                # one sketch, several features (Exercise 52's ring)
                reg = sketch_regions.overlap_container(self, done)
                if reg is not None and sketch_regions.start_3d(self, reg):
                    return
            if done:
                self.statusBar().showMessage(language.tr(
                    "{name} is already extruded or cut — change its depth "
                    "in Properties or with its arrow, or pick a face to "
                    "sketch a new feature on.").format(name=done[0].name),
                    8000)
                return
        if op == "rotate_extrude" and nodes:
            # a sketch on a plane or face: its AREA, about its own Y axis
            from . import revolve_feature
            tool = revolve_feature.revolve(self, nodes)
            if tool is not None:
                tree.select_nodes([tool])
                self.statusBar().showMessage(language.tr(
                    "Revolved about the sketch's Y axis — drag the arrow "
                    "or set the angle in Properties."), 6000)
                from . import drag_feature
                drag_feature.start(self, tool, quiet=True, created=True)
                return
        if op == "linear_extrude":
            # overlapping sketch shapes: pick the regions to extrude on
            # the 3D view, as SolidWorks' Selected Contours (the user)
            from . import sketch_regions
            # sketch shapes SELECTED (sides, lines, circles): extrude the
            # area they close at once — nothing more to click (the user)
            if nodes and sketch_regions.extrude_selection(
                    self, nodes, ask_touching=implicit):
                return
            # nothing selected and several sketches: show them ALL, each
            # on its own plane, the first click chooses (the user)
            if not nodes and sketch_regions.start_any(self):
                return
            container = sketch_regions.overlap_container(self, nodes)
            if container is not None and \
                    sketch_regions.start_3d(self, container):
                return
        if not nodes and op == "linear_extrude":
            # nothing to extrude yet (every sketch is used): click a FACE,
            # sketch on it, leave the sketch — the boss comes out of it
            # (SolidWorks; the user could not reach the plate's side)
            from . import sketch_regions, cut_feature
            if not sketch_regions.free_shapes(self) and \
                    sketch_regions.reusable(self) is None:
                cut_feature.start(self, "extruded_boss")
                return
        if not nodes and op == "linear_extrude":
            # the sketch just left holds ONE shape: extrude it at once,
            # as one with several does (it asked for a click in 3D)
            from . import sketch_regions, drag_feature
            free = sketch_regions.free_shapes(self)
            if len(free) == 1:
                drag_feature.start(self, drag_feature._new_extrude(
                    self, free[0], op), created=True)
                return
        if not nodes and op in ("linear_extrude", "rotate_extrude"):
            # nothing selected: click the 2D shape in the 3D view, as
            # Fillet and the Hole Wizard ask for a face (the user)
            from . import drag_feature
            drag_feature.pick(self, op)
            return
        from . import op_pick
        if not nodes and op in op_pick.PICKED and \
                (op not in ("pattern", "union") or
                 op_pick.has_parts(self)):
            # nothing selected: click the part in the 3D view (as Fillet)
            op_pick.pick_part(self, op)
            return
        if not nodes:
            if op in ("for_loop", "while_loop", "if_else", "union",
                      "pattern", "intersection_for", "let"):
                self._add_primitive(op)       # empty, fill it after
                return
            guide = getattr(self, "tool_guide", None)
            if guide is not None:
                guide.need_selection(op)
            else:
                self.statusBar().showMessage(
                    language.tr("Select objects in the tree first."), 3000)
            return
        if len(nodes) == 1 and nodes[0].type == op and \
                op in ("fillet", "shell", "draft", "dome"):
            # the feature itself selected: pick MORE edges / faces on it,
            # as SolidWorks' Edit Feature — wrapping it made a fillet of a
            # fillet (2026-12-11, the thimble's second batch of edges)
            wrapper = nodes[0]
            if op == "fillet":
                self.start_fillet_pick(wrapper)
            else:
                import importlib
                importlib.import_module(
                    "khervecad.%s_pick" % op).start(self, wrapper)
            return
        wrapper = self.model.wrap_nodes(nodes, op)
        if wrapper is not None:
            tree.select_nodes([wrapper])
            guide = getattr(self, "tool_guide", None)
            if guide is not None:
                guide.applied(op, wrapper, nodes)
            op_pick.after_wrap(self, op, wrapper)
            if op == "fillet":                # now: which edges?
                self.start_fillet_pick(wrapper)
            elif op == "shell":               # now: which faces open?
                from . import shell_pick
                shell_pick.start(self, wrapper)
            elif op == "draft":               # now: which faces lean?
                from . import draft_pick
                draft_pick.start(self, wrapper)
            elif op == "dome":                # now: which faces bulge?
                from . import dome_pick
                dome_pick.start(self, wrapper)
            elif op == "full_round":          # now: side, centre, side
                from . import full_round_pick
                full_round_pick.start(self, wrapper)
            elif op == "wrap":                # now: what is written?
                from . import wrap_panel
                wrap_panel.start(self, wrapper)
            elif op == "sculpt":              # now: where to push?
                self.start_sculpt(wrapper)
            elif op == "vertex_paint":        # now: where to paint?
                from . import paint_ui
                paint_ui.start(self, wrapper)
            elif op == "push_pull":           # now: which faces?
                from . import faceedit_ui
                faceedit_ui.start(self, wrapper)
            elif op in ("linear_extrude", "rotate_extrude"):
                # now: drag its arrow in 3D (SolidWorks / Fusion)
                from . import drag_feature
                drag_feature.start(self, wrapper, quiet=True,
                                   created=True)

    def set_edit_mode(self, on=None, node=None):
        """Blender's Edit Mode (Tab over the 3D view): drag the selected
        part's vertices, add more, extrude, subdivide (meshedit_ui.py).
        *on* None toggles; a part that is not a polyhedron is converted
        into one first."""
        from . import meshedit_ui
        if node is not None:
            return meshedit_ui.start(self, node)
        return meshedit_ui.toggle(self, on)

    def start_sculpt(self, node):
        """Open the sculpt panel for *node* (a sculpt): each click in
        the 3D view lands one brush stroke (sculpt_ui.py)."""
        from . import sculpt_ui
        sculpt_ui.start(self, node)

    def start_fillet_pick(self, node):
        """Arm the 3D view so clicks on the part add edges to the
        fillet *node* (fillet_pick.py); Esc finishes."""
        from . import fillet_pick
        fillet_pick.start(self, node)

    def _ungroup_selection(self):
        for node in self.builder.active_tree().selected_nodes():
            self.model.ungroup(node)

    def _delete_selection(self):
        from . import delete_ui
        delete_ui.delete_nodes(
            self, self.model, self.builder.active_tree().selected_nodes())

    def _duplicate_selection(self):
        for node in self.builder.active_tree().selected_nodes():
            self.model.duplicate(node)

    def _set_show_grid(self, show):
        self.scene.show_grid = show
        self.view2d.viewport().update()

    def _set_show_smart_dims(self, show):
        self.scene.show_sketch_dims = bool(show)
        self.view2d.viewport().update()
        self.view3d.update()
        from PyQt5.QtCore import QSettings
        QSettings("Kherve", "KherveCAD").setValue("show_sketch_dims",
                                                  bool(show))

    def _set_show_dims(self, show):
        self.scene.show_dims = show
        self.view2d.viewport().update()
        from PyQt5.QtCore import QSettings
        QSettings("Kherve", "KherveCAD").setValue("show_auto_dims", show)

    def _set_snap(self, snap):
        self.scene.snap_enabled = snap

    def _set_grid_size(self, size):
        self.scene.grid_size = float(size)
        self.view2d.viewport().update()

    def _set_grid_step(self, size):
        self._set_grid_size(size)
        self._sync_grid_step()

    def _sync_grid_step(self):
        for step, act in getattr(self, "_grid_step_acts", {}).items():
            act.setChecked(abs(step - self.scene.grid_size) < 1e-9)

    # -------------------------------------------------- selection sync
    def _tree_selected(self, nodes):
        if self._syncing:
            return
        self._syncing = True
        # finally: an error half way once left the guard on and no
        # later click reached Properties (2026-10-29)
        try:
            try:
                self.properties.set_node(nodes[0] if len(nodes) == 1 else None)
            except Exception:
                # a panel that cannot show a node must not stop the views
                # following the selection (a polygon's expression point once
                # did, and the 2D view kept the whole part on show)
                import traceback
                traceback.print_exc()
            self.scene.select_nodes(nodes)
            self.builder.highlight_nodes(nodes)
            self._sync_highlight(nodes)
            # picked in the TREE: frame it in the sketch whatever it is (a
            # part is framed by _sync_highlight; a plain 2D shape was only
            # selected in place, often off screen — the user, 2026-10-19).
            # A click in the sketch itself never re-zooms.
            # Not while drawing: a line just made is selected through the
            # tree, and that pulled the view onto it (the user, twice)
            # ... not any more (2026-11-11, the user): a pick highlights,
            # the zoom stays — Focus on the 2D bar frames on request
            from .view2d import SELECT
            if False and nodes and self.scene.isolated_bounds() is None and \
                    getattr(self.scene, "tool", SELECT) == SELECT and \
                    not self._view_after_delete() and \
                    not getattr(self, "_just_deleted", False):
                # remember the view, to go back to it if what it frames
                # is deleted (the user: Delete zoomed onto the gone part
                # or the row the tree selected next)
                if getattr(self, "_view_before_focus", None) is None:
                    v = self.view2d
                    self._view_before_focus = (
                        v.transform(),
                        v.mapToScene(v.viewport().rect().center()))
                self._focus_ids = {n.id for n in nodes}
                self.view2d.zoom_selection()
        finally:
            self._syncing = False

    def _code_line_picked(self, line):
        """Code ▸ right-click ▸ Show in Model: select what the line makes."""
        node = self.builder.node_at_line(line)
        if node is None:
            self.statusBar().showMessage(
                language.tr("No object on this line"), 3000)
            return
        self._scene_selected([node])
        self.statusBar().showMessage(node.name, 3000)

    def _scene_selected(self, nodes):
        if self._syncing:
            return
        self._syncing = True
        # finally: an error half way once left the guard on and no
        # later click reached Properties (2026-10-29)
        try:
            # the tree the commands read: the Object tab's while it is open —
            # a box round a sketch inside an Object selected nothing there,
            # so Extruded Boss saw only the shape drawn last
            self.builder.active_tree().select_nodes(nodes)
            self.properties.set_node(nodes[0] if len(nodes) == 1 else None)
            self.builder.highlight_nodes(nodes)
            self._sync_highlight(nodes)
        finally:
            self._syncing = False

    def _sync_highlight(self, nodes):
        """Draw the selected object's geometry highlighted in both
        the 2D (projected outline) and 3D (glowing faces) views."""
        self._selected_ids = {n.id for n in nodes}
        if self._explode["on"]:
            # which assembly comes apart follows the selection
            self._refresh_preview()
        self.scene.set_highlight(nodes)
        # an extrude selected shows its Z arrow in 3D (drag_feature)
        # (the move triad only when the Gumball is switched on — the
        # user: a triad on every selected part was too much)
        from . import drag_feature
        drag_feature.follow_selection(self, nodes)
        from . import gumball, shape_handles
        shape_handles.follow_selection(self, nodes)  # a cylinder's sizes
        gumball.follow_selection(self, nodes)   # a Move shows its triad
        # zoom the 2D view to the selected object (a part silhouette or
        # an edited profile) so it is framed and centred, not clipped
        # — but not while drawing: a line just drawn must not pull the
        # view onto itself (the user, 2026-10-21); clicking it later does
        # ... no longer (2026-11-11, the user: "when I click on an item
        # the 2D view zooms onto the part — I want it highlighted, but
        # no change in the zooming"): a selection only highlights; Focus
        # (the 2D bar) still frames it on request
        rect = None
        if self._view_after_delete() or getattr(self, "_just_deleted", False):
            rect = None      # the tree's next row: not framed either
        if rect is not None:
            # remember the view the selection zoom left, to come back to
            # it when what it framed is deleted (the user: deleting must
            # leave the view as it was, not zoomed on an empty spot)
            if getattr(self, "_view_before_focus", None) is None:
                v = self.view2d
                self._view_before_focus = (
                    v.transform(),
                    v.mapToScene(v.viewport().rect().center()))
            self._focus_ids = {n.id for n in nodes}
            self.view2d.frame_rect(rect)
        elif getattr(self, "_view_before_focus", None) is not None:
            alive = {n.id for n in self.model.root.walk()}
            if not (getattr(self, "_focus_ids", set()) & alive):
                tr, centre = self._view_before_focus
                self.view2d.setTransform(tr)
                self.view2d.centerOn(centre)
            if not nodes:
                self._view_before_focus = None
        tris = self._highlight_tris()
        self.view3d.set_highlight_mesh(tris)
        from . import cut_ghost           # a selected cut, in red
        cut_ghost.update(self)
        self._refresh_anchor_markers()
        self._show_dimensions(tris)
        from . import sketch_mode         # the corner views follow it
        sketch_mode.selection_changed(self)

    def _show_dimensions(self, tris):
        """Status-bar read-out of the selected object's overall size
        (its world bounding-box extents in X, Y and Z)."""
        if not tris:
            self._dims_label.setText("")
            return
        xs = [v[0] for t in tris for v in t]
        ys = [v[1] for t in tris for v in t]
        zs = [v[2] for t in tris for v in t]
        dx, dy, dz = (max(xs) - min(xs), max(ys) - min(ys),
                      max(zs) - min(zs))
        self._dims_label.setText(
            f"Size  X {dx:.1f} · Y {dy:.1f} · Z {dz:.1f} {self._unit()}")

    def _node_created(self, node):
        from . import sketch_regions
        sketch_regions.note_drawn(self, node)
        from . import face_outline           # placed on the face: pinned
        try:
            face_outline.pin(self.view2d.scene(), self.model, node)
        except Exception:
            import traceback
            traceback.print_exc()
        from . import sketch_touch          # drawn on a shape: related
        try:
            sketch_touch.relate(self.model, node)
        except Exception:
            import traceback
            traceback.print_exc()
        top = node
        while top.parent is not None and top.parent is not self.model.root \
                and top.parent.type == "rotate" and \
                top.parent.name.endswith(" sketch"):
            top = top.parent        # a Front / Side sketch's turn
        if self.builder.isolated_component() is None \
                and top.parent is self.model.root:
            self._geometry_created_in_main(node)   # drawn in Main
            return
        self.builder.object_tab.tree.select_nodes([node])

    # ---------------------------------------------------- 3D pipeline
    def _after_restore(self):
        try:
            from . import stop_tool
            stop_tool.restored(self)
        except Exception:                      # pragma: no cover
            pass

    def _model_edited(self):
        # keep attached Objects glued to their (possibly just moved)
        # parents; the guard makes nested refreshes no-ops
        from . import mates, sketch_constraints
        from . import feature_list          # History: the order made
        feature_list.stamp(self.model)
        mates.refresh(self.model)
        edited, self._sketch_edited = getattr(self, "_sketch_edited",
                                              set()), set()
        from . import model_refs           # sketches follow the model
        model_refs.refresh(self)
        sketch_constraints.refresh(self.model, edited)
        from . import extent, hole_wizard
        failed = extent.refresh(self.model)
        # the depth kept is out of date: say so — ONCE. Said on every
        # edit it buried each tool's own hint under "Up to: no object
        # named ''" from an extrude in another Object (the user's file)
        if failed and failed != getattr(self, "_extent_failed", None):
            self.statusBar().showMessage(next(iter(failed.values())), 8000)
        self._extent_failed = failed
        hole_wizard.refresh(self.model)     # holes follow their faces
        from . import fill_pattern
        fill_pattern.refresh(self.model)    # fills follow their part
        from . import sketch_regions
        sketch_regions.refresh(self.model)  # region extrudes follow sketches
        self._dirty = True
        self._update_title()
        self.view3d.set_reference_images(self.model.reference_images)
        self._refresh_preview()
        from . import section_outline     # the sketch plane's cut follows
        section_outline.schedule(self)

    def _note_sketch_edit(self, node):
        """The shape just edited weighs most when the sketch's
        constraints re-solve (sketch_constraints.refresh)."""
        if not hasattr(self, "_sketch_edited"):
            self._sketch_edited = set()
        if node is not None:
            self._sketch_edited.add(node.id)

    def _isolation_changed(self):
        """The Object tab took or released the viewers: re-render both
        for the (un)isolated scope."""
        from PyQt5.QtCore import QTimer
        from . import model_refs           # fixes on the model follow it
        QTimer.singleShot(0, lambda: model_refs.adopt(self))
        self.scene.rebuild()
        self._refresh_preview()
        self._refresh_anchor_markers()

    # ---------------------------------------------------------- anchors
    def _anchor_component(self):
        """The part whose anchors show in the 3D view. In the Object
        tab: a single selected group inside the Object (its secondary
        anchors), else the Object itself. In Main: a single selected
        Object or instance."""
        from . import mates
        iso = self.builder.isolated_component()
        selected = [self.model.find(nid)
                    for nid in getattr(self, "_selected_ids", set())]
        if iso is not None:
            groups = [n for n in selected if n is not None
                      and n.type in ("union", "component")
                      and n is not iso and n.parent is iso]
            return groups[0] if len(groups) == 1 else iso
        chosen = [n for n in selected if n is not None
                  and (n.type == "component"
                       or (n.type == "reference"
                           and mates.definition_of(self.model, n)
                           is not None))]
        return chosen[0] if len(chosen) == 1 else None

    def _refresh_anchor_markers(self):
        from . import anchors, mates
        part = self._anchor_component()
        markers = []
        if part is not None:
            definition = mates.definition_of(self.model, part) \
                if part.type == "reference" else None
            # in the Object tab the view shows the Object at its own
            # origin, so compute markers in that same local frame
            with self._isolated_frame(self.builder.isolated_component()):
                markers = anchors.world_markers(
                    part, env=anchors.doc_env(self.model),
                    fn=self.model.effective_fn(), definition=definition)
        self.view3d.set_anchor_markers(markers)

    def _start_anchor_pick(self, comp):
        """Context menu "Add anchor": let the user click a face or
        edge in the 3D view. On an *instance* the pick runs in the
        Main assembly against that instance's own mesh and the anchor
        is stored on its definition; on an Object it isolates first."""
        from . import anchors, mates
        if comp.type == "reference":
            definition = mates.definition_of(self.model, comp)
            if definition is None:
                return
            env = anchors.doc_env(self.model)
            tris = mesh.tessellate(comp, env=env,
                                   fn=self.model.effective_fn())
            if not tris:
                return
            self.statusBar().showMessage(
                language.tr(
                    "Click a face or edge of {name} in the 3D view "
                    "to add an anchor (stored on {definition}, "
                    "shared by all its instances) — right-click to "
                    "cancel.").format(name=comp.name,
                                      definition=definition.name), 10000)

            def done_instance(desc, _key=None):
                if desc is None:
                    self.statusBar().showMessage(
                        language.tr("Anchor pick cancelled."), 3000)
                    return
                pos = anchors.to_local(comp, desc["pos"], env)
                direction = anchors.dir_to_local(comp, desc["dir"], env)
                anchor = anchors.add_user_anchor(
                    self.model, definition, pos, direction,
                    name=desc.get("name", "Anchor"), kind="custom")
                self.statusBar().showMessage(
                    language.tr(
                        "Anchor '{anchor}' added to "
                        "{definition} ({kind}).").format(
                        anchor=anchor['name'], definition=definition.name,
                        kind=desc['kind']), 5000)
                self._refresh_anchor_markers()
            self.view3d.start_pick(done_instance, groups=[(comp, tris)])
            return
        if comp.type == "union":
            # a group inside an Object: pick against its own mesh in the
            # isolated view and store a secondary anchor on the group
            env = anchors.doc_env(self.model)
            tris = mesh.tessellate(comp, env=env,
                                   fn=self.model.effective_fn())
            if not tris:
                return
            self.statusBar().showMessage(
                language.tr(
                    "Click a face or edge of {name} to add a "
                    "secondary anchor — right-click to cancel.")
                .format(name=comp.name), 10000)

            def done_group(desc, _key=None):
                if desc is None:
                    self.statusBar().showMessage(
                        language.tr("Anchor pick cancelled."), 3000)
                    return
                pos = anchors.to_local(comp, desc["pos"], env)
                direction = anchors.dir_to_local(comp, desc["dir"], env)
                anchor = anchors.add_user_anchor(
                    self.model, comp, pos, direction,
                    name=desc.get("name", "Anchor"), kind="custom")
                self.statusBar().showMessage(
                    language.tr(
                        "Secondary anchor '{anchor}' added to "
                        "{name} ({kind}).").format(
                        anchor=anchor['name'], name=comp.name,
                        kind=desc['kind']), 5000)
                self._refresh_anchor_markers()
            self.view3d.start_pick(done_group, groups=[(comp, tris)])
            return
        self.builder.open_component(comp)
        self.statusBar().showMessage(
            language.tr(
                "Click a face or edge of the object in the 3D view to "
                "add an anchor — right-click to cancel."), 10000)

        def done(desc):
            if desc is None:
                self.statusBar().showMessage(
                    language.tr("Anchor pick cancelled."), 3000)
                return
            env = anchors.doc_env(self.model)
            pos = anchors.to_local(comp, desc["pos"], env)
            direction = anchors.dir_to_local(comp, desc["dir"], env)
            anchor = anchors.add_user_anchor(
                self.model, comp, pos, direction,
                name=desc.get("name", "Anchor"), kind="custom")
            self.statusBar().showMessage(
                language.tr(
                    "Anchor '{anchor}' added to {name} ({kind}).").format(
                    anchor=anchor['name'], name=comp.name,
                    kind=desc['kind']), 5000)
            self._refresh_anchor_markers()
        self.view3d.start_pick(
            done, banner=language.tr(
                "Click a face or edge to add an anchor (Esc cancels)"))

    # ------------------------------------------------- two-click snap
    def _snap_scope(self):
        """Where snapping/anchoring happens: the active Object while
        the Object tab is current (snap its groups together — the
        "secondary" anchors), else None for the Main assembly."""
        return self.builder.isolated_component()

    def _snap_groups(self, scope=None):
        """[(part, world triangles)] of every visible mateable part at
        *scope* — Objects and instances in the assembly, or the groups
        inside an Object — what the two-click Snap tool picks against.
        In an Object scope the parts are tessellated in the Object's
        own local frame (its placement zeroed), matching the isolated
        3D view."""
        from . import anchors, mates
        env = anchors.doc_env(self.model)
        fn = self.model.effective_fn()
        groups = []
        for part in mates.parts(self.model, scope):
            if not part.visible:
                continue
            tris = mesh.tessellate(part, env=env, fn=fn)
            if tris:
                groups.append((part, tris))
        return groups

    @staticmethod
    def _match_anchor(anchor_list, pos, direction):
        """The anchor in *anchor_list* at local *pos* pointing along
        *direction* (within 0.1 mm, aligned), or None."""
        for anchor in anchor_list:
            d2 = sum((anchor["pos"][i] - pos[i]) ** 2 for i in range(3))
            dot = sum(anchor["dir"][i] * direction[i]
                      for i in range(3))
            if d2 < 0.01 and dot > 0.999:
                return anchor
        return None

    def _anchor_for_pick(self, part, desc):
        """The anchor a world-space pick means on *part*: an existing
        anchor at that spot (a bbox face like "Top", or an already
        picked one) when there is an exact match, else a new custom
        anchor — so snapping boxy parts reads as Top/Bottom mates and
        never litters duplicates. Anchors live on the part's
        *definition*, so every instance of an Object shares them."""
        from . import anchors, mates
        env = anchors.doc_env(self.model)
        definition = mates.definition_of(self.model, part) or part
        pos = anchors.to_local(part, desc["pos"], env)
        direction = anchors.dir_to_local(part, desc["dir"], env)
        anchor = self._match_anchor(
            anchors.anchors_of(definition, env=env,
                               fn=self.model.effective_fn()),
            pos, direction)
        if anchor is not None:
            return anchor
        # a face is remembered as a FACE: its centre follows the part
        return anchors.add_user_anchor(self.model, definition, pos,
                                       direction,
                                       name=desc.get("name", "Anchor"),
                                       track=desc.get("kind") == "face",
                                       tris=anchors.local_tris(
                                           definition, env=env,
                                           fn=self.model.effective_fn()))

    def _snap_labeler(self):
        """A hover labeler for the Snap tool: names the anchor a click
        would reuse ("Base · Top") instead of the generic Face/Edge.
        Anchor lists are cached per part for the pick session, so the
        throttled hover never re-tessellates."""
        from . import anchors, mates
        env = anchors.doc_env(self.model)
        fn = self.model.effective_fn()
        cache = {}

        def label(desc, part):
            if part is None:
                return desc.get("name", "")
            if part.id not in cache:
                definition = mates.definition_of(self.model, part) \
                    or part
                cache[part.id] = anchors.anchors_of(definition,
                                                    env=env, fn=fn)
            pos = anchors.to_local(part, desc["pos"], env)
            direction = anchors.dir_to_local(part, desc["dir"], env)
            anchor = self._match_anchor(cache[part.id], pos, direction)
            name = anchor["name"] if anchor is not None \
                else desc.get("name", "")
            return f"{part.name} · {name}"
        return label

    def _start_snap(self):
        """Fusion-style two-click snap: click a face/edge on the part
        to move, then the target face on another part — the mate is
        created and solved immediately. In the Main tab this snaps
        whole Objects; in the Object tab it snaps the groups that make
        up the Object (the secondary anchors)."""
        from . import mates
        scope = self._snap_scope()
        groups = self._snap_groups(scope)
        if len(groups) < 2:
            where = (language.tr("inside {scope}").format(scope=scope.name)
                     if scope is not None
                     else language.tr("in the Main assembly"))
            found = ", ".join(part.name for part, _tris in groups) \
                or language.tr("none")
            self.statusBar().showMessage(
                language.tr(
                    "Snap needs two visible parts {where} — found "
                    "{count} ({found}). Hidden parts don't count; "
                    "select loose geometry and Group it (Ctrl+G) to "
                    "make it a part.").format(
                    where=where, count=len(groups), found=found), 8000)
            return
        if scope is None:
            self.builder.setCurrentWidget(self.builder._main_page)
        labeler = self._snap_labeler()
        self.statusBar().showMessage(
            language.tr(
                "Snap 1/2: click the face or edge of the part to MOVE "
                "— Esc or right-click cancels."), 0)

        def first(desc, comp):
            if desc is None:
                self.statusBar().showMessage(
                    language.tr("Snap cancelled."), 3000)
                return
            # the part that MOVES has to hold the mate: a Move or a
            # bare boolean has nowhere to put the rotation, so it is
            # promoted to a Group first (geometry unchanged, undoable)
            promoted = mates.ensure_part(self.model, comp)
            if promoted is not comp:
                self.statusBar().showMessage(
                    language.tr(
                        "{name} is now in '{group}' so it can carry "
                        "the snap.").format(name=comp.name,
                                            group=promoted.name), 6000)
                comp = promoted
            child_anchor = self._anchor_for_pick(comp, desc)
            self.builder.active_tree().select_nodes([comp])
            # keep the first pick visibly marked while the second is
            # aimed, so you never lose track of what will move
            self.view3d.set_pick_pinned(
                desc, f"{comp.name} · {child_anchor['name']}")
            self.statusBar().showMessage(
                language.tr(
                    "Snap 2/2: {name} · {anchor} — now click the "
                    "target face on ANOTHER object.").format(
                    name=comp.name, anchor=child_anchor['name']), 0)

            def second(desc2, target):
                if desc2 is None:
                    self.statusBar().showMessage(
                        language.tr("Snap cancelled."), 3000)
                    return
                if target is comp:
                    self.statusBar().showMessage(
                        language.tr(
                            "That is the same object — click a face "
                            "on a different one (right-click "
                            "cancels)."), 0)
                    self.view3d.start_pick(
                        second, groups=groups, labeler=labeler,
                        banner=language.tr(
                            "Snap 2/2 — that was {name} itself: click "
                            "a face on ANOTHER part").format(
                            name=comp.name))
                    return
                self.view3d.set_pick_pinned(None)
                parent_anchor = self._anchor_for_pick(target, desc2)
                mates.attach(self.model, comp, target.name,
                             child_anchor["name"],
                             parent_anchor["name"])
                self.statusBar().showMessage(
                    language.tr(
                        "Snapped {name} ({anchor}) onto {target} "
                        "({target_anchor}).").format(
                        name=comp.name, anchor=child_anchor['name'],
                        target=target.name,
                        target_anchor=parent_anchor['name']), 8000)
                self._show_snap_tweak(comp)
            self.view3d.start_pick(
                second, groups=groups, labeler=labeler,
                banner=language.tr(
                    "Snap 2/2 — {name}: {anchor} picked. Click the "
                    "target face on ANOTHER part (Esc cancels)").format(
                    name=comp.name, anchor=child_anchor['name']))
        self.view3d.start_pick(
            first, groups=groups, labeler=labeler,
            banner=language.tr(
                "Snap 1/2 — click the face or edge of the part to "
                "MOVE (Esc cancels)"))

    def _show_snap_tweak(self, comp):
        """The small non-modal follow-up after a two-click snap:
        offset / spin / flip applied live, no context-menu digging."""
        from . import mates
        if getattr(self, "_snap_tweak", None) is not None:
            self._snap_tweak.close()
        popup = mates.SnapTweakPopup(self.model, comp, self)
        popup.setAttribute(Qt.WA_DeleteOnClose)
        popup.finished.connect(
            lambda _r: setattr(self, "_snap_tweak", None))
        self._snap_tweak = popup
        popup.show()

    def _render_scope(self):
        """(root node, scad code callable) for the current view — the
        active Object while the Object tab is current, else the whole
        document."""
        iso = self.builder.isolated_component()
        if iso is not None:
            return iso, (lambda: self.model.subtree_scad(iso))
        return self.model.root, self.model.to_scad

    _PLACEMENT = ("x", "y", "z", "rx", "ry", "rz")

    def _isolated_frame(self, node):
        """Context manager: render *node* in its own LOCAL frame — its
        Main-assembly placement (set by a mate) zeroed and its
        hidden-in-Main flag forced visible. The Object tab edits a
        part at its own origin, independent of where it sits in the
        assembly. No-op when *node* is None (the Main tab)."""
        from contextlib import contextmanager

        @contextmanager
        def ctx():
            if node is None:
                yield
                return
            saved = {k: node.params.get(k, 0.0) for k in self._PLACEMENT
                     if k in node.params}
            saved_visible = node.visible
            for k in saved:
                node.params[k] = 0.0
            node.visible = True
            try:
                yield
            finally:
                node.params.update(saved)
                node.visible = saved_visible
        return ctx()

    def _highlight_tris(self):
        """World triangles of the selection, walked from the *current
        scope* — the active Object in the Object tab, the document in
        Main. Walking the document root instead would tessellate the
        selection again for every Main instance of that Object and drop
        those copies, at their assembly placement, into the isolated
        view: the Object tab would show geometry that belongs to Main."""
        ids = getattr(self, "_selected_ids", set())
        if not ids:
            self.view3d.selection_lines = []
            self.view3d.selection_labels = []
            return []
        from . import part_collections
        with part_collections.hiding(self.model):
            return self._highlight_tris_now(ids)

    def _selection_outlines(self, ids):
        """World loops of the selected 2D SHAPES: a sketch shape is shown
        in 3D as itself — its outline on its plane — not filled like a
        face of the solid (2026-11-01, the user: each tree step as
        itself: the rectangle, then the extrusion, then the fillet)."""
        from .model import SHAPE_2D
        from . import anchors, sketch_section
        root = self._render_scope()[0]
        iso = root if root is not self.model.root else None
        env = anchors.doc_env(self.model)
        loops = []
        with self._isolated_frame(iso):
            for nid in ids:
                node = self.model.find(nid)
                if node is None or node.category != SHAPE_2D:
                    continue
                try:
                    # the kept model edges are construction (%), which
                    # outlines skip: drawn here anyway, so selecting
                    # them shows what they are
                    with sketch_section.drawn(node):
                        outs = mesh.node_outlines(node, env)
                    m = mesh.ancestor_matrix(node, env, stop=iso)
                except Exception:
                    continue
                for loop in outs or []:
                    pts = [tuple(m[i][0] * x + m[i][1] * y + m[i][3]
                                 for i in range(3)) for x, y in loop]
                    if len(pts) >= 2:
                        loops.append(pts + pts[:1])
        return loops

    def _highlight_tris_now(self, ids):
        from .model import SHAPE_2D
        flat = {i for i in ids if (lambda n: n is not None and
                                   n.category == SHAPE_2D)(
                                       self.model.find(i))}
        # a selected sketch / extrude outlines its own shapes too: its
        # solid may lie inside the part, where no tint can show it
        from . import selection_sketch
        drawn = flat | set(selection_sketch.shape_ids(self.model, ids))
        self.view3d.selection_lines = self._selection_outlines(drawn) \
            if drawn else []
        ids = set(ids) - flat
        self.view3d.selection_labels = []
        from . import sketch_section
        for nid in flat:
            if sketch_section.is_section(self.model.find(nid)) and \
                    self.view3d.selection_lines:
                loop = max(self.view3d.selection_lines, key=len)
                self.view3d.selection_labels.append(
                    (loop[0], language.tr(sketch_section.LABEL)))
        if not ids:
            return []
        labels = list(self.view3d.selection_labels)
        # a cut's tool is empty space: the red ghost (cut_ghost) shows
        # it, the solid selection tint would paint a block standing up
        from . import cut_ghost
        cut = {r.id for r in cut_ghost.tool_roots(self.model, ids)}
        if cut:
            inside = {n.id for r in cut_ghost.tool_roots(self.model, ids)
                      for n in r.walk()}
            # (the Difference itself stays: selecting the cut lights the
            # whole part it made, the tool shows red)
            ids = {i for i in ids if i not in inside and i not in cut}
            if not ids:
                return []
        root = self._render_scope()[0]
        iso = root if root is not self.model.root else None
        plan = getattr(self, "_explode_plan", None)
        with self._isolated_frame(iso):
            if plan is not None and plan.group is not None:
                # exploded: the tint goes where its part went
                from . import explode
                return explode.highlight(root, ids, plan,
                                         fn=self.model.effective_fn())
            tris = mesh.selected_world_tris(
                root, ids, fn=self.model.effective_fn())
            self.view3d.selection_labels = labels + \
                self._selection_labels(ids, iso)
            if tris:
                return tris
            # inside a baked node (a fillet rebuilds the extrude's mesh,
            # the selection flag does not survive): the node's OWN solid,
            # placed (2026-11-01, the user selected the Extruded Boss
            # under its fillet and saw nothing)
            from . import anchors
            env = anchors.doc_env(self.model)
            out = []
            for nid in ids:
                node = self.model.find(nid)
                if node is None:
                    continue
                try:
                    own = mesh.tessellate(node, env)
                    m = mesh.ancestor_matrix(node, env, stop=iso)
                except Exception:
                    continue
                out += [tuple(tuple(m[i][0] * v[0] + m[i][1] * v[1] +
                                    m[i][2] * v[2] + m[i][3]
                                    for i in range(3)) for v in t)
                        for t in own]
            return out

    def _selection_labels(self, ids, iso):
        """[(world point, text)] a selected feature shows in 3D: a
        fillet its radius on each of its edges (the user: "the fillet
        should show the 48 we created it with")."""
        from . import anchors
        env = anchors.doc_env(self.model)
        out = []
        for nid in ids:
            node = self.model.find(nid)
            if node is None or node.type != "fillet":
                continue
            r = node.params.get("radius", 0)
            text = ("C%g" if node.params.get("kind") == "chamfer"
                    else "R%g") % float(r or 0)
            try:
                m = mesh.ancestor_matrix(node, env, stop=iso)
            except Exception:
                continue
            # each label knows its row, so a right-click on it can take
            # that edge out or delete the fillet (view3d_menu)
            spots = [(((e[0] + e[3]) / 2, (e[1] + e[4]) / 2,
                       (e[2] + e[5]) / 2), ("edges", k))
                     for k, e in enumerate(node.params.get("edges") or [])
                     if len(e) >= 6]
            spots += [(tuple(f[:3]), ("faces", k))
                      for k, f in enumerate(node.params.get("faces") or [])
                      if len(f) >= 3]
            for p, (key, k) in spots:
                out.append((tuple(m[i][0] * p[0] + m[i][1] * p[1] +
                                  m[i][2] * p[2] + m[i][3]
                                  for i in range(3)), text,
                            (node.id, key, k)))
        return out

    def _queue_part_renders(self, root):
        """Ask OpenSCAD for an exact mesh of every part in view that
        doesn't have one yet, one part at a time in the background.

        An assembly is parts placed side by side, not booleaned
        together, so each part can be rendered on its own and the
        preview assembled from the results: bolt holes are really cut,
        every part keeps its own colour (a single STL of the whole
        document could carry only one, which is why a coloured document
        used to stay approximate), and a part is re-rendered only when
        its own contents change. Returns (exact, total) for the badge."""
        if not self.engine.available:
            return 0, 0
        from . import anchors
        env = anchors.doc_env(self.model)
        exact = total = 0
        for node in root.walk():
            if node.type != "component" or not node.children:
                continue
            if not mesh.needs_exact(node, env):
                continue        # already exact in the preview, or coloured
            key = mesh.exact_key(node, env, fn=self.model.effective_fn())
            if key is None:                 # holds a Linked copy: unkeyable
                continue
            total += 1
            if mesh.has_exact_mesh(key):
                exact += 1
            else:
                self.engine.request_part_render(
                    key, self.model.subtree_scad(node))
        return exact, total

    def _part_mesh_ready(self, key, tris):
        """One part finished rendering: keep its exact mesh and redraw.
        Parts now land several at a time (parallel renders, or straight
        from the disk cache on opening), so the redraw is coalesced:
        one preview rebuild for a burst, not one per part."""
        mesh.set_exact_mesh(key, tris)
        timer = getattr(self, "_part_refresh_timer", None)
        if timer is None:
            from PyQt5.QtCore import QTimer as _QTimer
            timer = self._part_refresh_timer = _QTimer(self)
            timer.setSingleShot(True)
            timer.setInterval(120)
            timer.timeout.connect(self._refresh_preview)
        if not timer.isActive():
            timer.start()

    def _refresh_preview(self):
        # a hidden collection's parts stay out of the views and the
        # exact render, never out of the document (part_collections)
        from . import part_collections
        with part_collections.hiding(self.model):
            self._refresh_preview_now()

    def _refresh_preview_now(self):
        fn = self.model.effective_fn()
        root, scad = self._render_scope()
        iso = root if root is not self.model.root else None
        exploding = self._explode["on"]
        plan = None
        with self._isolated_frame(iso):
            if exploding:
                from . import anchors, explode
                plan = explode.plan(
                    root, anchors.doc_env(self.model), fn,
                    self._explode["amount"], self._explode["mode"],
                    self._explode_selection(root))
                colored = plan.items
            else:
                colored = mesh.tessellate_colored(root, fn=fn)
            booleans = mesh.approximates(root)
        self._explode_plan = plan
        tris = [t for t, _c in colored]
        colors = [c for _t, c in colored]
        has_colors = any(c is not None for c in colors)
        exact, total = self._queue_part_renders(root)
        label = language.tr("built-in preview")
        if iso is not None:
            label += language.tr(" — Part: {name}").format(
                name=root.name)
        if total:
            label += language.tr(" — {exact}/{total} parts exact").format(
                exact=exact, total=total)
        if booleans and not self.engine.available:
            label += language.tr(" (booleans approximated)")
        if plan is not None:
            label += (language.tr(" — exploded")
                      if plan.group is not None
                      else language.tr(" — nothing to pull apart"))
        from . import heatmap_ui
        colors, label = heatmap_ui.apply(self, tris, colors, label)
        has_colors = has_colors or bool(self._heat_stats)
        self.view3d.set_mesh(tris, label,
                             colors if has_colors else None)
        if getattr(self, "_selected_ids", set()):
            self.view3d.set_highlight_mesh(self._highlight_tris())
            from . import cut_ghost      # the cut follows its edits
            cut_ghost.update(self)
        if tris and not self._fitted and not self.view3d.user_moved:
            self.view3d.fit()
            self._fitted = True
        # An exact render is a single STL with no colour, so it can only
        # carry one overall tint. Detect whether the *whole* model is one
        # colour (every face the same, none left uncoloured) — only then
        # may an exact render stand in for the built-in colour preview.
        seen = set(colors)
        uniform = len(seen) == 1 and None not in seen
        self._engine_color = next(iter(seen)) if uniform else None
        if self.engine.available and self.model.root.children:
            # No colours, or one overall colour: run the exact render (and
            # tint it if uniform) so booleans cut real holes. A model with
            # several colours keeps the built-in per-part colour preview,
            # since an STL cannot carry them — tinting it all one colour
            # would wrongly paint every part the same. An exploded view
            # is per-part too: one STL of the whole would land on top of
            # it with the parts back together.
            if exploding:
                self.engine.cancel()
            elif not has_colors or uniform:
                self.engine.request_render(scad())
            else:
                # A render requested a moment ago (before the document
                # was coloured) would land on top of the colour preview
                # and quietly wipe it — the "3D forgot my colours" bug.
                self.engine.cancel()

    def _add_reference_image(self):
        """A picture to model against, on the plane the 2D view shows,
        centred on the origin at the width the user gives."""
        from PyQt5.QtWidgets import QFileDialog, QInputDialog
        from . import refimage
        path, _filter = QFileDialog.getOpenFileName(
            self, language.tr("Reference image"), "",
            language.tr("Images (*.png *.jpg *.jpeg *.bmp *.gif *.webp)"))
        if not path:
            return
        ratio = refimage.aspect(path)
        if ratio is None:
            QMessageBox.warning(
                self, language.tr("Reference image"),
                language.tr("Could not read an image from {path}.")
                .format(path=path))
            return
        width, ok = QInputDialog.getDouble(
            self, language.tr("Reference image"),
            language.tr("Width on the plane ({unit}):")
            .format(unit=self._unit()), 100.0, 0.1, 1e6, 1)
        if not ok:
            return
        height = width * ratio
        self.model.add_reference_image(dict(
            path=path, plane=self.scene.plane, x=-width / 2,
            y=-height / 2, width=width, height=height, offset=0.0,
            opacity=0.5, visible=True))
        self.statusBar().showMessage(
            language.tr(
                "Reference image on the {plane} plane — the MCP tool "
                "set_reference_image can place and size it exactly.")
            .format(plane=self.scene.plane), 6000)

    def set_projection(self, name: str):
        """Perspective or orthographic 3D view, with the View menu's
        tick kept in step (an MCP client can change it too)."""
        self.view3d.set_projection(name)
        for act in self._proj_group.actions():
            act.setChecked(act.text() == self.view3d.projection)

    def _clear_said(self, items, clear, done, none):
        """A Clear command says what it did — with nothing to clear it
        used to do nothing visible at all (the ribbon inspection)."""
        had = bool(items)
        clear()
        text = done if had else none
        self.statusBar().showMessage(text, 4000)
        self.view3d.flash(text, 3000)

    def choose_segments(self):
        """Edit ▸ Common Segments: one $fn for every round object."""
        from PyQt5.QtWidgets import QInputDialog
        b = self.builder
        value, ok = QInputDialog.getInt(
            self, self.tr("Common segments ($fn)"),
            self.tr("Segments for every round object (0 = each its own):"),
            b.fn_spin.value() if b.fn_check.isChecked() else 0, 0, 512)
        if ok:
            if value >= 3:
                b.fn_spin.setValue(value)
            b.fn_check.setChecked(value >= 3)

    def set_vibe_model(self, on: bool):
        """Vibe Model: the object tree, Properties, the 2D sketch, the
        drawing tools and all of the main toolbar but file, undo and
        this toggle fold away and the 3D model fills the window — for
        building by talking to an assistant and watching the result.
        Toggling back restores the panels exactly as they were."""
        on = bool(on)
        self._left_column.setVisible(not on)
        self.view2d.setVisible(not on)
        from . import sketch_mode         # Fusion: one canvas at a time
        sketch_mode.after_vibe(self)
        # only the classic layout has the tool column (Fusion and
        # SolidWorks carry every tool on the ribbon): Vibe Model off once
        # brought it back in SolidWorks (the user)
        self._tools_bar.setVisible(
            not on and getattr(self, "_interface_style", "KherveCAD")
            not in ("Fusion", "SolidWorks"))
        for act in self._options_bar.actions():
            if act not in self._vibe_keep:
                act.setVisible(not on)
        if getattr(self, "ribbon", None) is not None:   # Fusion/SolidWorks
            self._ribbon_bar.setVisible(not on)
            if getattr(self, "_interface_style", "") == "Fusion":
                self._options_bar.setVisible(on)
        act = getattr(self, "_vibe_act", None)
        if act is not None and act.isChecked() != on:
            act.blockSignals(True)
            act.setChecked(on)
            act.blockSignals(False)
        self.statusBar().showMessage(
            "Vibe Model — describe the part to your assistant (AI menu) "
            "and watch it build; Ctrl+Shift+M brings the panels back."
            if on else "Panels back — edit by hand.", 6000)

    # --------------------------------------------------- cut through
    def _add_view_toggles(self):
        """The window's own switches on the two views' floating bars
        (viewnav.add_sketch_controls, viewbar3d.add_window_controls)."""
        from . import viewnav
        viewnav.add_sketch_controls(self, self.view2d.nav_bar)
        bar = getattr(self.view3d, "nav_bar", None)
        if bar is None:
            return
        # (Exploded View and Cut Through are on the ribbon and in the
        # View menu: off this bar since 2026-11-10, the user)
        from . import viewbar3d
        viewbar3d.add_window_controls(self)
        from . import quadview        # Top / Front / Right beside the 3D
        quadview.install(self)

    def _build_cut_menu(self, view_menu):
        """View ▸ Cut Through (cut_ui.py)."""
        from . import cut_ui
        cut_ui.build_menu(self, view_menu)

    def set_cut(self, on=True, axis=None, position=None, flip=None):
        """Cut Through on or off (and which axis, where, which half)."""
        from . import cut_ui
        cut_ui.set_cut(self, on, axis, position, flip)

    def _sync_cut(self):
        from . import cut_ui
        cut_ui.sync(self)

    # ------------------------------------------------- exploded view
    def _build_explode_menu(self, view_menu):
        """View ▸ Exploded View: on/off, how far, which way."""
        from . import explode
        menu = self._explode_menu = view_menu.addMenu(
            icons.icon("mdi.arrow-expand-all"), self.tr("E&xploded View"))
        self._explode_act = QAction(self.tr("&Explode the Assembly"), self,
                                    checkable=True)
        self._explode_act.setShortcut("Ctrl+Shift+X")
        self._explode_act.setStatusTip(self.tr(
            "Push every part away from the centre to show how the "
            "assembly goes together — the model itself does not move"))
        self._explode_act.triggered.connect(self._explode_clicked)
        menu.addAction(self._explode_act)
        menu.addSeparator()
        self._explode_amounts = QActionGroup(self)
        for amount in explode.AMOUNTS:
            act = QAction(
                self.tr("Distance {percent} %").format(
                    percent=int(round(amount * 100))),
                self, checkable=True)
            act.setData(amount)
            act.triggered.connect(
                lambda _=False, a=amount: self.set_explode(True, amount=a))
            self._explode_amounts.addAction(act)
            menu.addAction(act)
        menu.addSeparator()
        self._explode_modes = QActionGroup(self)
        for mode in explode.MODES:
            act = QAction(self.tr("Outwards (radial)") if mode == "Radial"
                          else self.tr("Along {axis}").format(axis=mode),
                          self, checkable=True)
            act.setData(mode)
            act.triggered.connect(
                lambda _=False, m=mode: self.set_explode(True, mode=m))
            self._explode_modes.addAction(act)
            menu.addAction(act)
        self._sync_explode_menu()

    def _explode_clicked(self, on):
        """The button / menu item: an exploded view of ONE part moves
        nothing, and the button stayed lit over a model that had not
        changed (2026-11-12) — say why on the view and switch it off."""
        self.set_explode(bool(on))
        plan = getattr(self, "_explode_plan", None)
        if on and (plan is None or plan.group is None):
            self.set_explode(False)
            message = language.tr(
                "Exploded View needs two or more parts — this model "
                "is one part.")
            self.statusBar().showMessage(message, 8000)
            self.view3d.flash(message)

    def _overlay_clicked(self, on):
        """Compare to Reference Image with no picture to compare to did
        nothing one could see: say what is missing."""
        if on and not getattr(self.model, "reference_images", None):
            self._overlay_act.setChecked(False)
            message = language.tr(
                "No reference image yet — add one first: View ▸ Add "
                "Reference Image…")
            self.statusBar().showMessage(message, 8000)
            self.view3d.flash(message)
            return
        self.view3d.set_overlay(bool(on))

    def _sync_explode_menu(self):
        if not hasattr(self, "_explode_act"):
            return
        state = self._explode
        self._explode_act.setChecked(state["on"])
        for act in self._explode_amounts.actions():
            act.setChecked(abs(float(act.data()) - state["amount"]) < 1e-9)
        for act in self._explode_modes.actions():
            act.setChecked(act.data() == state["mode"])

    def explode_state(self) -> dict:
        """{on, amount, mode} of the exploded view — plus, while it is
        on, the parts it pulled apart and the status-bar note."""
        state = dict(self._explode)
        plan = getattr(self, "_explode_plan", None)
        if state["on"] and plan is not None:
            state["note"] = plan.note
            state["parts"] = [part.name for part, _move in plan.pieces]
        return state

    def _explode_selection(self, root):
        """The selected nodes inside *root*: an exploded view pulls apart
        the assembly they belong to. Pictures (explode.showing) show the
        whole assembly whatever is selected."""
        ids = getattr(self, "_selected_ids", set())
        if not ids or getattr(self, "_explode_whole", False):
            return []
        return [n for n in root.walk() if n.id in ids]

    def set_explode(self, on=None, amount=None, mode=None):
        """Switch the exploded view and/or change how far and which
        way the parts move; the 3D view redraws at once."""
        from PyQt5.QtCore import QSettings
        from . import explode
        state = self._explode
        if on is not None:
            state["on"] = bool(on)
        if amount is not None:
            state["amount"] = max(0.0, float(amount))
        if mode is not None and mode in explode.MODES:
            state["mode"] = mode
        settings = QSettings("Kherve", "KherveCAD")
        settings.setValue("explode/amount", state["amount"])
        settings.setValue("explode/mode", state["mode"])
        self._sync_explode_menu()
        self._refresh_preview()
        plan = getattr(self, "_explode_plan", None)
        if not state["on"]:
            message = language.tr("Parts back together.")
        elif plan is None or plan.group is None:
            # say so: switching it on and seeing nothing move read as a
            # broken menu item
            message = plan.note if plan is not None else \
                language.tr("Nothing to pull apart.")
        else:
            message = language.tr(
                "Exploded view — {note}, {percent} %, {mode}; Ctrl+F "
                "frames it, Ctrl+Shift+X puts the parts back.").format(
                note=plan.note,
                percent=int(round(state['amount'] * 100)),
                mode=state['mode'].lower())
        self.statusBar().showMessage(message, 8000)

    def force_refresh(self):
        """Redraw everything from the object tree: drop the mesh caches
        and rebuild both views. The 3D pipeline is incremental (cached
        per Object, an exact render swapped in when it lands), so this
        is the way to make it start over when what is on screen looks
        stale."""
        mesh.clear_component_cache()
        self.scene.rebuild()
        self._refresh_preview()
        self.view3d.update()
        self.statusBar().showMessage(
            language.tr("Redrew both views from the object tree."), 3000)

    def _render_now(self):
        if self.engine.available:
            self.engine.request_render(self._render_scope()[1]())
            self.statusBar().showMessage(
                language.tr("Rendering with OpenSCAD…"), 2000)
        else:
            self._refresh_preview()
            self.statusBar().showMessage(
                language.tr("OpenSCAD not found — using built-in "
                            "preview."), 4000)

    def _engine_mesh(self, tris):
        color = getattr(self, "_engine_color", None)
        colors = [color] * len(tris) if color else None
        from . import heatmap_ui
        colors, label = heatmap_ui.apply(self, tris, colors, "OpenSCAD")
        self.view3d.set_mesh(tris, label, colors)
        self.builder.set_engine_errors({})

    def _engine_failed(self, stderr):
        """Map OpenSCAD compiler errors back to the offending nodes
        (they turn red in the tree and the code tab)."""
        import re
        errors = {}
        for line in stderr.splitlines():
            if "ERROR" not in line and "WARNING" not in line.upper():
                continue
            match = re.search(r"line (\d+)", line)
            if match is None:
                continue
            node = self.model.node_at_line(int(match.group(1)) - 1)
            if node is not None and node.parent is not None:
                errors.setdefault(
                    node.id,
                    "OpenSCAD: " + line.split("ERROR:")[-1]
                    .split("WARNING:")[-1].strip())
        self.builder.set_engine_errors(errors)
        first = next((l for l in stderr.splitlines() if "ERROR" in l),
                     stderr.splitlines()[-1] if stderr else "failed")
        self.statusBar().showMessage(f"OpenSCAD: {first}", 6000)

    def _engine_busy(self, busy):
        self._refresh_engine_label(busy)

    def _locate_openscad(self):
        path, _ = QFileDialog.getOpenFileName(
            self, language.tr("Locate the OpenSCAD executable"))
        if not path:
            return
        set_openscad_path(path)
        self.engine.refresh_binary()
        self._refresh_engine_label()
        self._refresh_preview()

    # ---------------------------------------------------- recent files
    _MAX_RECENT = 12

    def _recent_files(self) -> list:
        from PyQt5.QtCore import QSettings
        val = QSettings("Kherve", "KherveCAD").value("recent_files", [])
        if isinstance(val, str):            # a one-item list comes back as str
            val = [val]
        return [str(x) for x in (val or [])]

    def _set_recent_files(self, files):
        from PyQt5.QtCore import QSettings
        QSettings("Kherve", "KherveCAD").setValue("recent_files", files)
        if getattr(self, "_recent_combo", None) is not None:
            self._recent_combo.refresh()

    def _add_recent(self, path):
        if not path:
            return
        path = str(Path(path))
        files = [f for f in self._recent_files() if f != path]
        files.insert(0, path)
        del files[self._MAX_RECENT:]
        self._set_recent_files(files)

    def _forget_recent(self, path):
        path = str(Path(path))
        self._set_recent_files(
            [f for f in self._recent_files() if str(Path(f)) != path])

    def _short_path(self, path) -> str:
        p = Path(path)
        parent = str(p.parent)
        home = str(Path.home())
        if parent.startswith(home):
            parent = "~" + parent[len(home):]
        parent = parent.replace("\\", "/")
        if len(parent) > 40:
            parent = parent[:18] + "…" + parent[-20:]
        return f"{p.name}    {parent}"

    def _rebuild_recent_menu(self):
        self.recent_menu.clear()
        files = self._recent_files()
        if not files:
            none = self.recent_menu.addAction("(no recent files)")
            none.setEnabled(False)
            return
        for i, path in enumerate(files):
            accel = f"&{i + 1}" if i < 9 else f"{i + 1}"
            shown = self._short_path(path).replace("&", "&&")
            act = self.recent_menu.addAction(f"{accel}  {shown}")
            act.setToolTip(path)
            act.setEnabled(Path(path).exists())
            act.triggered.connect(
                lambda _=False, p=path: self._open_path(p))
        self.recent_menu.addSeparator()
        self.recent_menu.addAction("&Clear Recent Files",
                                   self._clear_recent)

    def _clear_recent(self):
        self._set_recent_files([])
        self._rebuild_recent_menu()

    # ------------------------------------------------------------ files
    def new_document(self):
        if not self._confirm_discard():
            return
        self.model.clear()
        self._path = None
        self._dirty = False
        self._fitted = False
        self.view3d.user_moved = False        # fresh document, frame it
        self.builder.show_overview()          # the explorer, no Object
        from . import options_more            # the default template
        options_more.new_document(self)
        self._dirty = False
        self._update_title()

    def new_dialog(self):
        """File ▸ New: the Welcome window — New Part / Assembly /
        Drawing, Open, Recent Documents (SolidWorks'). new_document()
        stays the plain "clear everything" the window's code calls."""
        from . import welcome
        return welcome.show_welcome(self)

    def new_window(self):
        """Open a second, independent KherveCAD window (empty document)."""
        win = MainWindow()
        MainWindow._windows.append(win)       # keep it alive
        # offset it a little so it doesn't sit exactly on this one
        win.move(self.x() + 40, self.y() + 40)
        win.show()
        win.raise_()
        from .tool_panel import activate as activate_window
        activate_window(win)
    def open_file(self):
        recent = self._recent_files()
        start = str(Path(recent[0]).parent) if recent else ""
        path, _ = QFileDialog.getOpenFileName(
            self, language.tr("Open"), start,
            language.tr(
                "All supported (*.kcad *.scad *.stl *.obj *.off "
                "*.3mf *.step *.stp *.iges *.igs *.3dm *.brep);;"
                "KherveCAD document (*.kcad);;OpenSCAD program "
                "(*.scad);;Mesh (*.stl *.obj *.off *.3mf);;"
                "CAD file (*.step *.stp *.iges *.igs *.3dm *.brep)")
            .replace("*.brep);;", "*.brep *.cif);;", 1)
            + ";;" + language.tr("Crystal structure (*.cif)"))
        if not path:
            return
        self.open_any(path)

    def open_any(self, path):
        """Open or import a file by extension — .kcad opens, .scad
        imports (as objects, or a raw block), and mesh files
        (.stl/.obj/.off/.3mf) import as a mesh. Used by File > Open and
        by drag-and-drop."""
        from .engine import MESH_EXTS
        from . import cadexchange
        ext = Path(path).suffix.lower()
        if ext == ".kcad":
            self._open_path(path)
        elif ext in (".scad", ".csg"):          # .csg: OpenSCAD's export
            if not self._confirm_discard():
                return
            self._import_scad_path(path)
        elif ext in MESH_EXTS:
            self._import_mesh_path(path)
        elif ext in (".svg", ".dxf"):
            self._import_drawing_path(path)
        elif ext == ".dat":
            self._import_surface_path(path)
        elif ext in (".tif", ".tiff"):        # an image stack -> a solid
            from . import tiffstack_ui
            tiffstack_ui.import_dialog(self, [path])
        elif ext == ".cif":                   # a crystal structure
            from . import crystal_build
            try:
                crystal_build.build_crystal(
                    self, {"path": path, "build": "unit_cell"})
            except crystal_build.BuildError as exc:
                QMessageBox.warning(self, APP_NAME, str(exc))
        elif ext in cadexchange.CAD_EXTS:
            from . import cadexchange_ui
            cadexchange_ui.import_cad(self, path)
        else:
            QMessageBox.warning(
                self, APP_NAME,
                language.tr(
                    "KherveCAD can open .kcad, .scad, .csg, mesh files "
                    "(.stl/.obj/.off/.3mf/.amf/.glb), CAD files "
                    "(.step/.iges/.3dm/.brep), 2D drawings "
                    "(.svg/.dxf), height maps (.dat) and TIFF image "
                    "stacks (.tif) — not {ext}.").format(ext=ext or language.tr("this type")))

    # ------------------------------------------------------ drag & drop
    _DROP_EXTS = (".kcad", ".scad", ".csg", ".stl", ".obj", ".off", ".3mf",
                  ".amf", ".svg", ".dxf", ".dat", ".step", ".stp",
                  ".iges", ".igs", ".3dm", ".brep", ".cif", ".tif",
                  ".tiff")

    def _dropped_file(self, event):
        """The first supported local file in a file drag, or None."""
        md = event.mimeData()
        if not md.hasUrls():
            return None
        for url in md.urls():
            p = url.toLocalFile()
            if p and p.lower().endswith(self._DROP_EXTS):
                return p
        return None

    def dragEnterEvent(self, event):
        if self._dropped_file(event):
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        if self._dropped_file(event):
            event.acceptProposedAction()

    def dropEvent(self, event):
        path = self._dropped_file(event)
        if path:
            event.acceptProposedAction()
            self.open_any(path)

    def _open_path(self, path, confirm=True):
        """Load *path* into the model (shared by Open... and Recent)."""
        if confirm and not self._confirm_discard():
            return
        if not Path(path).exists():
            QMessageBox.warning(
                self, APP_NAME,
                language.tr("File no longer exists:\n{path}")
                .format(path=path))
            self._forget_recent(path)
            return
        try:
            document.load_kcad(self.model, path)
        except Exception as exc:
            QMessageBox.warning(
                self, APP_NAME,
                language.tr("Could not open:\n{exc}").format(exc=exc))
            return
        self._path = path
        self._dirty = False
        self._fitted = False
        self.model.reset_history()            # undo stops at the file
        self.view3d.user_moved = False        # fresh document, frame it
        self._add_recent(path)
        # the explorer of every assembly and Object, none of them open
        # (the last document's active Object was kept by NAME)
        self.builder.show_overview()
        self.view3d.fit()
        self._update_title()

    def _flush_blueprint(self):
        """An edit still waiting in the Blueprint's Properties goes into
        the document before it is saved or the window closes."""
        board = getattr(self, "_blueprint", None)
        if board is not None:
            board.flush_pending()

    def save_file(self):
        self._flush_blueprint()
        if self._path is None:
            self.save_file_as()
            return
        try:
            document.save_kcad(self.model, self._path)
        except Exception as exc:
            QMessageBox.warning(
                self, APP_NAME,
                language.tr("Could not save:\n{exc}").format(exc=exc))
            return
        self._dirty = False
        self._add_recent(self._path)
        from . import welcome_thumb
        welcome_thumb.save_from_window(self, self._path)  # Recent card
        self._update_title()
        from .user_library_dialog import design_saved
        kept = design_saved(self, self._path)
        if kept:
            self.statusBar().showMessage(
                language.tr(
                    "Saved — and kept in My Library ▸ {section}")
                .format(section=kept['section']), 6000)

    def save_file_as(self):
        recent = self._recent_files()
        start = str(Path(recent[0]).parent) if recent else ""
        path, _ = QFileDialog.getSaveFileName(
            self, language.tr("Save As"), start,
            language.tr("KherveCAD document (*.kcad)"))
        if not path:
            return
        if not path.lower().endswith(".kcad"):
            path += ".kcad"
        self._path = path
        self.save_file()

    def _show_in_explorer(self):
        """Reveal the current document in the OS file manager."""
        if not self._path:
            QMessageBox.information(
                self, APP_NAME,
                language.tr(
                    "Save the document first — there is no file to "
                    "show yet."))
            return
        import subprocess
        import sys
        path = Path(self._path)
        try:
            if sys.platform == "win32":
                subprocess.Popen(["explorer", "/select,", str(path)])
            elif sys.platform == "darwin":
                subprocess.Popen(["open", "-R", str(path)])
            else:
                subprocess.Popen(["xdg-open", str(path.parent)])
        except Exception as exc:
            QMessageBox.warning(
                self, APP_NAME,
                language.tr("Could not open the file manager:\n{exc}")
                .format(exc=exc))

    # -------------------------------------------------------------- git
    def _git_ready(self):
        """The document's repo dir, after ensuring it is saved and that
        pygit2 is available. Returns the Path, or None (with a message)
        when Git can't proceed."""
        from . import git_backend
        if not git_backend.is_available():
            QMessageBox.warning(
                self, APP_NAME,
                language.tr(
                    "Git support needs the 'pygit2' package, which "
                    "isn't installed.\n\n    pip install pygit2"))
            return None
        if self._path is None:
            self.save_file_as()
            if self._path is None:
                return None
        return Path(self._path).parent

    def _git_commit(self):
        """Save, then snapshot the current document as a git commit."""
        repo_dir = self._git_ready()
        if repo_dir is None:
            return
        self.save_file()
        from PyQt5.QtWidgets import QInputDialog
        from . import git_backend
        stem = Path(self._path).stem
        message, ok = QInputDialog.getText(
            self, language.tr("Commit"), language.tr("Commit message:"),
            text=language.tr("Update {name}")
            .format(name=Path(self._path).name))
        if not ok or not message.strip():
            return
        oid = git_backend.commit_all(repo_dir, message.strip(),
                                     file_stem=stem)
        if oid:
            self.statusBar().showMessage(
                language.tr("Committed {sha} on {branch}").format(
                    sha=oid[:8],
                    branch=git_backend.current_branch(repo_dir) or '?'),
                5000)
        else:
            self.statusBar().showMessage(
                language.tr(
                    "Nothing to commit — no changes since the last "
                    "commit."), 5000)

    def _git_push(self):
        repo_dir = self._git_ready()
        if repo_dir is None:
            return
        from . import git_backend
        if not git_backend.get_remotes(repo_dir):
            if QMessageBox.question(
                    self, APP_NAME,
                    language.tr(
                        "No remote is configured. Connect to GitHub / "
                        "GitLab now?")) == QMessageBox.Yes:
                self._git_connect()
            return
        branch = git_backend.current_branch(repo_dir) or "main"
        ok, message = git_backend.push(repo_dir, "origin", branch)
        (QMessageBox.information if ok
         else QMessageBox.warning)(self, APP_NAME, message)

    def _git_pull(self):
        repo_dir = self._git_ready()
        if repo_dir is None:
            return
        from . import git_backend
        ok, message = git_backend.pull(repo_dir, "origin")
        (QMessageBox.information if ok
         else QMessageBox.warning)(self, APP_NAME, message)

    def _git_connect(self):
        repo_dir = self._git_ready()
        if repo_dir is None:
            return
        from PyQt5.QtWidgets import QInputDialog
        from . import git_backend
        current = dict(git_backend.get_remotes(repo_dir)).get("origin", "")
        url, ok = QInputDialog.getText(
            self, language.tr("Connect to GitHub / GitLab"),
            language.tr(
                "Remote URL for 'origin'\n"
                "(e.g. https://github.com/you/repo.git):"), text=current)
        if not ok or not url.strip():
            return
        if git_backend.set_remote(repo_dir, "origin", url.strip()):
            self.statusBar().showMessage(
                language.tr(
                    "Remote 'origin' configured — use Git > Push."), 5000)
        else:
            QMessageBox.warning(self, APP_NAME,
                                language.tr("Could not set the remote."))

    def open_library(self):
        """Non-modal: the library stays open while you keep editing."""
        if getattr(self, "_library_dialog", None) is None:
            from .library import PartLibraryDialog
            self._library_dialog = PartLibraryDialog(self.model, self)
            self._library_dialog.part_inserted.connect(
                self._part_inserted)
        self._library_dialog.show()
        self._library_dialog.raise_()
        from .tool_panel import activate as activate_window
        activate_window(self._library_dialog)
    def _part_inserted(self, node):
        self.builder.tree.select_nodes([])
        if not self.view3d.user_moved:        # don't jump a view you set
            self.view3d.fit()

    def import_scad(self):
        if not self._confirm_discard():
            return
        path, _ = QFileDialog.getOpenFileName(
            self, language.tr("Import OpenSCAD"), "",
            language.tr("OpenSCAD program (*.scad)"))
        if not path:
            return
        self._import_scad_path(path)

    def _import_scad_path(self, path):
        from . import mesh, scadparse
        try:
            warnings = scadparse.import_scad(self.model, path)
        except Exception as exc:
            # KherveCAD couldn't parse it into objects at all (e.g. it
            # uses vector .x/.y, ranges, custom modules). Offer the raw
            # OpenSCAD block so the file still opens and renders.
            reason = language.tr(
                "KherveCAD couldn't read this file as editable "
                "objects:\n{exc}").format(exc=exc)
            if not self._offer_scad_raw(path, reason):
                QMessageBox.warning(
                    self, APP_NAME,
                    language.tr("Could not import:\n{exc}")
                    .format(exc=exc))
            return
        # Parsed, but a file built on custom modules/functions comes in
        # empty — offer the raw block for that case too.
        empty = not mesh.tessellate(self.model.root,
                                    fn=self.model.effective_fn())
        advanced = any("not supported" in w or "unsupported" in w
                       for w in warnings)
        if empty and advanced:
            reason = language.tr(
                "This file is built from custom OpenSCAD "
                "modules/functions that KherveCAD can't turn into "
                "editable objects, so the object tree is empty.")
            if self._offer_scad_raw(path, reason):
                return
        # the imported program's loose geometry lands as ONE part in
        # the Main assembly, edited in the Object tab like any other
        # part; module-defined Objects and instances keep their shape
        self.model.enclose_import_as_part(Path(path).stem)
        self._path = None                     # imported: save as .kcad
        self._dirty = True
        self._fitted = False
        self.view3d.user_moved = False        # fresh document, frame it
        self._add_recent(path)                # re-openable from Recent
        self.view3d.fit()
        self._update_title()
        if warnings:
            QMessageBox.information(
                self, APP_NAME,
                language.tr("Imported with limitations:\n- ")
                + "\n- ".join(warnings[:12])
                + ("\n…" if len(warnings) > 12 else ""))

    def _offer_scad_raw(self, path, reason):
        """Ask whether to load *path* as a raw OpenSCAD block; do it and
        return True if the user accepts."""
        note = "" if self.engine.available else language.tr(
            "\n\n(OpenSCAD isn't detected — set it via Edit > Locate "
            "OpenSCAD to render it.)")
        answer = QMessageBox.question(
            self, APP_NAME,
            reason + language.tr(
                "\n\nLoad the whole file as a raw OpenSCAD block? It "
                "renders through the OpenSCAD engine and is editable "
                "as text in the Code tab (not as objects).") + note,
            QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
        if answer == QMessageBox.Yes:
            self._load_scad_raw(path)
            return True
        return False

    def _load_scad_raw(self, path):
        """Replace the document with a single raw-OpenSCAD node holding
        the file's text — for programs KherveCAD can't model as a tree."""
        from .model import CadNode
        text = Path(path).read_text(encoding="utf-8")
        root = CadNode("root")
        root.add(CadNode("scad_raw", Path(path).stem, dict(code=text)))
        self.model.root = root
        self.model.structure_changed.emit()
        self._path = None
        self._dirty = True
        self._fitted = False
        self.view3d.user_moved = False
        self._add_recent(path)
        self._update_title()
        if self.engine.available:
            self._render_now()

    def import_drawing(self):
        path, _ = QFileDialog.getOpenFileName(
            self, language.tr("Import 2D drawing"), "",
            language.tr("2D drawing (*.svg *.dxf);;SVG (*.svg);;"
                        "DXF (*.dxf)"))
        if path:
            self._import_drawing_path(path)

    def _import_drawing_path(self, path):
        """An SVG / DXF as an import_2d shape in a new Object, extruded
        (OpenSCAD's import() gives a 2D shape; a flat part is useless
        in an assembly, so it arrives as a 3 mm plate to adjust)."""
        stem = Path(path).stem
        comp = self.model.new_component(stem)
        extrude = self.model.add_node("linear_extrude", dict(
            height=3.0, twist=0.0, scale=1.0, center=False, segments=0),
            parent=comp, name=f"Extrude {stem}")
        node = self.model.add_node("import_2d", dict(
            path=path, x=0.0, y=0.0, center=False, dpi=72.0, layer="",
            id="", segments=32), parent=extrude, name=f"{stem} drawing")
        self.builder.tree.select_nodes([comp])
        if not self.view3d.user_moved:
            self.view3d.fit()
        self.statusBar().showMessage(
            language.tr(
                "Imported {name} as a 3 mm extrusion — select the "
                "drawing to set its layer, DPI or centre, or the "
                "extrude to change the height.")
            .format(name=Path(path).name), 10000)
        return node

    def import_surface(self):
        path, _ = QFileDialog.getOpenFileName(
            self, language.tr("Import height map"), "",
            language.tr(
                "Height map (*.dat *.png *.jpg *.jpeg);;"
                "Heights (*.dat);;Picture (*.png *.jpg *.jpeg)"))
        if path:
            self._import_surface_path(path)

    def _import_surface_path(self, path):
        """A .dat matrix or a picture as a surface() in a new Object."""
        stem = Path(path).stem
        comp = self.model.new_component(stem)
        node = self.model.add_node("surface", dict(
            file=path, center=True, invert=False, convexity=1),
            parent=comp, name=f"{stem} surface")
        self.builder.tree.select_nodes([comp])
        if not self.view3d.user_moved:
            self.view3d.fit()
        self.statusBar().showMessage(
            language.tr(
                "Imported {name} as a surface — one cell per value or "
                "pixel, heights 0 to 100 for a picture: wrap it in a "
                "Scale or Resize to size it.")
            .format(name=Path(path).name), 10000)
        return node

    def import_stl(self):
        path, _ = QFileDialog.getOpenFileName(
            self, language.tr("Import mesh"), "",
            language.tr(
                "Mesh (*.stl *.obj *.off *.3mf *.glb);;STL (*.stl);;"
                "Wavefront OBJ (*.obj);;OFF (*.off);;3MF (*.3mf);;"
                "glTF binary (*.glb)"))
        if not path:
            return
        self._import_mesh_path(path)

    def _import_mesh_path(self, path):
        # an OBJ or GLB made of named parts (groups, materials, nodes)
        # comes in like a STEP file: one Object, a coloured group per part
        ext0 = Path(path).suffix.lower()
        if ext0 in (".obj", ".glb"):
            from . import cadexchange_ui, gltf_parts, units
            try:
                parts = gltf_parts.read_parts(path)
            except (ValueError, OSError, KeyError, IndexError):
                parts = []
            if len(parts) > 1:
                comp = cadexchange_ui.place_parts(
                    self.model, str(path), parts, units.to_mm(self.model.unit))
                self.builder.tree.select_nodes([comp])
                if not self.view3d.user_moved:
                    self.view3d.fit()
                self.statusBar().showMessage(
                    cadexchange_ui.summary(parts, self.model.unit), 12000)
                return comp
        # OpenSCAD's import() renders STL/OFF/3MF but not OBJ, so convert
        # an OBJ to a sibling STL (from the same triangles the preview
        # uses) and point the node at that, so the exact render works too.
        use_path, note = path, ""
        ext = Path(path).suffix.lower()
        if ext in (".obj", ".glb"):
            from .engine import parse_mesh, write_stl
            tris = parse_mesh(path)
            if tris:
                stl_path = Path(path).with_name(
                    Path(path).stem + f"_from_{ext[1:]}.stl")
                try:
                    write_stl(tris, str(stl_path), Path(path).stem)
                    use_path = str(stl_path)
                    note = language.tr(
                        " (converted to {name} to render)").format(
                        name=stl_path.name)
                except OSError:
                    pass                     # fall back to the .obj path
        # an imported mesh arrives as one Object holding the whole
        # structure — it moves, snaps and lists as a single part
        comp = self.model.new_component(Path(path).stem)
        node = self.model.add_node("stl_import", dict(path=use_path),
                                   parent=comp,
                                   name=f"{Path(path).stem} mesh")
        self.builder.tree.select_nodes([comp])
        if not self.view3d.user_moved:
            self.view3d.fit()
        # the size first: an STL has no units, and a part drawn in
        # inches or metres is only obviously wrong once it is measured
        from .meshimport import size_text
        self.statusBar().showMessage(
            language.tr(
                "Imported {name}{size}{note} — right-click ▸ "
                "Imported mesh to centre it, stand it on the floor or "
                "fix its units.").format(
                name=Path(path).name,
                size=size_text(node, unit=self.model.unit), note=note),
            12000)

    def export_scad(self):
        suggestion = str(Path(self._path).with_suffix(".scad")) \
            if self._path else ""
        path, _ = QFileDialog.getSaveFileName(
            self, language.tr("Export OpenSCAD"), suggestion,
            language.tr("OpenSCAD program (*.scad)"))
        if not path:
            return
        if not path.lower().endswith(".scad"):
            path += ".scad"
        try:
            document.export_scad(self.model, path)
        except Exception as exc:
            QMessageBox.warning(
                self, APP_NAME,
                language.tr("Could not export:\n{exc}").format(exc=exc))

    def export_stl(self):
        # the Object tab exports what it shows: the active Object alone,
        # at its own origin, named after it
        iso = self.builder.isolated_component()
        suggestion = str(Path(self._path).with_suffix(".stl")) \
            if self._path else ""
        if iso is not None:
            stem = "".join(c if c.isalnum() or c in " -_" else "_"
                           for c in iso.name).strip() or "object"
            folder = Path(self._path).parent if self._path else Path.home()
            suggestion = str(folder / f"{stem}.stl")
        path, _ = QFileDialog.getSaveFileName(
            self, language.tr("Export STL"), suggestion,
            language.tr("STL mesh (*.stl)"))
        if not path:
            return
        if not path.lower().endswith(".stl"):
            path += ".stl"
        factor = self._export_scale()
        if factor is None:
            return
        scope = iso if iso is not None else self.model.root
        with self._isolated_frame(iso):
            if self.engine.available:
                code = (self.model.subtree_scad(iso) if iso is not None
                        else self.model.to_scad())
                error = self.engine.export_stl(code, path)
                if error:
                    QMessageBox.warning(
                        self, APP_NAME,
                        language.tr("OpenSCAD export failed:\n{error}")
                        .format(error=error))
                    return
            else:
                from .engine import write_stl
                write_stl(mesh.tessellate(scope), path)
        if factor != 1.0:
            units.scale_mesh_file(path, factor)
        from . import options_more
        if options_more.get("stl_y_up"):
            options_more.y_up_stl(path)
        if iso is not None:
            self.statusBar().showMessage(
                language.tr("Exported {name} alone to {path}").format(
                    name=iso.name, path=path), 8000)
        if not self.engine.available and mesh.approximates(scope):
            QMessageBox.information(
                self, APP_NAME,
                language.tr(
                    "Exported with the built-in tessellator: booleans "
                    "are approximated. Install OpenSCAD for exact "
                    "geometry."))

    def _export_scale(self):
        from . import units_ui
        return units_ui.export_scale(self)

    def publish_to_printables(self):
        """Build the Printables upload bundle for the open model."""
        from .printables import PublishDialog
        PublishDialog(self).exec_()

    def open_blueprint(self):
        """File ▸ Blueprint… — the 2D engineering drawing window."""
        from .blueprint import open_blueprint
        return open_blueprint(self)

    def open_bom(self):
        """File ▸ Bill of Materials… — the BOM window."""
        from .bom_window import open_bom
        return open_bom(self)

    def open_pid(self):
        """File ▸ P&ID… — the process and instrumentation diagram."""
        from .pid_window import open_pid
        return open_pid(self)

    def _drawing_edited(self):
        """The Blueprint sheet lives in the document: an edit to it is
        an unsaved change (no preview to rebuild)."""
        if self.model.drawing is not None:
            self._dirty = True
            self._update_title()

    # -------------------------------------------------------------- MCP
    def mcp_bridge(self):
        """The MCP bridge for this window, created on first use."""
        if getattr(self, "_mcp_bridge", None) is None:
            from PyQt5.QtCore import QSettings
            from .mcp_bridge import (ACCESS_LEVELS, DEFAULT_ACCESS,
                                     McpBridge)
            self._mcp_bridge = McpBridge(self)
            level = QSettings("Kherve", "KherveCAD").value(
                "mcp/access", DEFAULT_ACCESS)
            self._mcp_bridge.set_access(
                level if level in ACCESS_LEVELS else DEFAULT_ACCESS)
            self._mcp_bridge.tool_invoked.connect(
                lambda name, _s: self.statusBar().showMessage(
                    language.tr("MCP: {name}").format(name=name), 3000))
        return self._mcp_bridge

    def start_mcp_if_enabled(self):
        """Re-open the bridge when the user left it on last session."""
        from PyQt5.QtCore import QSettings
        if QSettings("Kherve", "KherveCAD").value(
                "mcp/enabled", False, type=bool):
            self.mcp_bridge().start()

    def _open_photo3d(self):
        """AI ▸ Mesh from Photo…: one picture -> a generated surface,
        imported as a mesh part (photo3d_dialog.py)."""
        from .photo3d_dialog import open_photo3d
        open_photo3d(self)

    def _open_mcp_dialog(self):
        """Open the MCP server control panel (non-modal)."""
        from .mcp_dialog import McpServerDialog
        dlg = McpServerDialog(self.mcp_bridge(), self)
        dlg.setAttribute(Qt.WA_DeleteOnClose)
        dlg.show()

    # ------------------------------------------------------------- misc
    def _update_title(self):
        name = Path(self._path).name if self._path \
            else language.tr("Untitled")
        # `use <...>` resolves beside the open document, as in OpenSCAD
        from . import scadlib
        scadlib.DOCUMENT_DIR = str(Path(self._path).parent) \
            if self._path else None
        star = "*" if self._dirty else ""
        self.setWindowTitle(f"{star}{name} — {SHORT_NAME} v{__version__}")
        label = getattr(self, "_file_label", None)
        if label is not None:
            if self._path:
                # the name only, to keep the bar narrow; the full path is
                # in the tooltip
                label.setText(language.tr("File: {star}{path}").format(
                    star=star, path=Path(self._path).name))
                label.setToolTip(str(self._path))
            else:
                label.setText(language.tr(
                    "File: {star}Untitled (not saved)").format(star=star))
                label.setToolTip("")

    def _confirm_discard(self) -> bool:
        if not self._dirty:
            return True
        answer = QMessageBox.question(
            self, APP_NAME, language.tr("Discard unsaved changes?"),
            QMessageBox.Discard | QMessageBox.Cancel)
        return answer == QMessageBox.Discard

    def closeEvent(self, event):
        self._flush_blueprint()             # so the unsaved check sees it
        if self._confirm_discard():
            # The bridge holds a listening socket and an endpoint file
            # naming this process; both have to go with the window.
            if getattr(self, "_mcp_bridge", None) is not None:
                self._mcp_bridge.stop()
            # an OpenSCAD render still running must not outlive the
            # window that asked for it
            self.engine.shutdown()
            # the corner sketch's off-screen twin view goes too
            mini = getattr(self, "_sketch_mini2d", None)
            twin = getattr(mini, "_twin_view", None)
            if twin is not None:
                twin.close()
            # a tool window (Extrude's) goes with it: one left open past
            # its window crashed PyQt's clean-up at exit
            view = getattr(self, "view3d", None)
            tool = getattr(view, "edit_tool", None)
            if tool is not None and hasattr(tool, "exit"):
                try:
                    tool.exit()
                except Exception:              # pragma: no cover
                    pass
            from . import extrude_panel
            extrude_panel.close(self)
            if self in MainWindow._windows:    # let a closed window GC
                MainWindow._windows.remove(self)
            event.accept()
        else:
            event.ignore()

    def _user_guide(self):
        from .userguide import show_user_guide
        show_user_guide(self)

    def _about(self):
        import sys

        from PyQt5.QtCore import PYQT_VERSION_STR, QT_VERSION_STR

        def _ver(mod):
            try:
                return __import__(mod).__version__
            except Exception:
                return "—"

        engine = getattr(self, "engine", None)
        scad_path = getattr(engine, "binary", None) or getattr(
            engine, "openscad_path", None)
        engine_line = (f"OpenSCAD engine: <b>{scad_path}</b>"
                       if scad_path else
                       "OpenSCAD not found — using the built-in preview "
                       "tessellator")

        box = QMessageBox(self)
        box.setWindowTitle(f"About {SHORT_NAME}")
        box.setIconPixmap(icons.app_icon().pixmap(64, 64))
        box.setTextFormat(Qt.RichText)
        box.setText(
            f"<h2 style='margin-bottom:0'>"
            f"<span style='color:#3776ab'>k</span>"
            f"<span style='color:#e07b39'>CAD</span></h2>"
            f"<p style='color:gray;margin-top:2px'>KherveCAD &middot; "
            f"v{__version__}</p>"
            f"<p>An easy-to-use CAD program with <b>OpenSCAD as the "
            f"engine</b>: the model is a tree of objects &mdash; 2D shapes, "
            f"3D primitives, extrusions, transforms and booleans &mdash; that "
            f"maps one-to-one to an OpenSCAD program.</p>"
            f"<p style='color:gray'>{engine_line}.</p>"
            f"<hr>"
            f"<p><b>Created by Gwilherm Kerherve</b><br>"
            f"Imperial College London<br>"
            f"<a href='https://github.com/gkerherve'>github.com/gkerherve</a>"
            f"</p>"
            f"<p>Part of the <b>Kherve</b> family of native scientific "
            f"apps &mdash; KherveFitting (XPS curve fitting), KherveSheet "
            f"(spreadsheets), KherveBook (notebooks), KhervePDF, KherveDOC "
            f"and KhervePaint.</p>"
            f"<hr>"
            f"<p style='color:gray'><b>Built with</b> "
            f"Python {sys.version.split()[0]}, Qt {QT_VERSION_STR}, "
            f"PyQt5 {PYQT_VERSION_STR}, qtawesome {_ver('qtawesome')}.</p>"
            f"<p>Copyright &copy; 2026 Gwilherm Kerherve — licensed under "
            f"the <a href='https://www.gnu.org/licenses/gpl-3.0.html'>"
            f"GNU GPL v3.0</a>.</p>")
        box.exec_()
