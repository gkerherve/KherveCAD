"""The ribbon the Fusion and SolidWorks Interface Styles put under the
quick-access row (toolbar_style.py): the horizontal bar's tools on tabs.

Both styles share the tabs and their panels (`TABS`, `PANELS`) and lay a
panel out the way the program they imitate does:

- **Fusion** — tabs on top (SOLID, FORM...), a workspace button at the
  left; each panel is a row of icons with its name underneath in
  capitals and a ▾ that lists the whole panel.
- **SolidWorks** — the CommandManager: the panel's first tool a large
  button with its name under it, the rest small buttons with their
  names beside them in columns of three, a line between panels, the tabs
  underneath. When the window is too narrow for the names the small
  buttons drop them (SolidWorks does the same).

Nothing here owns an action: the buttons show the window's own actions
(`toolbars.make_bar_actions`), so a ribbon can be thrown away and built
again at any time.

Copyright (C) 2026 Gwilherm Kerherve

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.
"""

import re

from PyQt5.QtCore import QSettings, QSize, Qt, QTimer
from PyQt5.QtWidgets import (QAction, QFrame, QGridLayout, QHBoxLayout,
                             QMenu, QSizePolicy, QStackedWidget, QTabBar,
                             QToolButton, QVBoxLayout, QWidget)

from . import icons, language, toolbars, tooltips

_SETTINGS = ("Kherve", "KherveCAD")
TAB_KEY = "ribbon/tab"

from .ribbon_library import PANELS as _LIBRARY_PANELS  # noqa: E402

#: (key, Fusion title, SolidWorks title, panel keys)
TABS = [
    # the vertical bar's tools live on the ribbon too (2026-10-19, the
    # user: Fusion has no tool column — sketching is a tab of its own)
    # grouped like Fusion's SKETCH tab (CREATE / MODIFY / INSERT)
    ("sketch", "SKETCH", "Sketch", ["sketch", "sketch_shapes",
                                    "sketch_modify", "sketch_constrain",
                                    "sketch_insert", "sketch_view"]),
    # (2026-10-20, the user asked for a check that every menu command is
    # on the ribbon, grouped where Fusion would put it: the mechanical
    # features, a SURFACE tab, SubD in FORM, figures in CHARACTER, the
    # assembly tools, imports, Shell in MODIFY)
    ("features", "SOLID", "Features",
     ["create", "extrude", "cuts", "mechanical", "transform", "snap",
      "combine", "finish", "logic", "assemble", "reference",
      "solid_insert"]),
    # SolidCraft's / SolidWorks' SHEET METAL tab (2026-10-27, the user)
    ("sheetmetal", "SHEET METAL", "Sheet Metal",
     ["sheet_create", "sheet_modify", "sheet_export"]),
    ("form", "FORM", "Sculpt", ["form_create", "deform", "edit"]),
    ("character", "CHARACTER", "Character", ["figures", "character"]),
    ("surface", "SURFACE", "Surfaces",
     ["curves", "surfaces", "surface_edit"]),
    ("inspect", "INSPECT", "Evaluate",
     ["analyse", "checks", "dimension"]),
    # everything that turns the model into something handed on —
    # drawings, files, pictures (2026-10-20, the user: "something called
    # publish ... the blueprint, the P&ID, publish to Printables, the
    # export to videos"; the drawings had wandered INSPECT -> UTILITIES)
    ("publish", "PUBLISH", "Publish",
     ["documents", "pub_share", "pub_media"]),
    ("utilities", "UTILITIES", "Utilities",
     ["document", "util_addins", "util_utility"]),
    # every builder window (2026-10-19, the user: "where are all the
    # builders?") — the Tools menu's Builders section
    ("build", "BUILD", "Builders", ["builders"]),
    # the Library menu's subjects, one button each (2026-11-09, the
    # user: "we should have a library tab, this is really a big thing")
    ("library", "LIBRARY", "Library", list(_LIBRARY_PANELS)),
    # the OpenSCAD-only tools, off SolidWorks' Features and Sketch tabs
    # (2026-12-12, the user: too many icons); filled by SW_MOVED only.
    # "Extras", hidden until ticked, one named flyout a family
    # (same day, the user: an "OpenSCAD" tab named the engine, not what
    # the buttons do)
    ("openscad", "EXTRAS", "Extras", []),
]

#: SolidWorks' own CommandManager order (2026-10-27, the user): Features
#: first, Sketch beside it, then Surfaces, Sheet Metal and Evaluate; the
#: tabs SolidWorks has no counterpart for follow
SW_ORDER = ["features", "sketch", "surface", "sheetmetal", "inspect",
            "openscad", "library", "form", "character", "publish", "utilities", "build"]


#: panels SolidWorks keeps off its Features tab (2026-10-27, the user:
#: "the feature tab seems to have so many things"): SolidWorks' Features
#: holds the features only — inserting files and parts is the Insert
#: menu's, so the imports go with the options to Utilities
SW_MOVED = {"solid_insert": "utilities",
            # OpenSCAD's own tools: SolidWorks has no primitives, loops
            # or 2D shape kits on its tabs (2026-12-12, the user)
            "create": "openscad", "mechanical": "openscad",
            "logic": "openscad", "openscad_ops": "openscad",
            "sketch_shapes": "openscad"}

#: the everyday solids put back on SolidWorks' Features tab as ONE
#: "Primitives" flyout after the cuts (2026-12-12, the user); the rest of
#: the OpenSCAD tools stay in the Insert menu and the hidden tab
FEATURE_PRIMITIVES = ["cube", "sphere", "cylinder", "capsule", "ellipsoid",
                      "rounded_box", "polyhedron_solid"]


#: SolidWorks' own Features tab, panel by panel (2026-12-13, the user:
#: "exactly like SolidWorks"): key -> (title, tool keys, large count).
#: Snap, Combine and Move follow at the end (the user's choice B).
SW_FEATURES = {
    "sw_boss": ("Boss/Base", ["linear_extrude", "rotate_extrude", "sweep",
                              "section_loft", "drag_extrude"], 2),
    "sw_cut": ("Cut", ["extruded_cut", "hole_wizard", "revolved_cut",
                       "swept_cut", "lofted_cut", "boundary_cut"], 3),
    "sw_feat": ("Features", ["fillet", "full_round", "bevel",
                             "linear_pattern", "circular_pattern",
                             "fill_pattern", "rib", "draft", "shell",
                             "wrap", "dome", "curve_deform", "push_pull",
                             "bisect", "mirror"], 2),
    "sw_ref": ("Reference Geometry", ["ref_plane_tool", "ref_plane_offset",
                                      "ref_plane_3pt", "ref_plane_angle",
                                      "ref_plane_parallel", "ref_axis",
                                      "ref_axis_planes", "ref_point"], 1),
    "sw_move": ("Move", ["translate", "rotate", "scale", "gumball"], 0),
}
SW_FEATURE_TAB = ["sw_boss", "sw_cut", "sw_feat", "sw_ref", "sw_move",
                  "snap", "combine"]
_SW_SOURCES = ["extrude", "cuts", "transform", "finish", "reference"]


def tab_order(fusion):
    """The TABS entries in the order the style shows them."""
    if fusion:
        return [t for t in TABS if t[3]]
    tabs = []
    for key, f, w, panels in TABS:
        panels = [p for p in panels if SW_MOVED.get(p, key) == key] + \
            [p for p, to in SW_MOVED.items() if to == key]
        if key == "features":
            panels = list(SW_FEATURE_TAB)
        tabs.append((key, f, w, panels))
    tabs = [t for t in tabs if t[3]]
    by_key = {t[0]: t for t in tabs}
    return [by_key[k] for k in SW_ORDER if k in by_key] + \
        [t for t in tabs if t[0] not in SW_ORDER]


#: panels that are not operation families: key -> title
EXTRA_PANELS = {"primitives": "Primitives",
                "reference": "Reference Geometry", "pattern": "Pattern",
                "snap": "Snap",
                "sheet_create": "Create", "sheet_modify": "Modify",
                "sheet_export": "Export", "cuts": "Cut", "pub_share": "Share", "pub_media": "Pictures & video",
                "util_make": "Make", "openscad_ops": "Operations", "util_addins": "Add-ins",
                "util_utility": "Utility", "assemble_more": "Assemble", "mechanical": "Features", "_mechanical_menu": "Features", "_move_tools": "Move", "curves": "Curves",
                "surfaces": "From curves", "surface_edit": "Edit surfaces", "form_create": "Create form",
                "figures": "Figures", "solid_insert": "Insert",
                "sketch_shapes": "Shapes", "shapes3d": "Shapes",
                "document": "Options", "checks": "Evaluate", "dimension": "Dimension",
                "builders": "Builders", "sketch": "Create", "create": "Create",
                "sketch_modify": "Modify", "sketch_insert": "Insert",
                "sketch_constrain": "Constraints",
                "sketch_view": "View",
                "assemble": "Assemble", "edit": "Edit mesh",
                "analyse": "Analyse", "documents": "Drawings"}
#: SolidWorks panels whose tools are all large buttons
ALL_LARGE = {"builders", "edit", "analyse", "documents", "sketch_view"}

#: icon sizes (px)
FUSION_ICON = QSize(26, 26)
SW_LARGE = QSize(30, 30)
SW_SMALL = QSize(18, 18)
#: icons a Fusion panel shows before the rest wait in its ▾ menu, by
#: how many panels share the tab (a tab of one panel has room for more)
FUSION_SHOWN = {1: 12, 2: 7}
#: the Inspect menu's other commands on the INSPECT tab (2026-10-19,
#: the user: the menu had far more than the tab): classic menu path,
#: glyph for an item that has no icon of its own
MENU_PANELS = {
    # SolidWorks' Reference Geometry (refgeom_ui, 2026-10-27)
    "reference": [
        ("insert/reference geometry/plane", None),
        ("insert/reference geometry/plane offset from a face", None),
        ("insert/reference geometry/plane through three points", None),
        ("insert/reference geometry/plane at an angle through an edge", None),
        ("insert/reference geometry/plane parallel to a main plane", None),
        ("insert/reference geometry/axis of a round face or edge", None),
        ("insert/reference geometry/axis where two planes meet", None),
        ("insert/reference geometry/point", None),
        ("insert/reference geometry/sketch in 3d (rectangle, circle, line)", None),
        ("insert/reference geometry/extrude up to a face", None),
        ("insert/reference geometry/measure (click two things)", None),
    ],
    "checks": [("analyse/mass by feature", "mdi.format-list-numbered"),
               ("analyse/compare with drawing",
                "mdi.layers-search-outline"),
               ("analyse/heat map", "mdi.thermometer"),
               ("analyse/check sharp edges", "mdi.angle-acute"),
               ("analyse/check fits & tolerances", "mdi.arrow-collapse-horizontal"),
               ("analyse/check welds", "mdi.fire"),
               ("view/compare to reference image (overlay)",
                "mdi.image-filter-center-focus")],
    # Insert ▸ Shapes & patterns on the ribbon too (the user, same day)
    "sketch_shapes": [
        ("insert/shapes & patterns/regular polygon / star", None),
        ("insert/shapes & patterns/rounded polygon (radius per corner)",
         "mdi.vector-polygon"),
        ("insert/shapes & patterns/bézier shape (closed)", None),
        ("insert/shapes & patterns/svg path shape", None),
        ("insert/shapes & patterns/honeycomb panel (2d)", None)],
    "shapes3d": [("insert/shapes & patterns/3d curve", None),
                 ("insert/shapes & patterns/regular polyhedron", None)],
    "mechanical": [
        ("insert/mechanical features/hole (counterbore, countersink, "
         "nut trap)", None),
        ("insert/mechanical features/thread (screw thread)", None),
        ("insert/mechanical features/gear (involute)", None),
        ("insert/mechanical features/knurled cylinder", None),
        ("insert/mechanical features/textured cylinder / panel", None),
        ("insert/code & files/sheet metal part", None)],
    "curves": [("insert/draw 3d curve (click points)", None),
               ("insert/shapes & patterns/3d curve", None)],
    # six kinds of one node: each its own picture ("!" = always)
    "surfaces": [("tools/surface from curves/" + t, g) for t, g in (
        ("loft — a skin through the curves, in order", "!mdi.vector-curve"),
        ("sweep — first curve is the rail, the rest are profiles",
         "!mdi.vector-polyline"),
        ("sweep along two rails — first two curves are rails",
         "!mdi.vector-line"),
        ("patch — fill inside the first (closed) curve",
         "!mdi.texture-box"),
        ("revolve — turn the curve about the z axis",
         "!mdi.rotate-3d-variant"),
        ("extrude — push the curve straight up", "!mdi.arrow-expand-up"))],
    # SolidWorks' Surfaces tab, on surface bodies (surface_edit.py)
    "surface_edit": [
        ("tools/surface edit/trim surface", "!mdi.content-cut"),
        ("tools/surface edit/mirror surface", "!mdi.flip-horizontal"),
        ("tools/surface edit/knit surface", "!mdi.layers-triple"),
        ("tools/surface edit/planar surface", "!mdi.square-outline"),
        ("tools/surface edit/boundary surface", "!mdi.vector-polygon"),
        ("tools/surface edit/thicken", "!mdi.format-line-weight"),
        ("tools/surface edit/surface fillet", "!mdi.vector-radius")],
    "form_create": [("insert/subd box (smooth, edit its cage)", None),
                    ("tools/convert to subd (smooth cage)", None)],
    "figures": [("tools/add a figure/human figure", None),
                ("tools/add a figure/skin (body round a skeleton)", None)],
    "solid_insert": [
        ("insert/part library", None),
        ("file/import openscad", "mdi.code-braces-box"),
        ("file/import mesh (stl/obj/off/3mf)", "mdi.cube-scan"),
        ("file/import cad file (step/iges/rhino)", None),
        ("file/import height map (surface)", None),
        ("file/import image stack (tiff)", None),
        ("file/import animated character (glb)", None),
        ("view/add reference image", None),
        ("view/clear reference images", "mdi.image-remove"),
        ("insert/code & files", None)],
    "assemble_more": [],  # the user removed them (2026-11-03)
    # Snap and the Gumball beside Translate: they move parts too (the user)
    "_move_tools": [("view/gumball (move / turn handles)", None)],
    "pub_share": [("file/publish to printables", None),
                  ("file/export stl", None),
                  ("file/export for other cad (step/iges/rhino)", None),
                  ("file/export for solidworks (step ap242)", None),
                  ("file/export openscad", None),
                  ("file/export animated character (glb)", None)],
    "pub_media": [("file/export png", None),
                  ("file/export turntable movie", None),
                  ("file/render photo (blender)", None)],
    "util_addins": [("ai/connect to claude (simple)", None),
                    ("ai/chatbox (requires api key)", None),
                    ("ai/mesh from photo", None),
                    ("git/commit", None), ("git/push", None),
                    ("git/pull", None),
                    ("git/connect to github / gitlab", None)],
    "util_utility": [("edit/locate openscad", None),
                     ("edit/language", None)],
    "document": [("edit/options", "mdi.cog-outline"),
                 ("edit/common segments ($fn)", "kc:common_segments"),
                 ("edit/document units", "mdi.ruler-square"),
                 ("edit/document scale (1 : n)", "mdi.scale-balance"),
                 ("view/customizer (sliders)", None),
                 ("edit/configurations", "kc:configurations")],
    "dimension": [("tools/measure & annotate/add dimension", None),
                  ("view/show dimensions", "mdi.ruler"),
                  ("view/show smart dimensions", "mdi.ruler-square"),
                  ("view/sketch relations", "mdi.vector-line"),
                  ("view/construction geometry", "mdi.vector-line"),
                  ("view/clear dimensions", "mdi.eraser")],
}
#: panels whose tools all show, names under the icons (few, big tools)
FUSION_NAMED = {"builders"}
#: panels whose every tool shows as an icon (the INSPECT tab has room)
FUSION_ALL = {"analyse", "checks", "dimension",
              "sketch_shapes", "shapes3d"}
FUSION_SHOWN_MANY = 4
#: icons shown by panels with a count of their own
PANEL_SHOWN = {"sketch": 12, "sketch_modify": 10, "sketch_constrain": 15}
#: the sketch MODIFY panel: operations from the families, in this order
# (no "pattern": the sketch's own Linear / Circular Sketch Pattern are in
# sketch_modify.TOOLS — the feature pattern turned about an origin
# nobody could see, 2026-11-11, the user)
SKETCH_MODIFY = ["translate", "rotate", "scale", "mirror"]

#: tips for the analysis actions made here (the menu items they copy
#: have none of their own)
_TIPS = {
    "mass_properties": (
        "Mass properties",
        "Volume, surface area, centre of mass and mass of the selection "
        "(else of the whole document) in the material you pick.",
        ["Select a part (or nothing for everything).",
         "Click Mass properties and pick a material."], None),
    "section_properties": (
        "Section properties",
        "Cuts the part with a plane and gives the cut face's area, "
        "centroid, moments of inertia, principal axes, polar moment, "
        "radii of gyration and section moduli — what a beam's stiffness "
        "and strength are worked out from.",
        ["Select a part (or nothing for everything).",
         "Click Section properties.",
         "Choose the plane (Top, Front, Right) and slide it to where "
         "the part should be cut.",
         "Read the figures; 'Show the cut in the 3D view' cuts the model "
         "there, 'Copy the figures' puts them on the clipboard."], None),
    "print_check": (
        "Check for 3D printing",
        "Is the part watertight, how much overhangs past the angle, "
        "where are the walls thinner than the nozzle can print?",
        ["Select the part.", "Click, then show the faults on the model."],
        None),
    "interference": (
        "Check interference",
        "Do these parts overlap, touch or sit inside each other? With "
        "fewer than two selected, every part in Main is checked.",
        ["Select two or more parts (or none).", "Click."], None),
}
for _key, _tip in _TIPS.items():
    tooltips.TIPS.setdefault(_key, _tip)


def analysis_actions(win):
    """Mass properties, the print check and interference as actions —
    made once per window, like the Analyse menu's items they copy."""
    acts = getattr(win, "_ribbon_actions", None)
    if acts is not None:
        return acts
    from .analysis_dialog import open_analysis
    acts = []
    for glyph, text, key, kind in (
            ("mdi.scale-balance", "Mass properties", "mass_properties",
             "mass"),
            ("mdi.vector-square", "Section properties",
             "section_properties", "section"),
            ("mdi.printer-3d-nozzle-outline", "Print check", "print_check",
             "print"),
            ("mdi.vector-intersection", "Interference", "interference",
             "interference")):
        act = QAction(icons.icon(glyph, icons.family_color("measure")),
                      language.tr(text), win)
        act.setData(key)
        toolbars.remember_glyph(act, glyph, "measure")
        tooltips.apply(act, key)
        act.triggered.connect(lambda _=False, k=kind: open_analysis(win, k))
        acts.append(act)
    win._ribbon_actions = acts
    return acts


def sketch_extra(win):
    """Offset (the sketch's own MODIFY tool, in no family) and Import
    2D drawing — made once per window."""
    acts = getattr(win, "_sketch_actions", None)
    if acts is not None:
        return acts
    from .model import NODE_TYPES
    spec = NODE_TYPES["offset"]
    acts = {}
    for key, glyph, text, slot, family in (
            ("offset", spec["icon"], spec["label"],
             lambda: win._apply_operation("offset"), "transform"),
            ("import_2d", "mdi.svg", "Import 2D drawing",
             win.import_drawing, "draw")):
        act = QAction(icons.icon(glyph, icons.family_color(family)),
                      language.tr(text), win)
        act.setData(key)
        toolbars.remember_glyph(act, glyph, family)
        tooltips.apply(act, key)
        act.triggered.connect(lambda _=False, f=slot: f())
        acts[key] = act
    win._sketch_actions = acts
    return acts


def style_of(win):
    return getattr(win, "_interface_style", "")


def self_style(win):
    style = getattr(win, "_interface_style", "Fusion")
    return style if style in ("Fusion", "SolidWorks") else "Fusion"


#: a painted icon for a menu command that has no key of its own, or
#: shares one (the six surfaces from curves are one node): path -> key
PAINT = {
    "file/export for other cad (step/iges/rhino)": "export_cad",
    "file/export for solidworks (step ap242)": "export_cad",
    "file/export openscad": "export_scad",
    "file/export animated character (glb)": "export_glb",
    "file/send to planetcraft": "planetcraft",
    "file/export png": "export_png",
    "file/export turntable movie": "export_movie",
    "file/render photo (blender)": "render_photo",
    "file/make 2d drawing of this view": "make2d",
    "file/publish to printables": "printables",
    "file/export stl": "export_stl",
    "ai/connect to claude (simple)": "claude_connect",
    "ai/chatbox (requires api key)": "chatbox",
    "ai/mesh from photo": "photo3d",
    "git/commit": "git_commit",
    "git/push": "git_push",
    "git/pull": "git_pull",
    "git/connect to github / gitlab": "git_remote",
    "edit/locate openscad": "locate_openscad",
    "edit/language": "language",
    "insert/new part": "new_object",
    "view/gumball (move / turn handles)": "gumball",
    "view/exploded view": "explode",
    "view/animate ($t)": "animate",
    "insert/part library": "part_library",
    "file/import openscad": "import_scad",
    "file/import mesh (stl/obj/off/3mf)": "import_mesh",
    "file/import cad file (step/iges/rhino)": "import_cad",
    "file/import height map (surface)": "import_heightmap",
    "file/import image stack (tiff)": "import_stack",
    "file/import animated character (glb)": "import_glb",
    "view/add reference image": "ref_add",
    "view/clear reference images": "ref_clear",
    "insert/code & files": "code_files",
    "edit/options": "options",
    "edit/document units": "doc_units",
    "edit/configurations": "configurations",
    "edit/document scale (1 : n)": "doc_scale",
    "view/customizer (sliders)": "customizer",
    "analyse/heat map": "heatmap",
    "analyse/mass by feature": "mass_by_feature",
    "analyse/compare with drawing": "compare_drawing",
    "analyse/check sharp edges": "sharp_edges",
    "analyse/check fits & tolerances": "fits",
    "analyse/check welds": "welds",
    "view/compare to reference image (overlay)": "ref_compare",
    "view/show dimensions": "dims_selection",
    "view/show smart dimensions": "con_dimension",
    "view/sketch relations": "con_parallel",
    "view/construction geometry": "construction",
    "view/clear dimensions": "dims_clear",
    "insert/subd box (smooth, edit its cage)": "subd_box",
    "tools/convert to subd (smooth cage)": "subd_convert",
}
for _t, _k in (("loft — a skin through the curves, in order", "srf_loft"),
               ("sweep — first curve is the rail, the rest are profiles",
                "srf_sweep"),
               ("sweep along two rails — first two curves are rails",
                "srf_sweep2"),
               ("patch — fill inside the first (closed) curve", "srf_patch"),
               ("revolve — turn the curve about the z axis", "srf_revolve"),
               ("extrude — push the curve straight up", "srf_extrude")):
    PAINT["tools/surface from curves/" + _t] = _k
for _t, _k in (("trim surface", "srf_trim"),
               ("mirror surface", "srf_mirror"), ("knit surface", "srf_knit"),
               ("planar surface", "srf_planar"),
               ("boundary surface", "srf_boundary"),
               ("thicken", "srf_thicken"),
               ("surface fillet", "srf_fillet")):
    PAINT["tools/surface edit/" + _t] = _k


def _painted(win, acts):
    """Every action with a drawing in this style (icons_cad*) wears it —
    the user: all icons remade in Fusion's / SolidWorks' look, never a
    recoloured glyph. The classic icon is kept for the way back."""
    from . import icons_cad
    style = self_style(win)
    classic = win.__dict__.setdefault("_classic_icons", {})
    for act in acts:
        key = act.property("kc_paint") or act.data()
        if not isinstance(key, str):
            continue
        # toolbar_style.restyle_icons already painted a bar action; and
        # an icon set twice makes every button on the action take its
        # whole text again (a shared Shell lost its short name)
        # (only skip what is painted in THIS style already: an action made
        # while the ribbon is built — the Cut panel's — came after
        # restyle_icons and kept its red glyph, 2026-10-25)
        if act.property("kc_painted") == style:
            continue
        art = icons_cad.icon(key, style)
        if art is None:
            continue
        classic.setdefault(act, act.icon())
        if not act.property("kc_glyph"):
            act.setProperty("kc_glyph", "painted")
        act.setProperty("kc_paint", key)
        act.setProperty("kc_painted", style)
        act.setIcon(art)
    return acts


def _helped(acts):
    """Every ribbon button shows its detail help card on hover (the
    user: the new icons had only their name) — the tool's own tip, else
    the menu item's help card, else its status line."""
    from . import menu_help
    for act in acts:
        if "<" in (act.toolTip() or ""):
            continue                       # a rich card already
        key = act.property("kc_paint") or act.data()
        if isinstance(key, str) and key in tooltips.TIPS:
            tooltips.apply(act, key)
            continue
        card = menu_help.resolve(act)
        if card:
            act.setToolTip(card)
        elif act.statusTip():
            act.setToolTip("<b>%s</b><br>%s" % (
                short_name(act.text()), act.statusTip()))
    return acts


def panel_actions(win, key):
    """(title, actions) of panel *key*, in the style's painted icons,
    each with its help card."""
    title, acts = _panel_actions(win, key)
    return title, _helped(_painted(win, acts))


def _panel_actions(win, key):
    """(title, actions) of panel *key*."""
    if key.startswith("lib_"):
        from . import ribbon_library
        return ribbon_library.panel(win, key)
    parts = win._bar_parts
    families = dict(parts["families"])
    if key == "finish":                # Fusion's MODIFY holds Shell too
        acts = list(families.get("finish", []))
        shell = [a for _k, fam in parts["families"] for a in fam
                 if a.data() == "shell"]
        # ... and the Rib, as SolidWorks' Features tab (Fillet, Rib,
        # Shell)
        from . import rib_feature
        return language.tr(tooltips.GROUPS.get("finish", ("Finish", ""))[0]
                           ), acts + [rib_feature.action(win)] + \
            [a for a in shell if a not in acts]
    if key in families:
        title = tooltips.GROUPS.get(key, (key, ""))[0]
        if key == "extrude":
            from . import drag_feature
            return language.tr(title), list(families[key]) + [
                drag_feature.action(win)]
        if key == "transform":
            # Translate's neighbours: the Gumball and Snap move parts too;
            # Circular Pattern first and large, Linear Pattern, Move/Copy
            # Bodies and the rest small (2026-11-13, the user)
            from . import fill_pattern_ui, pattern_feature
            return language.tr(title), _painted(
                win, list(pattern_feature.actions(win)) +
                [fill_pattern_ui.action(win)]) + \
                list(families[key]) + _panel_actions(win, "_move_tools")[1]
        return language.tr(title), families[key]
    if key in SW_FEATURES:
        from .ribbon_flyout import key_of
        found = {}
        for src in _SW_SOURCES:
            for a in _panel_actions(win, src)[1]:
                found.setdefault(key_of(a), a)
        title, keys, _n = SW_FEATURES[key]
        return language.tr(title), [found[k] for k in keys if k in found]
    title = language.tr(EXTRA_PANELS[key])
    if key == "primitives":
        create = {a.data(): a for a in _panel_actions(win, "create")[1]}
        return title, [create[k] for k in FEATURE_PRIMITIVES if k in create]
    if key == "openscad_ops":
        from .ribbon_flyout import MOVED_ACTIONS
        seen, acts = set(), []
        for _k, fam in parts["families"]:
            for a in fam:
                if a.data() in MOVED_ACTIONS and a.data() not in seen:
                    seen.add(a.data())
                    acts.append(a)
        return title, acts
    if key == "assemble":
        return title, panel_actions(win, "assemble_more")[1]
    from .view2d import MEASURE
    if key == "sketch":
        from . import sketch_mode
        from .view2d import SELECT
        # ONE Sketch Mode button does create / edit / on a face (the
        # user); Select is the tab's first button already
        first = [sketch_mode.create_action(win)] \
            if style_of(win) in ("Fusion", "SolidWorks") else []
        if style_of(win) == "SolidWorks":
            # Smart Dimension, a large button RIGHT of Sketch (the user)
            first = first + [a for a in win._tool_group.actions()
                             if a.data() == "con_dimension"][:1]
        # the older Add dimension tool is named Smart Dimension too in
        # SolidWorks' names: one Smart Dimension on the panel (the user)
        skip = (MEASURE, SELECT, "dimension") if len(first) > 1 \
            else (MEASURE, SELECT)
        tools = [a for a in win._tool_group.actions()
                 if a.data() not in skip
                 and not str(a.data()).startswith(("con_", "sk_"))]
        # Create Region first, before Line (the user)
        tools.sort(key=lambda a: a.data() != "make_region")
        return title, first + tools
    if key.startswith("sheet_"):
        from . import sheet_metal_ui
        return title, _painted(win, sheet_metal_ui.actions(
            win, key[len("sheet_"):]))
    if key == "cuts":
        # SolidWorks' Extruded / Revolved / Swept / Lofted / Boundary Cut
        from . import cut_feature, hole_wizard
        acts = _painted(win, list(cut_feature.actions(win)) +
                        [hole_wizard.action(win)])
        acts = acts[:-1]
        # the Hole Wizard sits with the cuts, after Extruded Cut, as on
        # SolidWorks' ribbon (the user)
        return title, acts[:1] + [hole_wizard.action(win)] + acts[1:]
    if key == "snap":
        # the two-click Snap: a large button of its own (the user)
        return title, [parts["snap"]]
    if key == "pattern":
        # SolidWorks' Circular / Linear Pattern of features and bodies,
        # beside Move/Copy Bodies (2026-11-13, the user)
        from . import fill_pattern_ui, pattern_feature
        return title, _painted(win, list(pattern_feature.actions(win)) +
                               [fill_pattern_ui.action(win)])
    if key == "mechanical":
        # the mechanical parts (gears, threads, knurls…); the Hole Wizard
        # is in the Cut panel now
        return title, _panel_actions(win, "_mechanical_menu")[1]
    if key == "_mechanical_menu":
        key = "mechanical"
    if key in MENU_PANELS:
        from .interface_menus import index
        paths = index(win)
        acts = []
        for path, glyph in MENU_PANELS[key]:
            act = paths.get(path)
            if act is None:
                continue
            if path in PAINT and act.property("kc_paint") != PAINT[path]:
                act.setProperty("kc_paint", PAINT[path])
                act.setProperty("kc_painted", None)   # paint it afresh
            if glyph and glyph.startswith("!"):
                # ONCE: the panels are read again by the search box, and
                # the glyph then went back over the painted icon while
                # the action still said "painted" — the Surfaces tab
                # showed blue glyphs and its long names (2026-11-12)
                if act.property("kc_glyph"):
                    acts.append(act)
                    continue
                act.setIcon(icons.icon(glyph[1:], icons.family_color(
                    "extrude")))
            elif glyph and glyph.startswith("kc:"):
                from . import icons_cad
                act.setData(glyph[3:])
                painted = icons_cad.icon(glyph[3:], self_style(win))
                if painted is not None:
                    act.setIcon(painted)
                toolbars.remember_glyph(act, "mdi.circle-slice-8",
                                        "measure")
            elif act.icon().isNull() and glyph:
                family = "draw" if key.startswith("sketch") else "measure"
                act.setIcon(icons.icon(glyph, icons.family_color(family)))
                toolbars.remember_glyph(act, glyph, family)
            acts.append(act)
        if key == "dimension" and style_of(win) in ("Fusion",
                                                    "SolidWorks"):
            # the old Add dimension tool is a 2D sketch-view ruler: on
            # Evaluate it threw the window into a Top-plane sketch
            # without a word. The real Smart Dimension works in the 3D
            # view (2026-11-12)
            smart = [a for a in win._tool_group.actions()
                     if a.data() == "con_dimension"][:1]
            if smart:
                acts = smart + [a for a in acts if a.data() != "dimension"]
        return title, acts
    if key == "sketch_modify":
        ops = {a.data(): a for _k, fam in parts["families"] for a in fam}
        from . import sketch_modify, sketch_tools2
        acts = [sketch_tools2.construction_action(win)] + \
            list(sketch_modify.panel_actions(win)) + [
            sketch_extra(win)["offset"]] + [
            ops[k] for k in SKETCH_MODIFY if k in ops]
        # SolidWorks' order: Trim Entities and Convert Entities first,
        # right after the sketch shapes (2026-11-11, the user)
        lead = [a for k in (sketch_modify.TRIM, "sk_convert", "sk_offset")
                for a in acts if a.data() == k]
        return title, lead + [a for a in acts if a not in lead]
    if key == "sketch_constrain":
        from . import sketch_constrain_ui
        acts = list(sketch_constrain_ui.panel_actions(win))
        if style_of(win) == "SolidWorks":
            # Smart Dimension sits beside Sketch, not here (the user)
            acts = [a for a in acts
                    if a.data() != sketch_constrain_ui.DIMENSION]
        return title, acts
    if key == "sketch_insert":
        return title, [sketch_extra(win)["import_2d"]]
    if key == "sketch_view":
        from . import sketch_views
        return title, list(sketch_views.actions(win))
    if key == "builders":
        return title, list(getattr(win, "_builder_actions", []))
    if key == "create":
        drawing = set(win._tool_group.actions())
        return title, [a for a in win._tools_bar.actions()
                       if not a.isSeparator() and a not in drawing
                       and a.text() and a.data() is not None
                       and a.data() != "house_builder"] \
            + panel_actions(win, "shapes3d")[1]   # 3D curve, polyhedron
    if key == "edit":
        return title, [win._edit_mesh_act]
    if key == "documents":
        from .interface_menus import index
        make2d = index(win).get("file/make 2d drawing of this view")
        extra = []
        if make2d is not None:
            make2d.setProperty("kc_paint", "make2d")
            extra.append(make2d)
        return title, list(parts["docs"]) + extra
    # analyse: the measure tool of the vertical bar, the three checks
    # and a section (Cut Through)
    measure = [a for a in win._tool_group.actions() if a.data() == MEASURE]
    # ... Cut Through and Exploded View: the 3D view's bar no longer
    # carries them (2026-11-10, the user: "inside the ribbon")
    more = [win._cut_tool_act]
    explode = getattr(win, "_explode_act", None)
    if explode is not None:
        if explode.property("kc_paint") != "explode":
            explode.setProperty("kc_paint", "explode")
            explode.setProperty("kc_painted", None)
        more.append(explode)
    return title, measure + analysis_actions(win) + more


def short_name(text):
    """A button's name without its explanation in brackets: "Resize
    (absolute size)" is "Resize" (the tooltip keeps the whole)."""
    text = text.split("\t")[0]           # a menu item's shortcut
    # a menu item's mnemonic ("New &Object", "Export S&TL"); "&&" is a
    # real "&" ("P&&ID")
    text = text.replace("&&", "\0").replace("&", "").replace("\0", "&")
    text = text.split(" — ")[0]          # "Loft — a skin through ..."
    text = re.sub(r"(\.\.\.|…)\s*$", "", text)   # and its dots
    return re.sub(r"\s*\(.*\)\s*$", "", text) or text


def _plain(text):
    """*text* shown as written on a button: "P&ID" keeps its "&"."""
    return text.replace("&", "&&")


def _button(action, size, style, parent):
    b = QToolButton(parent)
    b.setDefaultAction(action)
    b.setIconSize(size)
    b.setToolButtonStyle(style)
    b.setAutoRaise(True)
    if action.menu() is not None:      # a submenu (Heat Map): opens on click
        b.setPopupMode(QToolButton.InstantPopup)
        b.setStyleSheet("QToolButton::menu-indicator { image: none; }")
    if style != Qt.ToolButtonIconOnly:
        text = short_name(action.text())
        if style == Qt.ToolButtonTextUnderIcon:
            text = two_lines(text)
        b.setText(_plain(text))
    return b


def two_lines(text, width=10):
    """A long name under an icon on two lines, broken at the space
    nearest its middle ("Extruded Boss/Base" -> "Extruded\nBoss/Base"),
    so a large button stays narrow."""
    if len(text) <= width or " " not in text:
        return text
    spaces = [i for i, c in enumerate(text) if c == " "]
    cut = min(spaces, key=lambda i: abs(i - len(text) / 2))
    return text[:cut] + "\n" + text[cut + 1:]


def _separator(parent):
    line = QFrame(parent)
    line.setObjectName("panelSep")
    line.setFrameShape(QFrame.VLine)
    line.setFrameShadow(QFrame.Plain)
    return line


def _left_tabs_style(parent):
    """The application's style with SH_TabBar_Alignment = left."""
    from PyQt5.QtWidgets import QApplication, QProxyStyle, QStyle

    class LeftTabs(QProxyStyle):
        def styleHint(self, hint, option=None, widget=None, data=None):
            if hint == QStyle.SH_TabBar_Alignment:
                return int(Qt.AlignLeft)
            return super().styleHint(hint, option, widget, data)
    # a fresh base style: QProxyStyle takes ownership of the one given
    name = QApplication.style().objectName() or "Fusion"
    style = LeftTabs(name)
    style.setParent(parent)
    return style


class Ribbon(QWidget):
    """Tabs of panels over (Fusion) or above (SolidWorks) their tabs."""

    def __init__(self, win, style: str, parent=None):
        super().__init__(parent)
        self.setObjectName("ribbon")
        self.win = win
        self.style_name = style
        self.fusion = style == "Fusion"
        #: SolidWorks small buttons per page, whose names drop when space
        #: is short; each page's width with every name shown, measured
        #: once it is styled and shown (measured just after dropping the
        #: names, the hint is stale)
        self.small = {}
        self._compact = {}
        self._full = {}
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.tabs = QTabBar(self)
        # the tabs start at the left of their bar: macOS centres a
        # QTabBar's tabs, and beside undo / Rebuild they floated in the
        # middle of the top row (2026-12-12, the user)
        self.tabs._left_style = _left_tabs_style(self.tabs)
        self.tabs.setStyle(self.tabs._left_style)
        # ... and always as wide as its tabs: squeezed, Qt scrolled them
        # and drew the first one part-way along the bar, a gap before
        # "Features" and "‹Sur" cut at the end (same day, the user); the
        # search box shrinks and the row's chevron takes what is left
        self.tabs.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.tabs.setUsesScrollButtons(False)
        self.tabs.setObjectName("ribbonTabs")
        self.tabs.setDrawBase(False)
        self.tabs.setExpanding(False)
        self.tabs.setFocusPolicy(Qt.NoFocus)
        if not self.fusion:
            self.tabs.setShape(QTabBar.RoundedSouth)
        self.stack = QStackedWidget(self)
        self.order = tab_order(self.fusion)
        for key, fusion_title, sw_title, panels in self.order:
            # "&" is Qt's shortcut mark: "Extras" read
            # "Primitives _code"
            self.tabs.addTab(language.tr(fusion_title if self.fusion
                                         else sw_title).replace("&", "&&"))
            self.stack.addWidget(self._page(panels))

        tab_row = QHBoxLayout()
        tab_row.setContentsMargins(6 if self.fusion else 4, 0, 4, 0)
        tab_row.setSpacing(8)
        if self.fusion:
            # file and undo on the tabs' own line, like KherveTeX: no
            # separate quick-access row above the ribbon
            self.quick = self._quick_buttons(win)
            for b in self.quick:
                tab_row.addWidget(b)
            tab_row.addWidget(self._workspace_button())
        tab_row.addWidget(self.tabs)
        # which tabs show: a right-click on them, or this ⋯ (ribbon_tabs)
        from . import ribbon_tabs
        tab_row.addWidget(ribbon_tabs.install(self))
        # the command search, after the last tab (ribbon_search.py)
        from .ribbon_search import SearchBox
        self.search = SearchBox(self)
        tab_row.addWidget(self.search)
        tab_row.addStretch(1)
        if self.fusion and getattr(win, "_vibe_act", None) is not None:
            tab_row.addWidget(_button(win._vibe_act, QSize(18, 18),
                                      Qt.ToolButtonIconOnly, self))
        if self.fusion:
            outer.addLayout(tab_row)
            outer.addWidget(self.stack)
        else:
            outer.addWidget(self.stack)
            outer.addLayout(tab_row)

        # remembered by KEY: the two styles order the tabs differently
        saved = QSettings(*_SETTINGS).value(TAB_KEY, 0)
        keys = [t[0] for t in self.order]
        if saved in keys:
            index = keys.index(saved)
        else:
            try:
                index = min(max(int(saved), 0), len(TABS) - 1)
                index = keys.index(TABS[index][0])
            except (TypeError, ValueError):
                index = 0
        if not self.tabs.isTabVisible(index):     # hidden since: the first
            index = next((i for i in range(self.tabs.count())
                          if self.tabs.isTabVisible(i)), 0)
        self.tabs.setCurrentIndex(index)
        self.stack.setCurrentIndex(index)
        self.tabs.currentChanged.connect(self._tab_changed)

    def _quick_buttons(self, win):
        parts = getattr(win, "_bar_parts", {})
        out = []
        for group in ("file", "undo"):
            for act in parts.get(group, []):
                out.append(_button(act, QSize(18, 18),
                                   Qt.ToolButtonIconOnly, self))
            if out and group == "file":
                out.append(_separator(self))
        return out

    # ------------------------------------------------------------ tabs
    def _tab_changed(self, index):
        from . import ribbon_tabs
        ribbon_tabs.reveal(self, index)      # opened by a command
        self.stack.setCurrentIndex(index)
        if 0 <= index < len(self.order):
            QSettings(*_SETTINGS).setValue(TAB_KEY, self.order[index][0])
        # leaving the SKETCH tab finishes the sketch (there is no Finish
        # Sketch button any more)
        from . import sketch_mode
        if 0 <= index < len(self.order) and \
                self.order[index][0] != "sketch" and \
                sketch_mode.sketching(self.win):
            sketch_mode.finish(self.win)
        self._fit()
        # the page only becomes visible after this returns: measure again
        # then, or a too-wide page kept its names and squeezed them
        QTimer.singleShot(0, self._fit)

    def show_tab(self, key):
        """Bring the tab *key* ("features", "form"...) to the front."""
        for i, tab in enumerate(self.order):
            if tab[0] == key:
                self.tabs.setCurrentIndex(i)

    def _workspace_button(self):
        """Fusion's workspace switcher: here it lists the tabs."""
        b = QToolButton(self)
        b.setObjectName("workspace")
        b.setText(language.tr("DESIGN") + "  ▾")
        b.setPopupMode(QToolButton.InstantPopup)
        b.setToolButtonStyle(Qt.ToolButtonTextOnly)
        b.setToolTip(language.tr("Pick a tab of tools"))
        menu = QMenu(b)
        for i, tab in enumerate(self.order):
            menu.addAction(language.tr(tab[1]).title(),
                           lambda i=i: self.tabs.setCurrentIndex(i))
        b.setMenu(menu)
        return b

    # ----------------------------------------------------------- pages
    def _page(self, panels):
        page = QWidget(self)
        page.setObjectName("ribbonPage")
        row = QHBoxLayout(page)
        row.setContentsMargins(6, 3, 6, 2)
        row.setSpacing(4)
        # the first button of every tab: Select — stops any tool (the
        # user could not get out of a fillet pick)
        # (SolidWorks: not on the tabs — the quick-access bar has it, as
        # in SolidWorks, and Esc stops a tool; the user, 2026-10-25)
        from . import stop_tool
        if self.fusion:
            stop = _helped(_painted(self.win, [stop_tool.action(self.win)]))
            row.addWidget(self._fusion_panel(page, language.tr("Select"),
                                             stop, 1))
            row.addWidget(_separator(page))
        placed = 0
        for key in panels:
            title, actions = panel_actions(self.win, key)
            if not [a for a in actions if a.isVisible()]:
                # an empty panel (the Assemble panel in a part tab): no
                # panel and no second bar beside the last one's (the user,
                # 2026-11-14: "two vertical grey bars")
                continue
            if placed:
                row.addWidget(_separator(page))
            placed += 1
            if self.fusion:
                shown = PANEL_SHOWN.get(
                    key, FUSION_SHOWN.get(len(panels), FUSION_SHOWN_MANY))
                if key in FUSION_ALL:
                    shown = len(actions)
                row.addWidget(self._fusion_panel(page, title,
                                                 actions, shown,
                                                 key in FUSION_NAMED))
            else:
                from .ribbon_flyout import MOVED_ACTIONS
                if key != "openscad_ops":
                    actions = [a for a in actions
                               if a.data() not in MOVED_ACTIONS]
                row.addWidget(self._sw_panel(page, key, actions))
        row.addStretch(1)
        return page

    def _fusion_panel(self, page, title, actions, shown, named=False):
        panel = QWidget(page)
        col = QVBoxLayout(panel)
        col.setContentsMargins(2, 0, 2, 0)
        col.setSpacing(0)
        icons_row = QHBoxLayout()
        icons_row.setSpacing(1)
        for act in (actions if named else actions[:shown]):
            b = _button(act, FUSION_ICON, Qt.ToolButtonTextUnderIcon
                        if named else Qt.ToolButtonIconOnly, panel)
            if named:      # "House Builder..." reads "House"
                b.setText(_plain(re.sub(r"\s*Builder\.*$", "",
                                        act.text().replace("&", ""))))
            icons_row.addWidget(b)
        icons_row.addStretch(1)
        col.addLayout(icons_row)
        label = QToolButton(panel)
        label.setObjectName("panelLabel")
        label.setText(_plain(title.upper()) + " ▾")
        label.setPopupMode(QToolButton.InstantPopup)
        label.setToolButtonStyle(Qt.ToolButtonTextOnly)
        label.setToolTip(language.tr("Every tool of {panel}").format(
            panel=title))
        menu = QMenu(title, label)
        menu.setToolTipsVisible(True)
        for act in actions:
            menu.addAction(act)
        label.setMenu(menu)
        col.addWidget(label, 0, Qt.AlignHCenter)
        return panel

    def _sw_panel(self, page, key, actions):
        """SolidWorks: the first (or both lead) tools large, the rest
        small in columns of three; each family one FLYOUT button
        (ribbon_flyout)."""
        from . import ribbon_flyout
        panel = QWidget(page)
        row = QHBoxLayout(panel)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(1)
        items = ribbon_flyout.group(actions)
        heads = [ribbon_flyout.key_of(i[0]) for i in items]
        n_large = len(items) if key in ALL_LARGE else 1
        if key in SW_FEATURES:
            n_large = SW_FEATURES[key][2]
        if key == "sketch" and len(heads) > 1 and \
                heads[1] == "con_dimension":
            n_large = 2                  # Sketch and Smart Dimension
        if key == "sketch_modify" and len(heads) > 1 and \
                heads[1] == "sk_convert":
            n_large = 2                  # Trim and Convert Entities
        for item in items[:n_large]:
            b = self._sw_button(item, SW_LARGE,
                                Qt.ToolButtonTextUnderIcon, panel)
            b.setObjectName("large")
            row.addWidget(b)
        rest = items[n_large:]
        if rest:
            grid = QGridLayout()
            grid.setContentsMargins(0, 0, 0, 0)
            grid.setHorizontalSpacing(1)
            grid.setVerticalSpacing(0)
            for i, item in enumerate(rest):
                b = self._sw_button(item, SW_SMALL,
                                    Qt.ToolButtonTextBesideIcon, panel)
                b.setObjectName("small")
                grid.addWidget(b, i % 3, i // 3, Qt.AlignLeft)
                self.small.setdefault(self.stack.count(), []).append(b)
            row.addLayout(grid)
        return panel

    def _sw_button(self, item, size, style, parent):
        """A plain button for a lone tool, a flyout for a family."""
        from . import ribbon_flyout
        if len(item) == 1:
            return _button(item[0], size, style, parent)
        head = ribbon_flyout.head_of(item)

        def label(action, caption, style=style):
            text = caption or short_name(action.text())
            if style == Qt.ToolButtonTextUnderIcon:
                text = two_lines(text)
            return _plain(text)
        b = ribbon_flyout.FlyoutButton(head, item, parent, label)
        b.setIconSize(size)
        b.setToolButtonStyle(style)
        b.setAutoRaise(True)
        return b

    # ---------------------------------------------------------- sizing
    def sizeHint(self):
        # narrow on purpose: an expanding widget in a QToolBar takes the
        # bar's width, where a wide hint would push it into the overflow
        h = super().sizeHint().height()
        return QSize(240, h)

    def minimumSizeHint(self):
        return QSize(120, super().sizeHint().height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, self._fit)

    def _fit(self):
        """SolidWorks: the small buttons drop their names when the page
        does not fit, and take them back when it does."""
        index = self.stack.currentIndex()
        page = self.stack.currentWidget()
        if self.fusion or index not in self.small or page is None \
                or not page.isVisible():
            return
        if index not in self._full:             # never compacted yet
            self._full[index] = page.sizeHint().width()
        self._set_compact(index, self._full[index] > self.width())

    def _set_compact(self, index, on):
        if on == self._compact.get(index, False):
            return
        self._compact[index] = on
        style = (Qt.ToolButtonIconOnly if on
                 else Qt.ToolButtonTextBesideIcon)
        for b in self.small[index]:
            b.setToolButtonStyle(style)
