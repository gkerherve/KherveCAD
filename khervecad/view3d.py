"""3D preview — software-rendered shaded viewer.

Bottom-right frame of the main window. Renders a triangle mesh with a
painter's-algorithm rasteriser (no OpenGL dependency): orbit with the
left mouse button, pan with the right/middle button, zoom with the
wheel. The mesh comes from the OpenSCAD engine when available, or
from the built-in tessellator otherwise; a badge in the corner says
which one produced it.

Copyright (C) 2026 Gwilherm Kerherve

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.
"""

import math

#: how much of the view a fitted part fills (Zoom to fit, 2026-12-14)
FIT_MARGIN = 0.75
import threading
import time

from PyQt5.QtCore import (QEvent, QPointF, QRectF, QSettings, Qt, QTimer,
                          pyqtSignal)
from PyQt5.QtGui import (QColor, QImage, QPainter, QPainterPath, QPen,
                         QPolygonF)
from PyQt5.QtWidgets import (QGridLayout, QLabel, QSlider, QToolButton,
                             QWidget)

from . import bsp as bsp_mod
from . import glrender
from . import language
from .cut_ui import CutBar

_SETTINGS = ("Kherve", "KherveCAD")

#: 3D render styles: how each face's shade becomes a colour.
RENDER_STYLES = ["Shaded", "Matte", "Clay", "Toon", "Brushed metal",
                 "Gold", "Copper", "Wireframe", "X-ray"]

#: how the camera maps depth: perspective (things shrink with distance)
#: or orthographic (parallel rays, true proportions — the way Blender's
#: numpad-5 view lines a model up against a reference).
PROJECTIONS = ["Perspective", "Orthographic"]

#: a color node's material (model.MATERIALS) -> how its faces shade.
#: A material wins over the global render style, except Wireframe and
#: X-ray, which exist to see through everything.
MATERIAL_STYLES = {
    "Plastic": "Shaded", "Metal": "Brushed metal", "Matte": "Matte",
    "Clay": "Clay", "Glass": "Glass", "Rubber": "Rubber", "Skin": "Skin",
    "Gold": "Gold", "Copper": "Copper", "Emissive": "Emissive",
    # surfaces: textured by the OpenGL shader (glrender.SURFACES)
    **{name: name for name in glrender.SURFACES},
}

SURFACE_STYLES = set(glrender.SURFACES)

#: what a part with no colour of its own wears (2026-10-31, the user:
#: "the colour of the box usually grey, dark grey")
# SolidWorks' default part: a light blue-grey with white highlights
# (2026-12-13, the user, comparing eight exercises side by side)
PART_COLOR = "#b4c0ce"
#: the edge lines (creases and outlines) on the model
EDGE_COLOR = "#000000"


#: 3D viewport backgrounds. "Theme" tracks the app theme; the rest are
#: explicit (top, bottom) pairs painted as a vertical gradient.
BACKGROUNDS = {
    "Theme": None,
    "Studio": ("#f4f6f8", "#c9d2da"),
    "Light": ("#fbfbfb", "#ededed"),
    "White": ("#ffffff", "#ffffff"),
    "Slate": ("#3a4048", "#22262b"),
    "Dark": ("#2b2f33", "#16181b"),
    "Blueprint": ("#123a6b", "#0a1f3d"),
    # skies and grounds (2026-11-13, the user: "a sunset, sunrise, darker,
    # sandy and whiter"): any number of colours, top to bottom, evenly
    # spaced; the LAST is the ground the platform and text read against
    "Sunset": ("#26244f", "#5b3a73", "#b4557a", "#ec8a5c", "#f7c27a"),
    "Sunrise": ("#9fc8e8", "#cfd9ee", "#f6cdd0", "#ffd9ae", "#fff0d8"),
    "Midnight": ("#16181d", "#0b0c0f", "#030304"),
    "Sand": ("#f7eedb", "#ead8b4", "#d6bd8c"),
    "Snow": ("#ffffff", "#f6f8fb", "#e9eef4"),
    # the looks CAD programs ship (2026-11-13, the user: "used in CAD
    # quite a lot"): original colours in those families, no brand names
    "Sky": ("#7fa4cc", "#c3d4e6", "#ffffff"),
    "Steel": ("#9aa3ad", "#d5d9de", "#f4f5f6"),
    "Denim": ("#3d5a80", "#9db3cc", "#e8eef5"),
    "Charcoal": ("#474747", "#3a3a3a", "#2e2e2e"),
    "Graphite": ("#5a5f66", "#41454b"),
    "Navy": ("#1d2a44", "#0e1626"),
    "Paper": ("#fdfcf7", "#f3f1e8"),
    "Forest": ("#2f4a3a", "#1a2b21"),
}
#: the names those had before (2026-11-14, the user: one word each) —
#: a saved choice under the old name still loads
OLD_BACKGROUND_NAMES = {"Sky blue gradient": "Sky",
                        "Steel grey gradient": "Steel",
                        "Engineering blue": "Denim", "Deep navy": "Navy",
                        "Green screen": "Forest"}


#: how far the sliders can push the shading: the value offset at full
#: brightness, and the contrast gain at full contrast (2** the slider,
#: so -100 halves the spread and +100 doubles it, symmetrically).
LIGHT_RANGE = 0.45


def _clamp_light(value) -> float:
    """A slider setting as a float in [-1, 1] (QSettings hands back
    strings, and an absent key is None)."""
    try:
        return min(max(float(value), -1.0), 1.0)
    except (TypeError, ValueError):
        return 0.0


class LightingBar(QWidget):
    """Floating brightness / contrast sliders over the 3D view, with a
    Redraw button.

    Every face is shaded from one fixed light, so depending on the
    render style, the part's own colour and the background, a model can
    come out flatter or darker than you want to read it. These two
    sliders adjust the *finished* face colours — a value offset and a
    contrast gain about mid-grey — so nothing about the geometry, the
    theme or the exported program changes."""

    #: Redraw was clicked: rebuild both views from the tree.
    refresh_requested = pyqtSignal()

    @staticmethod
    def _rows():
        return (
            ("brightness", language.tr("Bright"),
             language.tr(
                 "Lighten or darken every face (the model only — the "
                 "background and the theme are untouched).")),
            ("contrast", language.tr("Contrast"),
             language.tr(
                 "Spread or flatten the shading between the lit and "
                 "unlit faces, about mid-grey.")),
            ("light_turn", language.tr("Light ↻"),
             language.tr(
                 "Swing the light round the model (up to half a turn "
                 "either way): the shading and, on metal, the "
                 "reflected highlights move with it.")),
            ("light_height", language.tr("Height"),
             language.tr(
                 "Raise the light towards overhead or lower it towards "
                 "the horizon.")))

    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.setObjectName("lightingBar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(
            "#lightingBar { background: rgba(24, 27, 31, 175);"
            " border: 1px solid rgba(255, 255, 255, 40);"
            " border-radius: 6px; }"
            "#lightingBar QLabel { color: #e6e9ec; font-size: 10px; }"
            "#lightingBar QToolButton { color: #e6e9ec;"
            " background: transparent; border: none; font-size: 13px; }"
            "#lightingBar QToolButton:hover { color: #ffffff; }")
        grid = QGridLayout(self)
        grid.setContentsMargins(8, 5, 6, 5)
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(1)
        self.sliders = {}
        for row, (key, label, tip) in enumerate(self._rows()):
            slider = QSlider(Qt.Horizontal, self)
            slider.setRange(-100, 100)
            slider.setValue(int(round(getattr(view, key) * 100)))
            slider.setFixedWidth(96)
            slider.setToolTip(tip)
            slider.valueChanged.connect(
                lambda value, k=key: self.view.set_light(k, value / 100.0))
            grid.addWidget(QLabel(label, self), row, 0)
            grid.addWidget(slider, row, 1)
            self.sliders[key] = slider
        grid.addWidget(
            self._button("mdi.backup-restore", "⟲",
                         language.tr("Back to the default lighting"),
                         self.reset),
            0, 2, len(self._rows()), 1)
        grid.addWidget(
            self._button("mdi.refresh", "⟳",
                         language.tr(
                             "Redraw: rebuild both views from the "
                             "object tree, dropping the mesh caches. "
                             "Rarely needed — the view finishes its "
                             "exact drawing order by itself a moment "
                             "after each change."),
                         self.refresh_requested.emit),
            0, 3, len(self._rows()), 1)

    def _button(self, glyph, fallback, tip, slot):
        from . import icons
        button = QToolButton(self)
        art = icons.icon(glyph, "#e6e9ec")
        if art.isNull():                      # qtawesome missing
            button.setText(fallback)
        else:
            button.setIcon(art)
        button.setToolTip(tip)
        button.clicked.connect(slot)
        return button

    def reset(self):
        for slider in self.sliders.values():
            slider.setValue(0)


class View3D(QWidget):
    """Orbiting shaded view of a triangle mesh."""

    #: emitted from the BSP worker thread; queued to the GUI thread
    _bsp_ready = pyqtSignal()
    #: the platform & shadow stage was switched on/off (set_stage)
    stage_toggled = pyqtSignal(bool)
    #: ("cavity" | "edges", on) — set_cavity / set_edges, for the menu
    look_toggled = pyqtSignal(str, bool)
    #: Tab pressed over the view — Blender's Edit Mode toggle
    #: (meshedit_ui.py)
    tab_pressed = pyqtSignal()
    #: right-click on the view, not picking (round_ui.context_menu)
    context_requested = pyqtSignal(object)
    empty_clicked = pyqtSignal()

    #: past this many triangles, orbiting/panning/zooming draws a
    #: decimated "draft" mesh for a snappy frame rate, then the full
    #: mesh snaps back the moment you stop — OpenSCAD's preview/render
    #: split, done on the CPU.
    DRAFT_ABOVE = 9000
    #: how long the mesh must stand still before the exact paint order
    #: is worth building (ms). While a slider drives a mechanism every
    #: mesh is replaced within a frame or two, so each tree was thrown
    #: away unused — and its worker competed with the GUI for the GIL,
    #: which is what made a moving model crawl without OpenGL.
    BSP_SETTLE_MS = 400
    DRAFT_TARGET = 6000

    #: the selection tint imitates OpenSCAD's `#` debug modifier. It is
    #: multiplied over the finished render (see _tint_selection), so
    #: the red channel passes through and green/blue are crushed: the
    #: object turns red while keeping its own shading and its holes.
    HIGHLIGHT_COLOR = "#ff2d2d"

    #: the camera's near clipping distance (mm). Geometry closer than
    #: this is cut away at the plane, never dropped whole (paintEvent).
    NEAR_PLANE = 0.1
    #: camera distance range, mm — wide enough to frame a whole house
    #: (or a site plan) as well as a 2 mm close-up of a screw thread
    MIN_DISTANCE = 2.0
    MAX_DISTANCE = 1.0e6

    def __init__(self, parent=None):
        super().__init__(parent)
        self.mesh = []                  # [(v0, v1, v2)] world space
        self.colors = None              # optional per-face colours
        self.highlight_mesh = []        # selected object, world space
        #: anchor markers [{pos, dir, name, kind}] in world space —
        #: the selected Object's attachment points
        self.anchor_markers = []
        #: pictures drawn on their planes behind the model (refimage.py)
        self.reference_images = []
        #: pick mode: a callable fed the picked face/edge description
        #: (see anchors.describe_pick); left click picks, right cancels
        self._pick_cb = None
        self._pick_groups = None        # [(key, tris)] for group picks
        self._pick_banner = ""          # instruction drawn at the top
        self._pick_labeler = None       # names the hover highlight
        self._pick_hover = None         # (desc, label) under the cursor
        self._pick_pinned = None        # (desc, label) first snap click
        self._hover_pos = None
        # hover pre-highlight is throttled: at most one pick per tick
        self._hover_timer = QTimer(self)
        self._hover_timer.setSingleShot(True)
        self._hover_timer.setInterval(40)
        self._hover_timer.timeout.connect(self._hover_pick)
        self._draft_mesh = None         # decimated mesh for interaction
        self._draft_colors = None
        self._draft_hi = None
        self._bsp = None                # bsp.Tree of self.mesh, or None
        self._bsp_pending = None        # (serial, tree) left by the worker
        self._bsp_thread = None
        self._bsp_timer = QTimer(self)
        self._bsp_timer.setSingleShot(True)
        self._bsp_timer.setInterval(self.BSP_SETTLE_MS)
        self._bsp_timer.timeout.connect(self._start_bsp_build)
        self._bsp_lock = threading.Lock()
        self._mesh_serial = 0           # bumps per set_mesh: stale trees
        self._bsp_ready.connect(self._take_bsp)
        self._fast = False              # currently interacting
        self.source = "no model"
        self.yaw = 35.0                 # degrees around Z
        self.pitch = 22.0               # degrees above the XY plane
        self.distance = 160.0
        self.target = [0.0, 0.0, 10.0]
        self._last = None
        self._mode = None
        # clears fast mode a moment after the last wheel tick (no
        # release event) so the crisp full mesh returns
        self._idle = QTimer(self)
        self._idle.setSingleShot(True)
        self._idle.setInterval(140)
        self._idle.timeout.connect(self._end_fast)
        #: set once the user orbits/pans/zooms, so the app stops
        #: auto-refitting their view out from under them.
        self.user_moved = False
        settings = QSettings(*_SETTINGS)
        saved = settings.value("render_style", "Shaded")
        self.style = saved if saved in RENDER_STYLES else "Shaded"
        bg = settings.value("render_bg", "Studio")
        bg = OLD_BACKGROUND_NAMES.get(bg, bg)
        self.background = bg if bg in BACKGROUNDS else "Slate"
        proj = settings.value("render_projection", "Perspective")
        self.projection = proj if proj in PROJECTIONS else "Perspective"
        self.brightness = _clamp_light(settings.value("render_brightness"))
        self.contrast = _clamp_light(settings.value("render_contrast"))
        #: the light's direction: -1..1 swings it half a turn either way
        #: about z / lowers it to the horizon or raises it overhead
        self.light_turn = _clamp_light(settings.value("render_light_turn"))
        self.light_height = _clamp_light(
            settings.value("render_light_height"))
        #: platform & shadow instead of the grid (stage.py) — on by
        #: default, like edge lines and OpenGL: the look users settle on
        self.stage = settings.value("render_stage", True, type=bool)
        self._stage_cache = None        # stage.Stage, made on first use
        #: Blender-style cavity shading and edge lines (shading.py)
        self.cavity = settings.value("render_cavity", True, type=bool)
        self.edges = settings.value("render_edges", True, type=bool)
        #: smooth shading: OpenGL interpolates a normal per vertex
        #: (shading.vertex_normals), so curved surfaces lose their facets
        self.smooth = settings.value("render_smooth", True, type=bool)
        #: compare-to-photo: the reference images drawn OVER the model
        #: too (an onion skin), so from the plane's square-on view the
        #: model's outline is checked against the picture directly
        self.overlay = settings.value("render_overlay", False, type=bool)
        #: a scale bar in the document's unit, true at the orbit centre
        #: (scalebar.py); the main window keeps `unit` in step
        self.scale_bar = settings.value("render_scale_bar_v2", False, type=bool)  # off by default: Smart Dimensions say the sizes (2026-12-13, the user)
        #: the ground grid under the model (off by default: the user did
        #: not want square lines in the 3D view)
        self.grid = settings.value("render_grid", True, type=bool)
        #: the X / Y / Z axis lines at the origin (View ▸ 3D Axes)
        self.axes = settings.value("render_axes", True, type=bool)
        self.unit = "mm"
        self.real_scale = 1.0           # 1 : N, what the scale bar measures
        self._info = None               # shading.MeshInfo of self.mesh
        self._info_serial = -1
        #: draw the faces with OpenGL (glrender.py) — exact occlusion at
        #: any size, anti-aliased; the painter is the fallback
        self.hardware = settings.value("render_gl", True, type=bool)
        self._gl_drew = False           # last paint came from OpenGL
        self.setMinimumHeight(160)
        self.setMouseTracking(False)
        self.lighting_bar = LightingBar(self)
        #: the brightness / contrast / light panel, shown or hidden from
        #: the 3D bar's sun button (QSettings render_lighting_bar)
        self.lighting_wanted = settings.value("render_lighting_bar", True,
                                              type=bool)
        self.lighting_bar.setVisible(self.lighting_wanted)
        #: View ▸ Cut Through (cutaway.py): None, or {"axis", "position"
        #: 0..1 of the extent, "flip", "offset" mm}. `model_mesh` is the
        #: whole model as handed in; `mesh` what is shown (cut and capped)
        self.cut = None
        self.model_mesh, self.model_colors = [], None
        self._highlight_full = []
        self.cut_bar = CutBar(self)
        self.cut_bar.hide()
        #: Edit Mode (meshedit_ui.EditSession) while one is open: it sees
        #: the mouse, keys and paint first, and whatever it declines
        #: (orbit, pan, zoom) falls through to the view as usual
        self.edit_tool = None
        #: a short message drawn across the top of the view (flash) —
        #: the status bar's is replaced by a toolbar button's own hint
        #: the moment the mouse is still over the button that was pressed
        self._flash_text = ""
        self._flash_timer = QTimer(self)
        self._flash_timer.setSingleShot(True)
        self._flash_timer.timeout.connect(self._end_flash)
        # a click gives the view the keyboard, so Tab (Edit Mode) and
        # the Edit Mode keys reach it
        self.setFocusPolicy(Qt.ClickFocus)

    # ------------------------------------------------------- lighting
    def set_light(self, key: str, value: float):
        """Move one of the floating lighting sliders (brightness /
        contrast), persist it and repaint."""
        if key not in ("brightness", "contrast", "light_turn",
                       "light_height"):
            return
        setattr(self, key, _clamp_light(value))
        QSettings(*_SETTINGS).setValue(f"render_{key}",
                                       float(getattr(self, key)))
        self.update()

    def _light(self):
        """(gain, offset) for the finished face colours, or None when
        the sliders are centred — the hot paint loop then skips the
        adjustment entirely."""
        if not self.brightness and not self.contrast:
            return None
        return 2.0 ** self.contrast, self.brightness * LIGHT_RANGE

    def light_vector(self):
        """The unit light direction the faces are shaded from: the
        default key light (0.35, -0.5, 0.75) turned about z by
        light_turn and raised or lowered by light_height."""
        az = math.atan2(-0.5, 0.35) + self.light_turn * math.pi
        base = math.atan2(0.75, math.hypot(0.35, -0.5))
        h = self.light_height
        el = base + h * ((math.radians(85) - base) if h > 0
                         else (base - math.radians(5)))
        return (math.cos(el) * math.cos(az), math.cos(el) * math.sin(az),
                math.sin(el))

    @staticmethod
    def _adjust(color, gain, offset):
        """Contrast about mid-grey, then the brightness offset — value
        only, so hue and saturation (a part's own colour) survive."""
        hue, sat, val, alpha = color.getHsvF()
        val = min(max((val - 0.5) * gain + 0.5 + offset, 0.0), 1.0)
        out = QColor.fromHsvF(max(hue, 0.0), sat, val)
        out.setAlphaF(alpha)
        return out

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place_lighting_bar()
        self._place_cut_bar()

    # ---------------------------------------------------- cut through
    def cut_state(self):
        """The cut as {axis, position, flip, offset}, or None."""
        return dict(self.cut) if self.cut is not None else None

    def set_cut(self, axis=None, position=None, flip=None, enabled=None):
        """View ▸ Cut Through: slice the shown model across *axis* at
        *position* (0..1 of its extent), keep one side and cap the cut
        face. Changing the axis picks the side facing the usual camera
        (the back half for Y, whose cut face then looks to the front)
        unless *flip* says otherwise; *enabled* False switches it off.
        Only the picture changes — the model and every export stay
        whole (`model_mesh`)."""
        if enabled is False:
            self.cut = None
        else:
            cut = dict(self.cut or {"axis": "y", "position": 0.5,
                                    "flip": True, "offset": 0.0})
            if axis in ("x", "y", "z") and axis != cut["axis"]:
                cut["axis"] = axis
                cut["flip"] = axis == "y"
            if position is not None:
                cut["position"] = min(max(float(position), 0.0), 1.0)
            if flip is not None:
                cut["flip"] = bool(flip)
            self.cut = cut
        self.set_mesh(self.model_mesh, self.source, self.model_colors)
        self.set_highlight_mesh(self._highlight_full)
        self.cut_bar.sync()
        self.cut_bar.setVisible(self.cut is not None)
        self._place_cut_bar()
        if getattr(self, "nav_bar", None) is not None:
            self.nav_bar.place()         # it stands above the cut bar
        self.cut_changed.emit()

    def _place_cut_bar(self):
        """Bottom middle, clear of the source badge (bottom-left) and
        the navigation bar (top-right)."""
        bar = self.cut_bar
        bar.adjustSize()
        bar.move(max(8, (self.width() - bar.width()) // 2),
                 max(8, self.height() - bar.height() - 34))

    def set_lighting_bar(self, on: bool):
        """Show or hide the lighting panel, remembered."""
        self.lighting_wanted = bool(on)
        self.lighting_bar.setVisible(self.lighting_wanted)
        QSettings("Kherve", "KherveCAD").setValue("render_lighting_bar",
                                                  self.lighting_wanted)

    def _place_lighting_bar(self):
        """Top-left corner: the source badge sits bottom-left and the
        bar hides itself for a pick, so nothing collides."""
        bar = self.lighting_bar
        bar.adjustSize()
        bar.move(8, 8)

    def set_style(self, style: str):
        if style in RENDER_STYLES:
            self.style = style
            QSettings(*_SETTINGS).setValue("render_style", style)
            if not self._gl_active():
                self._start_bsp_build()  # a painter style needs the order
            self.update()

    def set_background(self, name: str):
        if name in BACKGROUNDS:
            self.background = name
            settings = QSettings(*_SETTINGS)
            settings.setValue("render_bg", name)
            # remembered per interface style, so the next launch (which
            # applies the style's own background) keeps the user's pick
            style = getattr(self, "interface_style", None)
            if style:
                settings.setValue("render_bg_style/" + style, name)
            self.update()

    def set_projection(self, name: str):
        if name in PROJECTIONS:
            self.projection = name
            QSettings(*_SETTINGS).setValue("render_projection", name)
            self.update()

    def set_stage(self, on: bool):
        """Stand the model on a platform with a soft shadow (stage.py)
        instead of the ground grid; persisted."""
        self.stage = bool(on)
        QSettings(*_SETTINGS).setValue("render_stage", self.stage)
        self.stage_toggled.emit(self.stage)
        if not self.user_moved:         # a camera the user never moved
            self.fit()                  # takes the platform in (or out)
        self.update()

    def set_cavity(self, on: bool):
        """Darken valleys and lighten ridges (shading.py); persisted."""
        self.cavity = bool(on)
        QSettings(*_SETTINGS).setValue("render_cavity", self.cavity)
        self.look_toggled.emit("cavity", self.cavity)
        self.update()

    def set_edges(self, on: bool):
        """Stroke crease and silhouette edges; persisted."""
        self.edges = bool(on)
        QSettings(*_SETTINGS).setValue("render_edges", self.edges)
        self.look_toggled.emit("edges", self.edges)
        self.update()

    def set_overlay(self, on: bool):
        """Draw the reference images over the model as well as behind
        it — the onion skin a likeness is checked against; persisted."""
        self.overlay = bool(on)
        QSettings(*_SETTINGS).setValue("render_overlay", self.overlay)
        self.look_toggled.emit("overlay", self.overlay)
        self.update()

    def set_grid(self, on: bool):
        """Show the ground grid (when the stage is off); persisted."""
        self.grid = bool(on)
        QSettings(*_SETTINGS).setValue("render_grid", self.grid)
        self.look_toggled.emit("grid", self.grid)
        self.update()

    def set_axes(self, on: bool):
        """Show the X / Y / Z axes at the origin; persisted."""
        self.axes = bool(on)
        if self.corner_triad:
            # SolidWorks look: the corner triad stays; the axes at the
            # origin are the Origin's (the menu did nothing, 2026-12-14)
            self.origin_shown = self.axes
        QSettings(*_SETTINGS).setValue("render_axes", self.axes)
        self.look_toggled.emit("axes", self.axes)
        self.update()

    def set_scale_bar(self, on: bool):
        """Show the scale bar (scalebar.py); persisted."""
        self.scale_bar = bool(on)
        QSettings(*_SETTINGS).setValue("render_scale_bar_v2", self.scale_bar)
        self.look_toggled.emit("scale_bar", self.scale_bar)
        self.update()

    def set_smooth(self, on: bool):
        """Smooth shading across curved surfaces (OpenGL); persisted."""
        self.smooth = bool(on)
        QSettings(*_SETTINGS).setValue("render_smooth", self.smooth)
        self.look_toggled.emit("smooth", self.smooth)
        self.update()

    def set_hardware(self, on: bool):
        """Faces by OpenGL (on) or by the painter (off); persisted."""
        self.hardware = bool(on)
        QSettings(*_SETTINGS).setValue("render_gl", self.hardware)
        self.look_toggled.emit("hardware", self.hardware)
        if not self._gl_active():
            self._start_bsp_build()     # the painter needs its order
        self.update()

    def _gl_active(self):
        """Whether the next paint will hand the faces to OpenGL."""
        if not self.hardware or self.style not in glrender.STYLES:
            return False
        return glrender.renderer().available()

    def _mesh_info(self):
        """shading.MeshInfo for the current mesh — the worker's copy
        when it built one, else computed here once and kept."""
        if self._info is None or self._info_serial != self._mesh_serial:
            from . import shading
            self._info = shading.analyse(self.mesh) if self.mesh else None
            self._info_serial = self._mesh_serial
        return self._info

    def _stage_obj(self):
        if self._stage_cache is None:
            from .stage import Stage
            self._stage_cache = Stage()
        return self._stage_cache

    def _draw_stage(self, painter, t, eye, right, up, forward):
        """The platform & shadow when on; False (the caller draws the
        grid) when off, empty, or seen from below."""
        if not self.stage:
            return False
        return self._stage_obj().draw(self, painter, t, eye, right, up,
                                      forward)

    def _fill_background(self, painter, tokens):
        pair = BACKGROUNDS.get(self.background)
        if pair is None:                       # "Theme": follow the app
            painter.fillRect(self.rect(), QColor(tokens["editor"]))
            return
        from PyQt5.QtGui import QLinearGradient
        grad = QLinearGradient(0, 0, 0, self.height())
        last = max(len(pair) - 1, 1)
        for i, colour in enumerate(pair):
            grad.setColorAt(i / last, QColor(colour))
        painter.fillRect(self.rect(), grad)

    #: standard camera orientations (yaw, pitch) in degrees — the eye
    #: directions of OpenSCAD's presets of the same names
    #: (`engine.view_angles` converts them).  Isometric is OpenSCAD's
    #: default view, from the FRONT-right.  It used to be (35, 25): the
    #: back-right corner, so an "isometric" picture from here led with
    #: the back of the part while OpenSCAD's showed its front.
    VIEWS = {
        "Isometric": (-65.0, 35.0), "Top": (-90.0, 89.0),
        "Bottom": (-90.0, -89.0), "Front": (-90.0, 2.0),
        "Back": (90.0, 2.0), "Right": (0.0, 2.0), "Left": (180.0, 2.0),
    }

    #: Cut Through was switched on or off, or moved (the menu and the
    #: toolbar button follow it)
    cut_changed = pyqtSignal()

    #: set on a snapshot's offscreen twin only: an exported picture is
    #: the model and nothing else — no grid, axes, badge, selection or
    #: anchors — optionally on a transparent ground.
    _clean = False
    #: the CAD furniture: ground grid, X/Y/Z axes and the status line.
    #: A viewer built on this view (KherveHouse) turns it off.
    cad_furniture = True
    #: SolidWorks' look: the X / Y / Z triad in the bottom-left corner
    #: instead of axes at the origin, and no source / triangles line
    corner_triad = False
    #: the platform's floor under the shadow (off in SolidWorks' look:
    #: the shadow lies on the plain background)
    floor_shown = True
    #: SolidWorks' look: the origin is hidden in 3D until the tree's
    #: Origin row shows it (2026-12-13, the user)
    origin_shown = False
    _transparent = False

    def set_view(self, name: str, animate: bool = True):
        """A standard view (Front, Top, Right…): the camera glides there
        — turning and framing in one move (the user) — rather than
        jumping."""
        if name not in self.VIEWS:
            return
        # a sketch's turn-back cut short leaves the flat projection on
        back = getattr(self, "_kc_restore_projection", None)
        if back:
            self.projection = back
            self._kc_restore_projection = None
        start = dict(yaw=self.yaw, pitch=self.pitch,
                     target=list(self.target), distance=self.distance)
        self.yaw, self.pitch = self.VIEWS[name]
        self.fit()
        if not animate:
            return
        goal = dict(yaw=self.yaw, pitch=self.pitch,
                    target=list(self.target), distance=self.distance)
        self.yaw, self.pitch = start["yaw"], start["pitch"]
        self.target, self.distance = start["target"], start["distance"]
        from . import view_anim
        view_anim.glide_3d(self, goal)

    def camera_state(self) -> dict:
        """The camera as plain numbers — enough to reproduce a view."""
        return {"azimuth": round(self.yaw, 3),
                "elevation": round(self.pitch, 3),
                "distance": round(self.distance, 3),
                "target": [round(v, 3) for v in self.target],
                "projection": self.projection}

    def snapshot(self, width, height, *, yaw=None, pitch=None,
                 distance=None, target=None, projection=None,
                 frame=None, zoom=1.0, clean=False, transparent=False,
                 pixel_ratio=1.0, uncut=False, overlay=None,
                 highlight=False, mesh=None, colors=None, edges=None,
                 cavity=None):
        """Paint the scene from another camera into a QImage, leaving
        this view — the user's camera — exactly where it is.

        *pixel_ratio* renders a view of ``width / ratio`` by ``height /
        ratio`` at ``ratio`` pixels per unit, the way a Retina screen
        paints: framing, line widths, shadow softness and text keep the
        proportions they have on screen instead of shrinking into a big
        empty picture, and everything stays crisp (the painter draws
        vectors through a scaled transform, OpenGL renders the bigger
        framebuffer).

        An offscreen twin gets the same mesh, colours, selection, style,
        background and lighting; only the camera differs. *frame* is a
        list of world points to fit the view to (``[]`` or ``True``
        means the whole mesh); *zoom* then moves in (>1) or out (<1).
        *clean* paints the model alone — no grid, axes, badge,
        selection tint, anchors or reference images — as an exported
        picture should; *transparent* leaves the background out, so the
        pixels around the model have alpha 0. *mesh* (with *colors*)
        paints THAT mesh instead of the view's own (the part behind a 2D
        sketch, sketch_backdrop.py); *edges* / *cavity* force the edge
        lines / the cavity shading on or off.
        Returns ``(image, camera_state)``."""
        from PyQt5.QtCore import QPoint, QSize
        from PyQt5.QtGui import QImage, QPainter, QRegion
        twin = type(self)()
        twin.lighting_bar.hide()
        twin._clean, twin._transparent = bool(clean), bool(transparent)
        ratio = max(float(pixel_ratio or 1.0), 1.0)
        width, height = max(int(width), 2), max(int(height), 2)
        twin._pixel_ratio = ratio
        twin.resize(max(int(round(width / ratio)), 2),
                    max(int(round(height / ratio)), 2))
        twin.style, twin.background = self.style, self.background
        twin.brightness, twin.contrast = self.brightness, self.contrast
        twin.light_turn, twin.light_height = self.light_turn, \
            self.light_height
        # the stage, and its per-mesh cache (the twin gets the same list)
        twin.stage, twin._stage_cache = self.stage, self._stage_cache
        twin.cavity, twin.edges = self.cavity, self.edges
        twin.smooth = self.smooth
        twin.scale_bar, twin.unit = self.scale_bar, self.unit
        twin.grid = self.grid
        twin.axes = self.axes
        twin.real_scale = self.real_scale
        twin.overlay = self.overlay if overlay is None else bool(overlay)
        twin.hardware = self.hardware
        twin.projection = projection if projection in PROJECTIONS \
            else self.projection
        if edges is not None:
            twin.edges = bool(edges)
        if cavity is not None:
            twin.cavity = bool(cavity)
        if mesh is not None:
            twin.set_mesh(list(mesh), self.source, colors)
            twin.wait_for_bsp()
        elif uncut and self.cut is not None:
            # the whole model (a Printables still, a drawing's picture)
            # while the user looks at a cut: its own tree and analysis
            twin.set_mesh(self.model_mesh, self.source, self.model_colors)
            twin.wait_for_bsp()
        else:
            # a snapshot must be exact: wait for a tree still being built
            twin.set_mesh(self.mesh, self.source, self.colors,
                          bsp=self.wait_for_bsp())
            if self.cavity or self.edges:
                twin._info, twin._info_serial = self._mesh_info(), \
                    twin._mesh_serial
        if not clean or twin.overlay:
            twin.reference_images = list(self.reference_images)
        if not clean or highlight:    # *highlight*: the selection's tint
            twin.set_highlight_mesh(self.highlight_mesh)
        if not clean:
            twin.set_anchor_markers(list(self.anchor_markers))
        twin.yaw = self.yaw if yaw is None else float(yaw)
        twin.pitch = self.pitch if pitch is None else float(pitch)
        twin.distance, twin.target = self.distance, list(self.target)
        if frame is not None and frame is not False:
            twin.fit(None if frame is True or not frame else list(frame))
        if target is not None:
            twin.target = [float(v) for v in target]
        if distance is not None:
            twin.distance = max(float(distance), 1e-3)
        if zoom and float(zoom) != 1.0:
            twin.distance /= max(float(zoom), 1e-3)
        img = QImage(QSize(width, height), QImage.Format_ARGB32)
        img.fill(0)
        painter = QPainter(img)
        painter.scale(width / float(twin.width()),
                      height / float(twin.height()))
        if transparent:
            # render() lays the palette's window colour under the widget
            # unless told not to — filling the very ground that is meant
            # to stay see-through
            twin.render(painter, QPoint(), QRegion(),
                        QWidget.RenderFlags(QWidget.DrawChildren))
        else:
            twin.render(painter)
        painter.end()
        state = twin.camera_state()
        twin.deleteLater()
        return img, state

    # ------------------------------------------------------------- API
    def _decimate(self, mesh, colors=None):
        """A strided subset of *mesh* (and matching colours) targeting
        ~DRAFT_TARGET triangles, or None when the mesh is small enough to
        draw whole even during interaction."""
        n = len(mesh)
        if n <= self.DRAFT_ABOVE:
            return None, None
        stride = (n + self.DRAFT_TARGET - 1) // self.DRAFT_TARGET
        return mesh[::stride], (colors[::stride] if colors else None)

    def set_mesh(self, mesh, source: str, colors=None, bsp=None):
        """*colors* is an optional per-face list of (colorstring,
        alpha) — colours from color() nodes shown by the preview.
        *bsp* hands over a `bsp.Tree` already built for this very mesh
        (the snapshot twin), otherwise one is built here. With Cut
        Through on, *mesh* is kept whole in `model_mesh` and what is
        shown is its cut and capped copy."""
        self.model_mesh = list(mesh or [])
        self.model_colors = colors if colors and \
            len(colors) == len(self.model_mesh) else None
        if self.cut is not None and self.model_mesh and bsp is None:
            from . import cutaway
            mesh, colors, self.cut["offset"] = cutaway.apply(
                self.model_mesh, self.model_colors, self.cut["axis"],
                self.cut["position"], self.cut["flip"])
        self.mesh = mesh or []
        self.colors = colors if colors and len(colors) == len(self.mesh) \
            else None
        self._draft_mesh, self._draft_colors = self._decimate(
            self.mesh, self.colors)
        # A BSP tree gives an exact back-to-front order (see bsp.py).
        # It is built on a worker thread so a parameter edit repaints at
        # once (centroid-sorted, as before) and snaps to the exact order
        # when the tree lands; None for a mesh too big to partition.
        with self._bsp_lock:
            self._mesh_serial += 1
            self._bsp_pending = None
        self._bsp = bsp
        # OpenGL has a depth buffer and needs no order: the tree is only
        # built for the painter (and later, if the user switches to it)
        self._bsp_timer.stop()
        if bsp is None and self.mesh and not self._gl_active():
            self._bsp_timer.start()       # once the model stands still
        self.source = source
        self.update()

    def _start_bsp_build(self):
        if self._bsp is not None or not self.mesh:
            return
        serial, tris, colors_ = self._mesh_serial, self.mesh, self.colors

        def stale():
            return serial != self._mesh_serial

        def work():
            # a superseded build stops at once rather than competing
            # with the current one (and the GUI) for the GIL
            tree = bsp_mod.build(tris, colors_, cancel=stale)
            with self._bsp_lock:
                # only the current mesh's tree may be posted: a late
                # stale one used to overwrite the fresh result before
                # the GUI thread took it, and the view then kept the
                # centroid sort until a manual Redraw
                if stale():
                    return
                self._bsp_pending = (serial, tree)
            self._bsp_ready.emit()

        self._bsp_thread = threading.Thread(target=work, daemon=True)
        self._bsp_thread.start()

    def _take_bsp(self):
        """Adopt the tree the worker left, if it is for the current
        mesh (a newer set_mesh may have superseded it)."""
        with self._bsp_lock:
            pending, self._bsp_pending = self._bsp_pending, None
        if pending is None:
            return
        serial, tree = pending
        if serial == self._mesh_serial and tree is not None:
            self._bsp = tree
            self.update()

    def wait_for_bsp(self, timeout=None):
        """Block until the tree for the current mesh is built (or the
        build has given up) and adopt it — for snapshots and tests,
        which paint without an event loop to deliver the signal."""
        if self._bsp_timer.isActive():    # waiting for the model to settle
            self._bsp_timer.stop()
            self._start_bsp_build()
        thread = self._bsp_thread
        if thread is not None and thread.is_alive():
            thread.join(bsp_mod.TIME_BUDGET + 1.0 if timeout is None
                        else timeout)
        self._take_bsp()
        return self._bsp

    def set_highlight_mesh(self, tris):
        """Triangles of the selected object, drawn glowing on top (cut
        like the model while Cut Through is on)."""
        self._highlight_full = tris or []
        if self.cut is not None and self._highlight_full:
            from . import cutaway
            tris, _colors = cutaway.clip(self._highlight_full, None,
                                         self.cut["axis"], self.cut["offset"],
                                         self.cut["flip"])
        self.highlight_mesh = tris or []
        self._draft_hi, _ = self._decimate(self.highlight_mesh)
        self.update()

    def set_reference_images(self, refs):
        """Pictures to draw on their planes, behind the model."""
        self.reference_images = [dict(r) for r in refs or []]
        self.update()

    def set_anchor_markers(self, markers):
        """World-space anchor markers of the selected Object."""
        self.anchor_markers = markers or []
        self.update()

    # ------------------------------------------------------- anchor pick
    def contextMenuEvent(self, event):
        # the menu opens on the right button's RELEASE without a drag
        # (mouseReleaseEvent), so a right drag can still pan
        event.accept()

    def start_pick(self, callback, groups=None, banner="",
                   labeler=None, extend=None, done=True,
                   ignore_miss=False, keep_nav=False):
        """Enter pick mode: the next left click on the model picks a
        face or edge and *callback* receives its description (world
        coordinates); right click or Esc cancels. While armed, the
        face/edge under the cursor is pre-highlighted with its owner's
        name, and *banner* is drawn as an instruction across the top
        of the view.

        Without *groups* the pick runs on the displayed mesh and the
        callback gets ``desc``. With *groups* (``[(key, tris)]``) the
        pick runs across those meshes instead and the callback gets
        ``(desc, key)`` — how the two-click Snap tool knows which
        Object a face belongs to. *labeler(desc, key)*, when given,
        names the hover pre-highlight (e.g. resolving the anchor a
        click would reuse) instead of the default owner · Face/Edge."""
        self._pick_cb = callback
        self._pick_groups = groups
        self._pick_banner = banner
        self.pick_lines = getattr(self, "pick_lines", None) or []
        self._pick_labeler = labeler
        # extend(desc, key) -> desc: the hover may light more than the
        # clicked part's face (a face sketch: the whole face, every part
        # lying in it)
        self._pick_extend = extend
        self._pick_hover = None
        self.lighting_bar.hide()             # nothing between you and the pick
        if getattr(self, "nav_bar", None) is not None and \
                not (keep_nav or getattr(self, "keep_nav_in_pick", False)):
            # (keep_nav: a fillet's edges are reached by turning and
            # zooming — the view cube and zooms stay, 2026-12-11)
            # (the Boss / Cut / Sketch toggles keep it: turning and
            # zooming to reach a face is part of choosing one — the user)
            self.nav_bar.hide()
        self.setCursor(Qt.CrossCursor)
        # (one click and it is over — a face to sketch on: no Done)
        self._show_pick_done(bool(done))
        # ignore_miss: a click that misses the part (through a bore, just
        # off its rim) is ignored, as in SolidWorks — it ended the fillet
        # pick (2026-12-11, the thimble's R9 rims). Off by default: the
        # plane pick and others read a miss themselves.
        self._pick_ignore_miss = bool(ignore_miss)
        self.setMouseTracking(True)          # hover pre-highlight
        self.setFocus(Qt.OtherFocusReason)   # so Esc reaches us
        self.update()

    def _show_pick_done(self, on):
        """A Done button under the banner while a pick runs: picking
        keeps going after each click (a fillet takes many edges), so it
        needs a clear way to stop besides Esc."""
        b = getattr(self, "_pick_done", None)
        if b is None:
            from PyQt5.QtWidgets import QPushButton
            from . import language
            b = self._pick_done = QPushButton("✓  " + language.tr("Done"),
                                              self)
            b.setCursor(Qt.ArrowCursor)
            b.setStyleSheet(
                "QPushButton { background: #2e7d32; color: white; "
                "border-radius: 4px; padding: 4px 14px; font-weight: "
                "bold; } QPushButton:hover { background: #388e3c; }")
            b.setToolTip(language.tr("Stop picking (Esc does the same)"))
            b.clicked.connect(self.cancel_pick)
        if on:
            b.adjustSize()
            b.move((self.width() - b.width()) // 2, 40)
            b.show()
            b.raise_()
        else:
            b.hide()

    def _end_pick_mode(self):
        self.pick_lines = []
        self.pick_lines_hot = []
        self.pick_points = []
        self._show_pick_done(False)
        self._pick_groups = None
        self._pick_banner = ""
        self._pick_labeler = None
        self._pick_hover = None
        self._hover_pos = None
        self._hover_timer.stop()
        self.setMouseTracking(False)
        self.unsetCursor()
        self.lighting_bar.setVisible(self.lighting_wanted)
        if getattr(self, "nav_bar", None) is not None:
            self.nav_bar.show()
        self.update()

    def cancel_pick(self):
        if self._pick_cb is not None:
            callback, self._pick_cb = self._pick_cb, None
            groups = self._pick_groups
            self._end_pick_mode()
            self.set_pick_pinned(None)
            if groups is None:
                callback(None)
            else:
                callback(None, None)

    def set_pick_pinned(self, desc, label=""):
        """Keep *desc* (the first click of a two-click snap) visibly
        highlighted while the second click is aimed; None clears it."""
        self._pick_pinned = (desc, label) if desc is not None else None
        self.update()

    #: hover pre-highlight skips the face growth on meshes bigger than
    #: this (describe_pick builds an edge map over the whole mesh) and
    #: shows just the hit facet, keeping the feedback fluid.
    HOVER_DESCRIBE_LIMIT = 24000

    #: how much farther (mm of depth) a sketch region may lie than the
    #: face under it and still be the pick
    REGION_BIAS = 0.5

    @staticmethod
    def _group_start(groups, key):
        start = 0
        for k, ts in groups:
            if k is key or k == key:
                return start
            start += len(ts)
        return 0

    #: a sketch region's slab is this thin at most (mm)
    SLAB_MM = 0.2

    def _edge_on_slab(self, ts, eye, forward):
        """True for a flat slab (a sketch region, a plane) the view sees
        edge-on: its sliver sits across the view and swallowed the click
        meant for what lies behind it (the symmetrical hole's centre, on
        the Front sketch's own plane, 2026-11-15)."""
        if not ts or len(ts) > 4000:
            return False
        lo = [min(v[k] for t in ts for v in t) for k in range(3)]
        hi = [max(v[k] for t in ts for v in t) for k in range(3)]
        span = [hi[k] - lo[k] for k in range(3)]
        thin = min(range(3), key=lambda k: span[k])
        if span[thin] > self.SLAB_MM or max(span) < 10 * span[thin]:
            return False
        if self.projection == "Orthographic":
            d = list(forward)
        else:
            c = [(lo[k] + hi[k]) / 2.0 for k in range(3)]
            d = [c[k] - eye[k] for k in range(3)]
            n = sum(v * v for v in d) ** 0.5 or 1.0
            d = [v / n for v in d]
        return abs(d[thin]) < 0.06       # within ~3.5 degrees of edge-on

    #: slabs this close in depth (mm) tie
    SLAB_TIE = 0.3

    def _first_slab(self, groups, key, projector, x, y, eye, forward,
                    depth0):
        """The earliest slab group before *key*'s whose hit lies within
        `SLAB_TIE` of depth *depth0*, as ``(key, tris, index, point,
        start)``, else None (also when *key*'s group is no slab)."""
        from . import anchors

        def numbered(k):
            # start_any's (sketch, region), feature pick's ("region",
            # sketch, region) — the Boss / Cut bar's regions tie too
            # (Exercise 010: Sketch1's inner region under the bore
            # sketch's part section, one Front plane)
            return isinstance(k, tuple) and bool(k) and (
                isinstance(k[0], int) or k[0] == "region")
        if not numbered(key):
            return None
        start = 0
        mine = None
        for i, (k, ts) in enumerate(groups):
            if k == key:
                mine = i
                break
        if mine is None or mine == 0:
            return None
        if not (len(groups[mine][1]) <= 4000 and self._is_slab(groups[mine][1])):
            return None
        start = 0
        for k, ts in groups[:mine]:
            if numbered(k) and self._is_slab(ts) and \
                    not self._edge_on_slab(ts, eye, forward):
                i2, p2 = anchors.pick(ts, projector, x, y)
                if i2 is not None and \
                        projector(p2)[2] <= depth0 + self.SLAB_TIE:
                    return k, ts, start + i2, p2, start
            start += len(ts)
        return None

    def _is_slab(self, ts):
        if not ts or len(ts) > 4000:
            return False
        lo = [min(v[k] for t in ts for v in t) for k in range(3)]
        hi = [max(v[k] for t in ts for v in t) for k in range(3)]
        span = sorted(hi[k] - lo[k] for k in range(3))
        return span[0] <= self.SLAB_MM and span[2] >= 10 * span[0]

    #: a click this near (px) the part's outline takes its edge
    OUTLINE_PX = 4

    def _pick_near(self, tris, projector, x, y):
        """anchors.pick, and on a miss the nearest hit within
        `OUTLINE_PX`: an edge on the part's OUTLINE has the part on one
        side only, and a click rounded to its pixel fell outside it
        (the Small hollow box's upright edge by mouse, 2026-12-12) —
        describe_pick then snaps the face point onto that edge."""
        from . import anchors
        index, point = anchors.pick(tris, projector, x, y)
        if index is not None:
            return index, point
        r = self.OUTLINE_PX
        for d in (1, r / 2.0, r):
            for dx, dy in ((d, 0), (-d, 0), (0, d), (0, -d),
                           (d, d), (-d, d), (d, -d), (-d, -d)):
                index, point = anchors.pick(tris, projector, x + dx, y + dy)
                if index is not None:
                    return index, point
        return None, None

    def _pick_at(self, x, y, quick=False):
        """``(desc, key)`` for the face/edge under screen (x, y), or
        ``(None, None)`` — key is the owning group key (two-click
        Snap) or None when picking the displayed mesh."""
        from . import anchors
        eye, right, up, forward = self._camera()

        def projector(v):
            return self._project(eye, right, up, forward, v)

        # sketch points (a plane through Point@Sketch ...) beat faces
        best = None
        for p in getattr(self, "pick_points", None) or []:
            q = projector(p)
            if q is None:                  # behind the camera
                continue
            d = ((q[0] - x) ** 2 + (q[1] - y) ** 2) ** 0.5
            if d <= 9 and (best is None or d < best[0]):
                best = (d, p)
        if best is not None:
            p = list(best[1])
            return dict(kind="point", pos=p, point=p), None
        groups = self._pick_groups
        if groups is None:
            owner, key, start = self.mesh, None, 0
            index, point = self._pick_near(self.mesh, projector, x, y)
        else:
            dead = ((0.0, 0.0, 0.0),) * 3      # a degenerate: never hit
            tris = [t for _key, ts in groups
                    for t in (ts if not self._edge_on_slab(ts, eye, forward)
                              else [dead] * len(ts))]
            index, point = self._pick_near(tris, projector, x, y)
            owner, key, start = None, None, 0
            if index is not None:
                # describe within the owner's own mesh so the face
                # growth never bleeds into a coplanar neighbour part
                for k, ts in groups:
                    if index < start + len(ts):
                        owner, key = ts, k
                        break
                    start += len(ts)
                # a sketch REGION lying on a part face wins that face:
                # their depths tie (or differ by interpolation noise),
                # and the region is what the user aims at
                if not (isinstance(key, tuple) and key and
                        key[0] == "region"):
                    depth0 = projector(point)[2]
                    best = None
                    start2 = 0
                    for k, ts in groups:
                        if isinstance(k, tuple) and k and k[0] == "region" \
                                and k[3:4] != ("used",):
                            if self._edge_on_slab(ts, eye, forward):
                                start2 += len(ts)
                                continue
                            i2, p2 = anchors.pick(ts, projector, x, y)
                            if i2 is not None:
                                d2 = projector(p2)[2]
                                if d2 <= depth0 + self.REGION_BIAS and \
                                        (best is None or d2 < best[0]):
                                    best = (d2, ts, k, start2 + i2, p2)
                        start2 += len(ts)
                    if best is not None:
                        _d, owner, key, index, point = best
                        start = self._group_start(groups, key)
        if index is not None and isinstance(key, tuple) and \
                len(key) > 3 and key[0] == "region" and key[3] == "used":
            # a used sketch's region lying on a part face: the face
            depth0 = projector(point)[2]
            start2 = 0
            for k, ts in groups:
                if isinstance(k, tuple) and k and k[0] == "part":
                    i2, p2 = anchors.pick(ts, projector, x, y)
                    if i2 is not None and \
                            projector(p2)[2] <= depth0 + self.REGION_BIAS:
                        owner, key, index, point = ts, k, start2 + i2, p2
                        start = start2
                        break
                start2 += len(ts)
        if index is not None and owner is not None and groups:
            # two flat slabs tying in depth (sketches on crossing planes
            # meeting at the click, the part's own section under both):
            # the one listed FIRST takes it — start_any lists the free,
            # newest sketch first
            got = self._first_slab(groups, key, projector, x, y, eye,
                                   forward, projector(point)[2])
            if got is not None:
                key, owner, index, point, start = got
        if index is None or owner is None:
            return None, None
        # snap tolerance: ~8 px as world units at the hit depth
        depth = projector(point)[2]
        tol = 8.0 * depth / self._focal()
        if quick and len(owner) > self.HOVER_DESCRIBE_LIMIT:
            tri = owner[index - start]
            return dict(kind="face", pos=list(point),
                        dir=anchors._tri_normal(tri), name="Face",
                        tris=[tri]), key
        desc = anchors.describe_pick(owner, index - start, point, tol)
        if desc.get("kind") == "face" and groups:
            # a concave corner between two PARTS (two cubes, no union):
            # the hit part's face may have no edge there while the other
            # part's face meeting it at the click has — take that edge
            # and that part (2026-12-11, the Fillet click on a wall foot)
            got = self._edge_of_other_part(groups, key, point, tol)
            if got is not None:
                desc, key, owner, j = got
                start, index = 0, j
        # the raw hit too: describe_pick snaps pos to a face centre or
        # an edge, but placing a brick needs where the click landed
        desc["point"] = list(point)
        desc["normal"] = anchors._tri_normal(owner[index - start])
        return desc, key

    #: a part past this many triangles is not searched for a corner edge
    CORNER_EDGE_LIMIT = 20000

    def _edge_of_other_part(self, groups, key, point, tol):
        """``(desc, key, tris, index)`` of an edge of another group whose
        surface passes through *point* within *tol*, else None."""
        from . import anchors
        for k, ts in groups:
            if k == key or not ts or len(ts) > self.CORNER_EDGE_LIMIT:
                continue
            for j, tri in enumerate(ts):
                if any(point[i] < min(v[i] for v in tri) - tol or
                       point[i] > max(v[i] for v in tri) + tol
                       for i in range(3)):
                    continue
                if not anchors._in_triangle(point, tri, margin=tol,
                                            plane=tol * 0.05):
                    continue
                desc = anchors.describe_pick(ts, j, point, tol)
                if desc.get("kind") == "edge":
                    return desc, k, ts, j
        return None

    def _run_pick(self, x, y):
        callback, self._pick_cb = self._pick_cb, None
        groups = self._pick_groups
        # resolve before tearing pick state down (_pick_at reads groups)
        desc, key = self._pick_at(x, y)
        if desc is None and getattr(self, "_pick_ignore_miss", False):
            self._pick_cb = callback          # still armed
            flash = getattr(self, "flash", None)
            if flash is not None:
                flash("Nothing there — click on the part, or Done / "
                      "Esc to finish")
            return
        self._end_pick_mode()
        if groups is None:
            callback(desc)
        else:
            callback(desc, key)

    def _queue_hover(self, pos):
        self._hover_pos = pos
        if not self._hover_timer.isActive():
            self._hover_timer.start()

    def _hover_pick(self):
        if self._pick_cb is None or self._hover_pos is None:
            return
        desc, key = self._pick_at(self._hover_pos.x(),
                                  self._hover_pos.y(), quick=True)
        if desc is None:
            changed = self._pick_hover is not None
            self._pick_hover = None
        else:
            extend = getattr(self, "_pick_extend", None)
            if extend is not None:
                try:
                    desc = extend(desc, key) or desc
                except Exception:          # never break the hover
                    pass
            if self._pick_labeler is not None:
                label = self._pick_labeler(desc, key)
            else:
                owner = getattr(key, "name", "") \
                    if key is not None else ""
                label = f"{owner} · {desc['name']}" if owner \
                    else desc["name"]
            self._pick_hover = (desc, label)
            changed = True
        if changed:
            self.update()

    def _begin_fast(self):
        if self._draft_mesh is not None or self._draft_hi is not None:
            self._fast = True

    def _end_fast(self):
        if self._fast:
            self._fast = False
            self.update()                 # repaint the full, crisp mesh

    def fit(self, verts=None):
        """Frame the whole mesh — or only the world points *verts* (one
        part, say): centre it in the pane and size it to fill most of
        the view. Projects the bounding box in the current camera
        orientation, then adjusts distance and recentres the target so
        the model sits squarely in the middle (not low)."""
        whole = verts is None
        # a camera glide still running (the turn back from a sketch)
        # would overwrite this framing a few frames later
        glide = getattr(self, "_kc_anim", None)
        if glide is not None:
            glide.stop()
            self._kc_anim = None
        if whole:
            verts = [v for tri in self.mesh for v in tri]
        if not verts:
            return
        if len(verts) > 3000:                     # sample: fit is exact
            verts = verts[::len(verts) // 3000]   # enough at this scale
        # the platform is NOT framed (2026-12-13, the user: "the 3D views
        # are always too high"): its rim reaches far below and in front,
        # so centring on it put the part in the top third of the view
        xs = [v[0] for v in verts]
        ys = [v[1] for v in verts]
        zs = [v[2] for v in verts]
        mn = (min(xs), min(ys), min(zs))
        mx = (max(xs), max(ys), max(zs))
        self.target = [(mn[i] + mx[i]) / 2 for i in range(3)]
        right, up, forward = self._orientation()
        size = max(mx[0] - mn[0], mx[1] - mn[1], mx[2] - mn[2], 1.0)
        self.distance = size * 2.0
        f = self._focal()
        ortho = self.projection == "Orthographic"

        def depth(cf):          # what the on-screen scale divides by
            return self.distance if ortho else self.distance + cf
        halfw = self.width() / 2 or 1.0
        halfh = self.height() / 2 or 1.0
        # 0.9 filled the view once the platform stopped being framed (the
        # user: "too zoomed"); three quarters leaves air round the part
        margin = FIT_MARGIN
        # a few passes converge the distance (depth changes the on-screen
        # scale) and the recentre — perspective skews the projected
        # outline, so we centre on the real vertices, not just the box.
        for _ in range(4):
            cam = []
            for v in verts:
                d = (v[0] - self.target[0], v[1] - self.target[1],
                     v[2] - self.target[2])
                cr = d[0] * right[0] + d[1] * right[1] + d[2] * right[2]
                cu = d[0] * up[0] + d[1] * up[1] + d[2] * up[2]
                cf = d[0] * forward[0] + d[1] * forward[1] \
                    + d[2] * forward[2]
                cam.append((cr, cu, cf))
            need = 0.0
            for cr, cu, cf in cam:
                z = depth(cf)
                if z < 0.1:
                    continue
                need = max(need, abs(f * cr / z) / (halfw * margin),
                           abs(f * cu / z) / (halfh * margin))
            if need > 0:
                self.distance *= need
            sx = [f * cr / depth(cf) for cr, _cu, cf in cam]
            sy = [f * cu / depth(cf) for _cr, cu, cf in cam]
            ox = (min(sx) + max(sx)) / 2          # projected outline mid
            oy = (min(sy) + max(sy)) / 2
            self.target = [self.target[i]
                           + right[i] * ox * self.distance / f
                           + up[i] * oy * self.distance / f
                           for i in range(3)]
        self.update()

    # -------------------------------------------------------- projection
    def _orientation(self):
        """Camera basis (right, up, forward) from yaw/pitch alone —
        independent of target/distance, so fit() can use it."""
        yaw = math.radians(self.yaw)
        pitch = math.radians(self.pitch)
        # camera basis: forward points at the target.
        fx = -math.cos(pitch) * math.cos(yaw)
        fy = -math.cos(pitch) * math.sin(yaw)
        fz = -math.sin(pitch)
        rx, ry, rz = -math.sin(yaw), math.cos(yaw), 0.0
        # up = right x forward (so world +Z maps to screen up — the
        # other order gives uz = -cos(pitch) and renders upside down)
        ux = ry * fz - rz * fy
        uy = rz * fx - rx * fz
        uz = rx * fy - ry * fx
        return (rx, ry, rz), (ux, uy, uz), (fx, fy, fz)

    # How long the field of view read from the settings is trusted.
    # _project asks for it at every vertex: a paint with the Boss window's
    # numbered faces opened QSettings 26 000 times, seconds a click live.
    FOCAL_TRUST_S = 0.5

    def _focal(self):
        from . import options_more
        now = time.monotonic()
        kept = getattr(self, "_focal_kept", None)
        if (kept is None or kept[0] != options_more.GENERATION
                or now - kept[1] > self.FOCAL_TRUST_S):
            kept = (options_more.GENERATION, now,
                    options_more.focal_factor())
            self._focal_kept = kept
        return kept[2] * min(self.width(), self.height())

    def _camera(self):
        right, up, forward = self._orientation()
        fx, fy, fz = forward
        ex = self.target[0] - fx * self.distance
        ey = self.target[1] - fy * self.distance
        ez = self.target[2] - fz * self.distance
        return (ex, ey, ez), right, up, forward

    def _project(self, eye, right, up, forward, v):
        dx, dy, dz = v[0] - eye[0], v[1] - eye[1], v[2] - eye[2]
        cx = dx * right[0] + dy * right[1] + dz * right[2]
        cy = dx * up[0] + dy * up[1] + dz * up[2]
        cz = dx * forward[0] + dy * forward[1] + dz * forward[2]
        if self.projection == "Orthographic":
            s = self._focal() / max(self.distance, 1e-6)
            return (self.width() / 2 + s * cx,
                    self.height() / 2 - s * cy, cz)
        if cz < self.NEAR_PLANE:
            return None
        f = self._focal()
        return (self.width() / 2 + f * cx / cz,
                self.height() / 2 - f * cy / cz, cz)

    # ---------------------------------------------------------- painting
    def paintEvent(self, event):
        from .style import tokens
        t = tokens()
        painter = QPainter(self)
        # antialiasing is the single biggest cost; skip it while the user
        # is orbiting/panning for snappy feedback, then repaint crisp on
        # release (see mouseReleaseEvent)
        painter.setRenderHint(QPainter.Antialiasing, self._mode is None)
        if not self._transparent:
            self._fill_background(painter, t)

        eye, right, up, forward = self._camera()
        # the stage (platform & shadow) belongs in an exported picture;
        # the grid is viewport furniture and does not
        if not self._draw_stage(painter, t, eye, right, up, forward) \
                and not self._clean and self.cad_furniture and self.grid:
            self._draw_ground(painter, t, eye, right, up, forward)
        if self.reference_images:
            from . import refimage
            refimage.draw_3d(painter, self.reference_images,
                             lambda v: self._project(eye, right, up,
                                                     forward, v))

        base = QColor(t["select"])
        light = self.light_vector()
        to_eye = (-forward[0], -forward[1], -forward[2])
        half = (light[0] + to_eye[0], light[1] + to_eye[1],
                light[2] + to_eye[2])
        hlen = math.sqrt(sum(c * c for c in half)) or 1.0
        half = tuple(c / hlen for c in half)

        # For an opaque closed solid the back-facing triangles are hidden
        # behind the front ones, so skip them: this roughly halves the
        # polygons projected, sorted and painted. Translucent / wireframe
        # styles need every face, so culling is disabled for them.
        style = self.style
        cull = style not in ("Wireframe", "X-ray")
        tex, tey, tez = to_eye

        # while interacting with a big model, draw the decimated draft;
        # otherwise walk the BSP tree, whose order is exact, and paint
        # its (split) triangles — the centroid sort below is only the
        # fallback for a mesh too big to partition
        tree = self._bsp
        self._gl_drew = False
        if self._gl_active():
            # OpenGL paints the faces (and the edge lines) into an image
            # laid under the overlays; the painter's loop below then has
            # nothing to draw but still collects the selection outline
            info = self._mesh_info() if (self.cavity or self.edges) \
                else None
            # black (2026-11-01, the user: darker lines, black)
            edge_color = QColor(EDGE_COLOR) if self.edges else None
            # the selection is tinted INSIDE the GL pass, depth-tested
            # (glrender._draw_highlight): the flat mask below tinted a
            # part's hidden faces through whatever stood in front
            gl_hi = self.highlight_mesh if self._tints() else None
            image = glrender.renderer().render(
                self, self.mesh, self.colors, info, eye, right, up,
                forward, light, edge_color, highlight=gl_hi,
                highlight_color=QColor(self.HIGHLIGHT_COLOR))
            if image is not None:
                # a snapshot's framebuffer is pixel_ratio times the view
                painter.drawImage(QRectF(0, 0, self.width(), self.height()),
                                  image)
                self._gl_drew = True
            elif self._bsp is None:
                # GL gave up: the painter needs an order from now on —
                # but this runs on EVERY frame, so ask the way set_mesh
                # does and let the model settle first
                if not self._bsp_timer.isActive():
                    self._bsp_timer.start()
        if self._gl_drew:
            mesh, colors, tree = [], None, None
        elif self._fast and self._draft_mesh is not None:
            mesh, colors = self._draft_mesh, self._draft_colors
            tree = None
        elif tree is not None and self._fast \
                and len(tree.tris) > self.DRAFT_ABOVE:
            # splitting grew the tree past the draft threshold: orbit on
            # the lighter unsplit mesh, the exact order returns on release
            mesh, colors = self.mesh, self.colors
            tree = None
        elif tree is not None:
            mesh, colors = tree.tris, tree.colors
        else:
            mesh, colors = self.mesh, self.colors
        hmesh = self._draft_hi if (self._fast and self._draft_hi
                                   is not None) else self.highlight_mesh
        if self._gl_drew:
            hmesh = []                   # already tinted by OpenGL

        # hoist every projection constant out of the per-vertex hot path
        # (the old _project recomputed focal/width/height for each vertex)
        f = self._focal()
        hw = self.width() * 0.5
        hh = self.height() * 0.5
        ex, ey, ez = eye
        rx, ry, rz = right
        uxa, uya, uza = up
        fxa, fya, fza = forward
        lx, ly, lz = light
        hax, hay, haz = half

        near = self.NEAR_PLANE
        ortho = self.projection == "Orthographic"
        scale = f / max(self.distance, 1e-6)       # orthographic px/mm

        def clip_proj(tri):
            """Screen points of *tri*, clipped to the near plane.

            A triangle reaching behind the camera is cut at the plane,
            not dropped: OpenSCAD meshes are full of long slivers that
            run the length of an edge, and in a close-up one far vertex
            slips behind the eye first — dropping the whole sliver
            opened a strip of background across the surface (the
            "white seams"). Returns 3-4 (x, y, depth) points, or None
            when the triangle lies wholly behind the camera."""
            a, b, c = tri
            ax = a[0] - ex; ay = a[1] - ey; az = a[2] - ez
            bx = b[0] - ex; by = b[1] - ey; bz = b[2] - ez
            cx = c[0] - ex; cy = c[1] - ey; cz = c[2] - ez
            z0 = ax * fxa + ay * fya + az * fza
            z1 = bx * fxa + by * fya + bz * fza
            z2 = cx * fxa + cy * fya + cz * fza
            if ortho:                  # parallel rays: nothing to clip
                return ((hw + scale * (ax * rx + ay * ry + az * rz),
                         hh - scale * (ax * uxa + ay * uya + az * uza),
                         z0),
                        (hw + scale * (bx * rx + by * ry + bz * rz),
                         hh - scale * (bx * uxa + by * uya + bz * uza),
                         z1),
                        (hw + scale * (cx * rx + cy * ry + cz * rz),
                         hh - scale * (cx * uxa + cy * uya + cz * uza),
                         z2))
            if z0 >= near and z1 >= near and z2 >= near:
                return ((hw + f * (ax * rx + ay * ry + az * rz) / z0,
                         hh - f * (ax * uxa + ay * uya + az * uza) / z0,
                         z0),
                        (hw + f * (bx * rx + by * ry + bz * rz) / z1,
                         hh - f * (bx * uxa + by * uya + bz * uza) / z1,
                         z1),
                        (hw + f * (cx * rx + cy * ry + cz * rz) / z2,
                         hh - f * (cx * uxa + cy * uya + cz * uza) / z2,
                         z2))
            if z0 < near and z1 < near and z2 < near:
                return None
            ring = ((ax * rx + ay * ry + az * rz,
                     ax * uxa + ay * uya + az * uza, z0),
                    (bx * rx + by * ry + bz * rz,
                     bx * uxa + by * uya + bz * uza, z1),
                    (cx * rx + cy * ry + cz * rz,
                     cx * uxa + cy * uya + cz * uza, z2))
            out = []
            for i in range(3):              # Sutherland-Hodgman, 1 plane
                p = ring[i]
                q = ring[(i + 1) % 3]
                p_in = p[2] >= near
                if p_in:
                    out.append((hw + f * p[0] / p[2],
                                hh - f * p[1] / p[2], p[2]))
                if p_in != (q[2] >= near):
                    t = (near - p[2]) / (q[2] - p[2])
                    out.append((hw + f * (p[0] + (q[0] - p[0]) * t) / near,
                                hh - f * (p[1] + (q[1] - p[1]) * t) / near,
                                near))
            return out

        faces = []
        append = faces.append
        if tree is not None:
            order = tree.order(eye, forward, ortho)
            sequence = ((i, mesh[i]) for i in order)
        else:
            sequence = enumerate(mesh)
        for index, tri in sequence:
            a, b, c = tri
            ux = b[0] - a[0]; uy = b[1] - a[1]; uz = b[2] - a[2]
            vx = c[0] - a[0]; vy = c[1] - a[1]; vz = c[2] - a[2]
            nx = uy * vz - uz * vy
            ny = uz * vx - ux * vz
            nz = ux * vy - uy * vx
            # cull on the raw normal (its sign is scale-independent)
            # before paying for the sqrt normalisation. In perspective
            # the test is against the ray from THIS face to the eye —
            # one constant view direction is only right in orthographic,
            # and threw away visible faces at the silhouette of a
            # torus's hole, leaving a saw-tooth of the far wall showing
            if cull:
                if ortho:
                    facing = nx * tex + ny * tey + nz * tez
                else:
                    facing = (nx * (ex - a[0]) + ny * (ey - a[1])
                              + nz * (ez - a[2]))
                if facing < 0.0:
                    continue
            l2 = nx * nx + ny * ny + nz * nz
            if l2 < 1e-24:
                continue
            pts = clip_proj(tri)
            if pts is None:
                continue
            inv = 1.0 / math.sqrt(l2)
            nx *= inv
            ny *= inv
            nz *= inv
            depth = sum(p[2] for p in pts) / len(pts)
            shade = abs(nx * lx + ny * ly + nz * lz)
            spec = max(nx * hax + ny * hay + nz * haz, 0.0)
            face_color = colors[index] if colors else None
            append((depth, pts, shade, spec, face_color, index))

        # The selected object is NOT drawn into the depth sort: its
        # triangles come from the built-in tessellator while `mesh` may
        # be OpenSCAD's exact render, and no depth bias can reconcile
        # two different tessellations of one surface — sorting them
        # together interleaved the two meshes and striped the selection
        # (zebra). Instead its silhouette is collected here and used as
        # a flat tint mask once the model is painted.
        hi_polys = []
        for tri in hmesh:
            pts = clip_proj(tri)
            if pts is not None:
                hi_polys.append(QPolygonF([QPointF(p[0], p[1])
                                           for p in pts]))

        if tree is None:                        # BSP order is already exact
            faces.sort(key=lambda fc: -fc[0])
        lighting = self._light()                # sliders, None when centred
        # cavity shading and edge lines: per-face tables on the input
        # mesh, reached from a tree piece through its parent. Not on
        # the decimated draft (its indices are its own) nor for the
        # see-through styles.
        info = None
        if (self.cavity or self.edges) and mesh and not self._gl_drew \
                and not (self._fast and self._draft_mesh is not None) \
                and style not in ("Wireframe", "X-ray"):
            info = self._mesh_info()
        parents = tree.parents if tree is not None else None
        sil = {}
        if info is not None and self.edges:
            from . import shading
            front = [False] * len(info.normals)
            for _d, _p, _s, _sp, _c, idx in faces:
                front[parents[idx] if parents else idx] = True
            sil = shading.silhouette(info, front)
            line = QColor(EDGE_COLOR)
            line_pen = QPen(line)
            from . import options_more
            line_pen.setWidthF(options_more.get("edge_width"))

            def draw_edges(parent, piece):
                segs = info.creases.get(parent, ())
                more = sil.get(parent)
                if more:
                    segs = list(segs) + more
                if not segs:
                    return
                if parents is not None:      # only what lies on this piece
                    segs = shading.piece_segments(piece, segs)
                    if not segs:
                        return
                painter.setPen(line_pen)
                for p_, q_ in segs:
                    sp = self._project(eye, right, up, forward, p_)
                    sq = self._project(eye, right, up, forward, q_)
                    if sp is not None and sq is not None:
                        painter.drawLine(QPointF(sp[0], sp[1]),
                                         QPointF(sq[0], sq[1]))
        cavity_on = info is not None and self.cavity
        cavity_strength = 0.5
        edge = QColor(t["border"])
        edge.setAlpha(60)
        pen = QPen(edge)
        pen.setWidthF(0.4)
        wire = QColor(base.darker(115))
        wire.setAlpha(70)
        wire_pen = QPen(wire)
        wire_pen.setWidthF(0.3)
        for _depth, pts, shade, spec, face_color, index in faces:
            poly = QPolygonF([QPointF(p[0], p[1]) for p in pts])
            parent = parents[index] if parents else index
            if face_color is not None and face_color[0]:
                own = QColor(face_color[0])
                hue = max(own.hueF(), 0.0)
                sat = own.saturationF()
                val = own.valueF()
                alpha = max(min(face_color[1], 1.0), 0.15)
            else:                        # uncoloured: dark grey
                own = QColor(PART_COLOR)
                hue = max(own.hueF(), 0.0)
                sat, val = own.saturationF(), own.valueF()
                alpha = 1.0
            face_style = style
            if face_color is not None and len(face_color) > 2 \
                    and style not in ("Wireframe", "X-ray"):
                face_style = MATERIAL_STYLES.get(face_color[2], style)
            color, use_pen = self._style_color(
                face_style, hue, sat, val, shade, spec, base)
            if color is not None and lighting is not None:
                color = self._adjust(color, *lighting)
            if cavity_on and color is not None:
                term = info.cavity[parent]
                if term:
                    from .shading import multiplier
                    h_, s_, v_, a_ = color.getHsvF()
                    v_ = min(max(v_ * multiplier(term, cavity_strength),
                                 0.0), 1.0)
                    color = QColor.fromHsvF(max(h_, 0.0), s_, v_)
                    color.setAlphaF(a_)
            if color is None:                   # wireframe: edges only
                painter.setPen(wire_pen)
                painter.setBrush(Qt.NoBrush)
                painter.drawPolygon(poly)
                continue
            if alpha < 1.0:
                color.setAlphaF(alpha)
            if use_pen is not None:
                face_pen = use_pen
            elif color.alphaF() >= 0.99:
                # opaque: outline each facet in its own fill colour, so
                # there are no facet lines and no anti-aliasing gaps
                # between neighbouring triangles — a smooth surface.
                # A full pixel: at 0.8 the seams of BSP-split facets
                # still let a contrasting face behind show through
                face_pen = QPen(color)
                face_pen.setWidthF(1.0)
            else:
                face_pen = pen              # translucent: faint edges help
            painter.setPen(face_pen)
            painter.setBrush(color)
            painter.drawPolygon(poly)
            if sil is not None and self.edges and info is not None:
                draw_edges(parent, mesh[index])

        if hi_polys and self._tints():   # Edit Mode draws its own
            self._tint_selection(painter, hi_polys)
        if self.overlay and self.reference_images:
            # the photo over the model: where the outline leaves the
            # picture is where the sculpt is wrong
            from . import refimage
            refimage.draw_3d(painter, self.reference_images,
                             lambda v: self._project(eye, right, up,
                                                     forward, v))
        self._draw_anchors(painter, eye, right, up, forward)
        self._draw_selection_lines(painter, eye, right, up, forward)
        self._draw_pick_overlays(painter, eye, right, up, forward)
        if not self._clean:
            # others' drawings over the model (sketch dimensions)
            for draw in getattr(self, "overlay_painters", ()):
                try:
                    draw(painter, lambda v: self._project(
                        eye, right, up, forward, v))
                except Exception:          # never leave the painter open
                    import traceback
                    traceback.print_exc()
        if self.edit_tool is not None and not self._clean:
            try:
                self.edit_tool.paint(painter, lambda v: self._project(
                    eye, right, up, forward, v))
            except Exception:
                # a tool's drawing error must not leave the painter open
                # (Qt then aborted the app — the drag-extrude crash)
                import traceback
                traceback.print_exc()
        if not self._clean:
            self._draw_flash(painter)
        if self._clean:                  # an exported picture: model only
            painter.end()
            return
        if self.cad_furniture and self.corner_triad:
            self._draw_corner_triad(painter, right, up, forward)
            if self.origin_shown:
                self._draw_axes(painter, t, eye, right, up, forward)
        elif self.cad_furniture and self.axes:
            self._draw_axes(painter, t, eye, right, up, forward)
        pair = BACKGROUNDS.get(self.background)
        if pair is None:
            painter.setPen(QColor(t["text"]))
        else:                                  # readable over the chosen bg
            dark = QColor(pair[-1]).lightnessF() < 0.5
            painter.setPen(QColor("#e8e8e8") if dark else QColor("#333333"))
        if self.scale_bar:                     # true at the orbit centre
            from . import scalebar
            scalebar.draw(painter, self.width(), self.height(),
                          scalebar.px_per_unit(self), self.unit,
                          painter.pen().color(), self.real_scale)
        if self.cad_furniture and not self.corner_triad:
            painter.drawText(8, self.height() - 8,
                         language.tr("{source} — {count} triangles "
                                    "· {style}").format(
                             source=self.source, count=len(self.mesh),
                             style=language.tr(self.style))
                         + (" · OpenGL" if self._gl_drew else ""))
        painter.end()

    def _tint_selection(self, painter, polys):
        """Tint the selected object's screen region red, the way
        OpenSCAD's `#` modifier reads.

        The silhouette is filled into an offscreen mask and composited
        with **Multiply**, which buys three things a plain overlay
        cannot: the shading, facet edges and *cut holes* of whatever is
        underneath all survive (multiply keeps dark pixels dark, so a
        bore stays a bore); overlapping faces cannot stack into a
        darker patch, because the mask is flat; and nothing is
        interleaved with the model's own depth sort, so a mismatch
        between OpenSCAD's tessellation and the built-in one can never
        stripe the selection again."""
        mask = QImage(self.size(), QImage.Format_ARGB32_Premultiplied)
        mask.fill(Qt.transparent)
        mp = QPainter(mask)
        mp.setRenderHint(QPainter.Antialiasing,
                         painter.testRenderHint(QPainter.Antialiasing))
        mp.setPen(Qt.NoPen)
        mp.setBrush(QColor(self.HIGHLIGHT_COLOR))
        for poly in polys:
            mp.drawPolygon(poly)
        mp.end()
        mode = painter.compositionMode()
        painter.setCompositionMode(QPainter.CompositionMode_Multiply)
        painter.drawImage(0, 0, mask)
        painter.setCompositionMode(mode)

    @staticmethod
    def _style_color(style, hue, sat, val, shade, spec, base):
        """Map a face's shade/specular to a fill colour for the chosen
        render style. Returns (QColor|None, pen|None); None colour means
        draw edges only (wireframe)."""
        if style == "Wireframe":
            return None, None
        if style in SURFACE_STYLES:
            style = "Matte"          # textured only by the OpenGL shader
        if style == "X-ray":
            # translucent glass — the form reads through overlapping faces
            c = QColor.fromHsvF(hue, sat * 0.6,
                                min(0.6 + 0.4 * shade, 1.0) * val)
            c.setAlphaF(0.13)
            return c, None
        if style == "Matte":
            # flat chalky plastic: desaturated, lighter, no highlight,
            # low shade contrast — clearly distinct from glossy Shaded
            c = QColor.fromHsvF(hue, sat * 0.5,
                                min((0.62 + 0.3 * shade) * val, 1.0))
            return c, None
        if style == "Clay":
            # neutral warm modelling clay — good for reading pure form
            c = QColor.fromHsvF(0.07, 0.20,
                                min((0.5 + 0.45 * shade) * val, 1.0))
            return c, None
        if style == "Toon":
            # cel shading: quantise the light into a few flat bands
            band = round(shade * 3.0) / 3.0
            c = QColor.fromHsvF(hue, min(sat * 0.95, 1.0),
                                min((0.45 + 0.55 * band) * val, 1.0))
            return c, None
        if style == "Brushed metal":
            # near-grey steel with a bright, tight specular streak
            highlight = spec ** 16
            v = min((0.28 + 0.45 * shade) * val + 0.7 * highlight, 1.0)
            s = sat * 0.22 * (1.0 - highlight)
            return QColor.fromHsvF(hue, s, v), None
        if style == "Gold":
            highlight = spec ** 20
            v = min((0.32 + 0.5 * shade) + 0.65 * highlight, 1.0)
            return QColor.fromHsvF(0.125, 0.72 * (1.0 - highlight * 0.6),
                                   v), None
        if style == "Copper":
            highlight = spec ** 20
            v = min((0.30 + 0.5 * shade) + 0.65 * highlight, 1.0)
            return QColor.fromHsvF(0.045, 0.68 * (1.0 - highlight * 0.6),
                                   v), None
        if style == "Glass":
            # see-through, with a sharp glint where the light catches
            glint = spec ** 24
            c = QColor.fromHsvF(hue, sat * 0.55,
                                min((0.55 + 0.35 * shade) * val
                                    + 0.6 * glint, 1.0))
            c.setAlphaF(0.35 + 0.4 * glint)
            return c, None
        if style == "Rubber":
            # dark and dull: no highlight, deep shadows
            return QColor.fromHsvF(hue, min(sat * 0.85, 1.0),
                                   (0.12 + 0.38 * shade) * val), None
        if style == "Skin":
            # soft and warm: low contrast, a faint sheen
            v = min((0.58 + 0.32 * shade) * val + 0.08 * spec ** 4, 1.0)
            return QColor.fromHsvF(hue, min(sat * 0.9 + 0.04, 1.0), v), None
        if style == "Emissive":
            # lights itself: its own colour at full strength, unshaded
            return QColor.fromHsvF(hue, sat, max(val, 0.9)), None
        # Shaded (default): rich, glossy — the reference look
        gloss = spec ** 10
        v = min((0.30 + 0.70 * shade) * val + 0.45 * gloss, 1.0)
        return QColor.fromHsvF(hue, min(sat * 1.1, 1.0), v), None

    #: automatic (bounding-box) anchors: one uniform, subtle colour —
    #: only the origin and the user's picked anchors stand out.
    AUTO_ANCHOR_COLOR = "#7f9db8"
    PICKED_ANCHOR_COLOR = "#f0269e"
    ORIGIN_ANCHOR_COLOR = "#ffcf40"

    def _marker_label(self, painter, x, y, text, color):
        """Bold label with a dark halo so it reads on any background."""
        if not text:
            return
        halo = QPen(QColor(0, 0, 0, 190))
        painter.setPen(halo)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                if dx or dy:
                    painter.drawText(QPointF(x + dx, y + dy), text)
        painter.setPen(QPen(QColor(color)))
        painter.drawText(QPointF(x, y), text)

    #: how near the cursor an automatic anchor must be to show
    ANCHOR_SHOW_PX = 40

    def _draw_anchors(self, painter, eye, right, up, forward):
        """The selected Object's attachment points. Automatic anchors
        are small uniform dots; the origin is an RGB triad; the user's
        picked anchors are big haloed markers with an arrow and their
        name — unmissable."""
        if not self.anchor_markers or self._fast:
            return
        font = painter.font()
        font.setBold(True)
        font.setPointSizeF(8.5)
        painter.setFont(font)
        tick = self.distance / 14.0

        def project(p):
            return self._project(eye, right, up, forward, p)

        # 1. automatic bbox anchors: shown only while snapping, and only
        #    those near the cursor (2026-10-31, the user: "only visible
        #    when we are going to snap, not all the time")
        auto = QColor(self.AUTO_ANCHOR_COLOR)
        auto.setAlpha(170)
        painter.setPen(QPen(auto, 1.0))
        painter.setBrush(auto)
        near = self._hover_pos if self._pick_cb is not None else None
        for marker in self.anchor_markers:
            if near is None:
                break
            if marker.get("kind") not in ("face", "edge", "corner"):
                continue
            head = project(marker["pos"])
            if head is not None and math.hypot(
                    head[0] - near.x(), head[1] - near.y()) \
                    <= self.ANCHOR_SHOW_PX:
                r = 2.6 if marker["kind"] == "face" else 1.8
                painter.drawEllipse(QPointF(head[0], head[1]), r, r)

        # 2. the origin: a small RGB triad + yellow hub (hidden in
        # SolidWorks' look until the Origin row shows it)
        for marker in self.anchor_markers:
            if marker.get("kind") != "origin":
                continue
            if self.corner_triad and not self.origin_shown:
                continue
            pos = marker["pos"]
            head = project(pos)
            if head is None:
                continue
            for axis, color in (((tick, 0, 0), "#d64545"),
                                ((0, tick, 0), "#3f9e4d"),
                                ((0, 0, tick), "#3a6fd8")):
                tip = project((pos[0] + axis[0] * 0.8,
                               pos[1] + axis[1] * 0.8,
                               pos[2] + axis[2] * 0.8))
                if tip is not None:
                    painter.setPen(QPen(QColor(color), 1.8))
                    painter.drawLine(QPointF(head[0], head[1]),
                                     QPointF(tip[0], tip[1]))
            hub = QColor(self.ORIGIN_ANCHOR_COLOR)
            painter.setPen(QPen(QColor(255, 255, 255, 230), 2.0))
            painter.setBrush(hub)
            painter.drawEllipse(QPointF(head[0], head[1]), 4.0, 4.0)
            self._marker_label(painter, head[0] + 8, head[1] - 6,
                               marker.get("name", "Origin"),
                               self.ORIGIN_ANCHOR_COLOR)

        # 3. picked anchors: white-haloed marker, arrow, bold name
        pink = QColor(self.PICKED_ANCHOR_COLOR)
        for marker in self.anchor_markers:
            if marker.get("kind") != "custom":
                continue
            pos = marker["pos"]
            d = marker["dir"]
            head = project(pos)
            tip = project((pos[0] + d[0] * tick * 1.3,
                           pos[1] + d[1] * tick * 1.3,
                           pos[2] + d[2] * tick * 1.3))
            if head is None:
                continue
            if tip is not None:
                # white halo under the arrow, then the arrow itself
                painter.setPen(QPen(QColor(255, 255, 255, 220), 4.5))
                painter.drawLine(QPointF(head[0], head[1]),
                                 QPointF(tip[0], tip[1]))
                painter.setPen(QPen(pink, 2.2))
                painter.drawLine(QPointF(head[0], head[1]),
                                 QPointF(tip[0], tip[1]))
                # arrowhead: two short barbs back from the tip
                vx, vy = tip[0] - head[0], tip[1] - head[1]
                length = (vx * vx + vy * vy) ** 0.5 or 1.0
                vx, vy = vx / length, vy / length
                for s in (1.0, -1.0):
                    bx = tip[0] - 8.0 * vx + 4.5 * s * -vy
                    by = tip[1] - 8.0 * vy + 4.5 * s * vx
                    painter.drawLine(QPointF(tip[0], tip[1]),
                                     QPointF(bx, by))
            painter.setPen(QPen(QColor(255, 255, 255, 235), 2.4))
            painter.setBrush(pink)
            painter.drawEllipse(QPointF(head[0], head[1]), 5.5, 5.5)
            self._marker_label(painter, head[0] + 9, head[1] - 7,
                               marker.get("name", ""),
                               self.PICKED_ANCHOR_COLOR)

    #: pick-mode pre-highlight (hover) and the pinned first snap click.
    HOVER_PICK_COLOR = "#2f9df0"
    PINNED_PICK_COLOR = "#ff9b2f"

    def _draw_pick_desc(self, painter, project, desc, label, color):
        """One picked/hovered face or edge: translucent face fill (or a
        thick edge run), a marker dot and a haloed name label."""
        col = QColor(color)
        if desc.get("tris"):
            fill = QColor(col)
            fill.setAlpha(80)
            painter.setPen(Qt.NoPen)
            painter.setBrush(fill)
            for a, b, c in desc["tris"]:
                pa, pb, pc = project(a), project(b), project(c)
                if pa is None or pb is None or pc is None:
                    continue
                painter.drawPolygon(QPolygonF([
                    QPointF(pa[0], pa[1]), QPointF(pb[0], pb[1]),
                    QPointF(pc[0], pc[1])]))
        if desc.get("seg"):
            a, b = desc["seg"]
            pa, pb = project(a), project(b)
            if pa is not None and pb is not None:
                painter.setPen(QPen(QColor(255, 255, 255, 200), 5.0))
                painter.drawLine(QPointF(pa[0], pa[1]),
                                 QPointF(pb[0], pb[1]))
                painter.setPen(QPen(col, 3.0))
                painter.drawLine(QPointF(pa[0], pa[1]),
                                 QPointF(pb[0], pb[1]))
        head = project(desc["pos"])
        if head is not None:
            painter.setPen(QPen(QColor(255, 255, 255, 230), 1.6))
            painter.setBrush(col)
            painter.drawEllipse(QPointF(head[0], head[1]), 4.0, 4.0)
            self._marker_label(painter, head[0] + 8, head[1] - 6,
                               label, color)

    def flash(self, text, ms=6000):
        """Show *text* across the top of the view for *ms*."""
        self._flash_text = str(text or "")
        self._flash_timer.start(int(ms))
        self.update()

    def _end_flash(self):
        self._flash_text = ""
        self.update()

    def _draw_flash(self, painter):
        if not self._flash_text or self._pick_cb is not None:
            return
        font = painter.font()
        font.setBold(True)
        font.setPointSizeF(9.5)
        painter.setFont(font)
        metrics = painter.fontMetrics()
        w = min(metrics.horizontalAdvance(self._flash_text) + 28,
                self.width() - 16)
        h = metrics.height() + 12
        # under the lighting and navigation bars
        rect = QRectF((self.width() - w) / 2.0, 48.0, w, h)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(140, 60, 20, 225))
        painter.drawRoundedRect(rect, 6.0, 6.0)
        painter.setPen(QColor("#fff6ee"))
        painter.drawText(rect, Qt.AlignCenter, metrics.elidedText(
            self._flash_text, Qt.ElideRight, int(w - 16)))

    def _draw_selection_lines(self, painter, eye, right, up, forward):
        """A selected 2D sketch shape: its outline on its plane, bold
        (MainWindow._selection_outlines), not a filled patch."""
        self._draw_selection_labels(painter, eye, right, up, forward)
        lines = getattr(self, "selection_lines", None)
        if not lines or self._clean:
            return
        from PyQt5.QtCore import QPointF
        pen = QPen(QColor(255, 120, 0), 3.0)
        pen.setCosmetic(True)
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setPen(pen)
        for line in lines:
            pts = [self._project(eye, right, up, forward, v) for v in line]
            for a, b in zip(pts, pts[1:]):
                if a is not None and b is not None:
                    painter.drawLine(QPointF(a[0], a[1]),
                                     QPointF(b[0], b[1]))
        painter.restore()

    def _tints(self):
        """Is the selection tinted? Not under a tool drawing its own
        (Edit Mode) — but an extrude's arrow follows the selection and
        its solid stays lit (2026-11-01, the user saw nothing)."""
        tool = self.edit_tool
        return tool is None or bool(getattr(tool, "auto", False))

    def _draw_selection_labels(self, painter, eye, right, up, forward):
        """What a selected feature was made with, on the model: a
        fillet's R48 on each edge it rounds."""
        labels = getattr(self, "selection_labels", None)
        if not labels or self._clean:
            return
        from PyQt5.QtCore import QPointF, QRectF
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        font = painter.font()
        font.setBold(True)
        painter.setFont(font)
        fm = painter.fontMetrics()
        self.label_hits = []           # (rect, ref) for the right-click
        for label in labels:
            p, text = label[0], label[1]
            q = self._project(eye, right, up, forward, p)
            if q is None:
                continue
            w = fm.horizontalAdvance(text) + 10
            rect = QRectF(q[0] - w / 2, q[1] - fm.height() / 2 - 2, w,
                          fm.height() + 4)
            if len(label) > 2:
                self.label_hits.append((QRectF(rect), label[2]))
            painter.setPen(QPen(QColor(21, 101, 192), 1.2))
            painter.setBrush(QColor(255, 255, 255, 235))
            painter.drawRoundedRect(rect, 4, 4)
            painter.drawText(rect, Qt.AlignCenter, text)
        painter.restore()

    def _draw_pick_lines(self, painter, eye, right, up, forward):
        """Lines a pick wants seen while it is armed — the edges between
        a sketch's regions for Selected Contours (sketch_regions)."""
        from PyQt5.QtCore import QPointF
        pen = QPen(QColor(20, 90, 200), 1.6)
        pen.setCosmetic(True)
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setPen(pen)
        hot = QPen(QColor(255, 140, 0), 3.2)    # the row picked in a
        hot.setCosmetic(True)                   # tool window's list
        for lines, p in ((self.pick_lines, pen),
                         (getattr(self, "pick_lines_hot", None) or [], hot)):
            painter.setPen(p)
            for line in lines:
                pts = [self._project(eye, right, up, forward, v)
                       for v in line]
                for a, b in zip(pts, pts[1:]):
                    if a is not None and b is not None:
                        painter.drawLine(QPointF(a[0], a[1]),
                                         QPointF(b[0], b[1]))
        painter.restore()

    def _draw_pick_overlays(self, painter, eye, right, up, forward):
        """Pick mode's visual state: what the cursor is over, what the
        first snap click grabbed, and what to do next."""
        if self._pick_pinned is None and self._pick_cb is None:
            return
        if getattr(self, "pick_lines", None) or \
                getattr(self, "pick_lines_hot", None):
            self._draw_pick_lines(painter, eye, right, up, forward)

        def project(p):
            return self._project(eye, right, up, forward, p)

        font = painter.font()
        font.setBold(True)
        font.setPointSizeF(8.5)
        painter.setFont(font)
        if self._pick_pinned is not None:
            desc, label = self._pick_pinned
            self._draw_pick_desc(painter, project, desc, label,
                                 self.PINNED_PICK_COLOR)
        if self._pick_cb is not None and self._pick_hover is not None:
            desc, label = self._pick_hover
            self._draw_pick_desc(painter, project, desc, label,
                                 self.HOVER_PICK_COLOR)
        if self._pick_cb is not None and self._pick_banner:
            font.setPointSizeF(9.5)
            painter.setFont(font)
            metrics = painter.fontMetrics()
            w = metrics.horizontalAdvance(self._pick_banner) + 24
            h = metrics.height() + 10
            rect = QRectF((self.width() - w) / 2.0, 8.0, w, h)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(20, 26, 32, 215))
            painter.drawRoundedRect(rect, 6.0, 6.0)
            painter.setPen(QColor("#f2f6fa"))
            painter.drawText(rect, Qt.AlignCenter, self._pick_banner)

    def _draw_ground(self, painter, t, eye, right, up, forward):
        """The ground grid, endless (2026-10-31, the user: "make the grid
        infinite"): a 1-2-5 step that follows the zoom, centred under
        the camera's target, every tenth line stronger, out to far beyond
        the view, and melting into the background at the horizon."""
        from .stage import Stage, _ground_homography
        ortho = self.projection == "Orthographic"
        if not ortho and eye[2] <= 1e-6 or ortho and forward[2] > -1e-3:
            return                                  # seen from below
        step = 10.0 ** math.floor(math.log10(max(self.distance / 25.0,
                                                 1e-9)))
        for k in (2.0, 5.0):
            if step * k <= self.distance / 25.0:
                step *= k
        hom = _ground_homography(self, eye, right, up, forward, 0.0)
        base = QColor(t["border"])
        for spacing, count, width, alpha in ((step, 60, 0.6, 150),
                                             (step * 10, 60, 1.0, 230)):
            ox = round(self.target[0] / spacing) * spacing
            oy = round(self.target[1] / spacing) * spacing
            span = spacing * count
            path = QPainterPath()
            for i in range(-count, count + 1):
                x, y = ox + i * spacing, oy + i * spacing
                path.moveTo(x, oy - span)
                path.lineTo(x, oy + span)
                path.moveTo(ox - span, y)
                path.lineTo(ox + span, y)
            color = QColor(base)
            color.setAlpha(alpha)
            pen = QPen(color)
            pen.setWidthF(width)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawPath(hom.map(path))
        far = QPainterPath()
        r = step * 10 * 60
        far.addEllipse(QPointF(self.target[0], self.target[1]), r, r)
        painter.setPen(Qt.NoPen)
        Stage._fade_horizon(self, painter, hom.map(far), eye, forward,
                            0.0, t, ortho)

    def _draw_corner_triad(self, painter, right, up, forward):
        """SolidWorks' reference triad: three short coloured arrows in
        the bottom-left corner turning with the view, above the scale
        bar."""
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        font = painter.font()
        font.setBold(True)
        font.setPixelSize(10)
        painter.setFont(font)
        o = QPointF(34, self.height() - 70)
        size = 22
        order = sorted(range(3), key=lambda k: forward[k])
        for k in reversed(order):                  # nearest drawn last
            colour = ("#d64545", "#3f9e4d", "#3a6fd8")[k]
            dx, dy = size * right[k], -size * up[k]
            tip = QPointF(o.x() + dx, o.y() + dy)
            pen = QPen(QColor(colour))
            pen.setWidthF(2.0)
            pen.setCapStyle(Qt.RoundCap)
            painter.setPen(pen)
            painter.drawLine(o, tip)
            painter.drawText(QPointF(tip.x() + dx * 0.3 - 3,
                                     tip.y() + dy * 0.3 + 4), "XYZ"[k])
        painter.restore()

    def _draw_axes(self, painter, t, eye, right, up, forward):
        origin = self._project(eye, right, up, forward, (0, 0, 0))
        if origin is None:
            return
        scale = self.distance / 8.0
        font = painter.font()
        font.setBold(True)
        painter.setFont(font)
        for axis, label, color in (((scale, 0, 0), "X", "#d64545"),
                                   ((0, scale, 0), "Y", "#3f9e4d"),
                                   ((0, 0, scale), "Z", "#3a6fd8")):
            tip = self._project(eye, right, up, forward, axis)
            if tip:
                pen = QPen(QColor(color))
                pen.setWidthF(1.6)
                painter.setPen(pen)
                painter.drawLine(QPointF(origin[0], origin[1]),
                                 QPointF(tip[0], tip[1]))
                painter.drawText(QPointF(tip[0] + 3, tip[1] - 3),
                                 label)

    # ------------------------------------------------------------- mouse
    def event(self, event):
        kind = event.type()
        if kind == QEvent.ShortcutOverride and \
                event.key() == Qt.Key_Escape and \
                getattr(self.edit_tool, "_xform", None) is not None:
            event.accept()            # Esc cancels the drag, not Edit Mode
            return True
        if kind == QEvent.ShortcutOverride and self.edit_tool is not None \
                and hasattr(self.edit_tool, "wants_key") \
                and self.edit_tool.wants_key(event):
            event.accept()            # Edit Mode's G / E / M beat the menus
            return True
        if kind == QEvent.ShortcutOverride and event.key() in (
                Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down) and \
                not event.modifiers() & Qt.AltModifier and \
                self.edit_tool is None:
            event.accept()            # Ctrl/Cmd+arrows beat the tree's
            return True
        if kind == QEvent.KeyPress and event.key() == Qt.Key_Tab and \
                not event.modifiers() & (Qt.ControlModifier
                                         | Qt.AltModifier):
            self.tab_pressed.emit()   # not a focus move: Edit Mode
            return True
        return super().event(event)

    def mousePressEvent(self, event):
        outside = getattr(self, "outside_hook", None)
        if outside is not None and event.button() == Qt.LeftButton \
                and getattr(self, "_dim3d_editor", None) is not None:
            try:
                if outside(event.pos()):    # a typed value: click away
                    event.accept()
                    return
            except Exception:
                import traceback
                traceback.print_exc()
        if self.edit_tool is not None and self._pick_cb is None \
                and self.edit_tool.mouse_press(event):
            return
        if event.button() == Qt.LeftButton and self._pick_cb is None:
            # others' clickable drawings (a sketch dimension's value)
            for hook in getattr(self, "click_hooks", ()):
                try:
                    if hook(event.pos()):
                        event.accept()
                        return
                except Exception:
                    import traceback
                    traceback.print_exc()
        if self._pick_cb is not None:
            # picking: a drag still turns (left) or pans (right / middle)
            # the view; only a CLICK — released where it was pressed —
            # picks (the user: rotating lost the pick). Done / Select /
            # Esc end it.
            self._pick_down = (event.pos(), event.button())
        else:
            self._pick_down = None
        self._right_down = event.pos() \
            if event.button() == Qt.RightButton else None
        self._left_still = event.pos() if (
            event.button() == Qt.LeftButton and self._pick_cb is None
            and self.edit_tool is None) else None
        self._last = event.pos()
        if event.button() == Qt.LeftButton:
            self._mode = "orbit"
        else:                       # by the mouse scheme in Options
            from . import options_more
            self._mode = options_more.mode_for(event.button(),
                                               event.modifiers())
        if event.button() == Qt.MiddleButton and \
                getattr(self.edit_tool, "middle_orbits", False):
            # a sketch tool draws with the left button: the middle one
            # turns the view meanwhile, as SolidWorks' does
            self._mode = "orbit"
        self._begin_fast()

    def mouseReleaseEvent(self, event):
        for hook in getattr(self, "release_hooks", ()):
            try:
                if hook(event.pos()):
                    event.accept()
                    self._last = None
                    self._mode = None
                    return
            except Exception:
                import traceback
                traceback.print_exc()
        if self.edit_tool is not None and self._pick_cb is None \
                and self.edit_tool.mouse_release(event):
            self._last = None
            self._mode = None
            return
        down = getattr(self, "_pick_down", None)
        self._pick_down = None
        if self._pick_cb is not None and down is not None and \
                down[1] == Qt.LeftButton and \
                (event.pos() - down[0]).manhattanLength() <= 4:
            self._last = None
            self._mode = None
            self._fast = False
            self._run_pick(event.pos().x(), event.pos().y())
            return
        right = getattr(self, "_right_down", None)
        self._right_down = None
        if right is not None and event.button() == Qt.RightButton and \
                self._pick_cb is None and \
                (event.pos() - right).manhattanLength() <= 4:
            # SolidWorks: a right CLICK is the menu, the middle drag pans
            self._last = None
            self._mode = None
            self._fast = False
            self.update()
            self.context_requested.emit(event.pos())
            return
        still = getattr(self, "_left_still", None)
        self._left_still = None
        if still is not None and event.button() == Qt.LeftButton and \
                (event.pos() - still).manhattanLength() <= 4 and \
                self.empty_click(event.pos().x(), event.pos().y()):
            self.empty_clicked.emit()
        self._last = None
        self._mode = None
        self._fast = False
        self.update()                     # repaint the final frame crisp

    def empty_click(self, x, y):
        """True when a still left click at (x, y) hits no model face
        (2026-12-07, by mouse: a click on empty space never let go of a
        selected feature, so the next Boss / Cut picked ITS regions)."""
        from . import anchors
        if not self.mesh:
            return True
        eye, right, up, forward = self._camera()
        try:
            index, _point = anchors.pick(
                self.mesh, lambda v: self._project(eye, right, up,
                                                   forward, v), x, y)
        except Exception:
            return False
        return index is None

    def mouseMoveEvent(self, event):
        if self.edit_tool is not None and self._pick_cb is None \
                and self.edit_tool.mouse_move(event):
            return
        for hook in getattr(self, "move_hooks", ()):
            try:
                if hook(event.pos()):
                    event.accept()
                    return
            except Exception:
                import traceback
                traceback.print_exc()
        if self._pick_cb is not None and self._last is None:
            self._queue_hover(event.pos())    # pre-highlight the target
            return
        if self._last is None:
            return
        delta = event.pos() - self._last
        self._last = event.pos()
        self.user_moved = True                # you own the view now
        if self._mode == "orbit":
            from . import options_more
            k = 0.5 * options_more.get("orbit_speed") / 100.0
            self.yaw = (self.yaw - delta.x() * k) % 360.0
            # free vertical orbit — wrap instead of clamping at the poles
            # so you can tumble the model right over the top
            self.pitch = (self.pitch + delta.y() * k + 180.0) \
                % 360.0 - 180.0
        else:
            _eye, right, up, _fwd = self._camera()
            scale = self.distance / 600.0
            for i in range(3):
                self.target[i] -= right[i] * delta.x() * scale
                self.target[i] += up[i] * delta.y() * scale
        self.update()

    def wheelEvent(self, event):
        if self.edit_tool is not None and self.edit_tool.wheel(event):
            return
        self.user_moved = True
        from . import options_more
        closer = event.angleDelta().y() > 0
        if options_more.get("reverse_zoom"):
            closer = not closer
        factor = 0.87 if closer else 1.15
        old = self.distance
        self.distance = max(self.MIN_DISTANCE,
                            min(self.MAX_DISTANCE, self.distance * factor))
        if options_more.get("zoom_to_cursor") and old > 0:
            # keep the point under the pointer where it is (on the
            # target's plane): move the target toward it as we close in
            _eye, right, up, _fwd = self._camera()
            pos = event.pos()
            per_px = old / self._focal()
            dx = (pos.x() - self.width() / 2.0) * per_px
            dy = (self.height() / 2.0 - pos.y()) * per_px
            t = 1.0 - self.distance / old
            for i in range(3):
                self.target[i] += (right[i] * dx + up[i] * dy) * t
        self._begin_fast()                # draft while zooming...
        self._idle.start()                # ...back to crisp when it stops
        self.update()

    def mouseDoubleClickEvent(self, event):
        if self.edit_tool is not None:
            # a fast second click, not Fit (Qt sends no second press)
            if not self.edit_tool.mouse_press(event):
                self.mousePressEvent(event)
            return
        hook = getattr(self, "double_click_hook", None)
        if hook is not None and event.button() == Qt.LeftButton:
            try:
                if hook(event.pos()):       # a feature's depth
                    event.accept()
                    return
            except Exception:
                import traceback
                traceback.print_exc()
        # glide to the fitted view, and back on the next double-click
        from . import view_anim
        view_anim.toggle_3d(self)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape and self._pick_cb is not None:
            self.cancel_pick()
            return
        if self.edit_tool is not None and self.edit_tool.key_press(event):
            return
        if self._arrow_turn(event):
            return
        super().keyPressEvent(event)

    ARROW_STEP = 5.0

    def _arrow_turn(self, event):
        """Arrows, with or without Ctrl / Cmd, turn the view (Left/Right
        about Z, Up/Down tilt); Shift+arrows pan (the Welcome tip)."""
        key = event.key()
        if key not in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down):
            return False
        if event.modifiers() & Qt.AltModifier:
            return False
        sx = {Qt.Key_Left: -1, Qt.Key_Right: 1}.get(key, 0)
        sy = {Qt.Key_Down: -1, Qt.Key_Up: 1}.get(key, 0)
        if event.modifiers() & Qt.ShiftModifier:
            from . import viewnav
            viewnav.pan_3d(self, sx, sy)
        else:
            self.yaw = (self.yaw - sx * self.ARROW_STEP) % 360.0
            self.pitch = max(-89.0, min(89.0, self.pitch
                                        - sy * self.ARROW_STEP))
            self.user_moved = True
            self.update()
        event.accept()
        return True
