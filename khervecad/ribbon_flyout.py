# KherveCAD — GPL-3.0-or-later
"""SolidWorks-style FLYOUT buttons on the ribbon (2026-12-12, the user:
"too many icons in the Features and the Sketch ribbon ... SolidWorks
puts them together").

SolidWorks shows one button per family — Rectangle ▾ holds the corner,
centre and 3-point rectangles — and the button shows the variant used
last. `group` turns a panel's actions into ITEMS: a lone action, or a
flyout (its members in panel order, at the place of the first one).
`FlyoutButton` is the button: a click runs the shown variant, the arrow
opens the rest, and a variant picked from the menu becomes the shown
one (QSettings ``ribbon/flyout/<head>``).

The OpenSCAD-only tools (primitives, loops, hull, minkowski, multmatrix,
the OpenSCAD 2D shapes...) leave the SolidWorks Features and Sketch tabs
for a "Primitives & code" tab of their own, hidden until ticked, one
named flyout a family; Cube, Sphere, Cylinder... are also one
"Primitives" flyout on Features (`MOVED_ACTIONS`, ribbon.SW_MOVED).
Classic and Fusion layouts are unchanged.
"""
from PyQt5.QtCore import QPointF, QSettings, QTimer
from PyQt5.QtGui import QPainter, QPen, QPolygonF
from PyQt5.QtWidgets import QApplication, QMenu, QToolButton

_SETTINGS = ("Kherve", "KherveCAD")
#: width of the arrow strip (px)
ARROW_W = 9
KEY = "ribbon/flyout/"

_RELATIONS = ["con_coincident", "con_horizontal", "con_vertical",
              "con_equal", "con_parallel", "con_perpendicular",
              "con_tangent", "con_concentric", "con_collinear",
              "con_midpoint", "con_symmetric", "con_fix"]
_DIMENSIONS = ["con_distance", "con_hdistance", "con_vdistance",
               "con_length", "con_point_line", "con_radius",
               "con_diameter", "con_angle"]

#: (head, members, fixed caption or None) — the head names the group;
#: members by action key ("gumball" = the Gumball, which has none)
FLYOUTS = [
    # Sketch tab
    ("line", ["line", "construction_line", "polyline"], None),
    ("rect", ["rect", "rect_center", "rect_3pt"], None),
    ("circle", ["circle", "circle_3pt", "circle_2pt", "circle_tangent"],
     None),
    ("arc", ["arc_center", "arc_tangent", "arc_3pt"], None),
    ("polygon", ["poly_reg", "polygon"], None),
    ("spline", ["spline", "bspline"], None),
    ("ellipse", ["ellipse", "conic"], None),
    ("sk_trim", ["sk_trim", "sk_extend"], None),
    ("sk_offset", ["sk_offset", "offset"], None),
    ("sk_fillet", ["sk_fillet", "sk_chamfer"], None),
    ("sk_pattern", ["sk_lpattern", "sk_cpattern"], None),
    ("relations", _RELATIONS, "Add Relation"),
    ("dimensions", _DIMENSIONS, "Dimension"),
    # Features tab
    ("linear_extrude", ["linear_extrude", "drag_extrude"], None),
    ("patterns", ["circular_pattern", "linear_pattern", "fill_pattern"],
     None),
    ("move", ["translate", "rotate", "scale", "gumball"], None),
    ("combine", ["union", "difference", "intersection"], "Combine"),
    ("fillet", ["fillet", "full_round", "bevel"], None),
    ("wrap", ["wrap", "dome", "curve_deform", "push_pull", "bisect"],
     None),
    ("planes", ["ref_plane_tool", "ref_plane_offset", "ref_plane_3pt",
                "ref_plane_angle", "ref_plane_parallel"], None),
    ("axes", ["ref_axis", "ref_axis_planes"], None),
    ("sketch3d", ["ref_sketch3d", "ref_up_to_face"], None),
    # Primitives & code tab: one named flyout a family (2026-12-12, the
    # user); "primitives" is also the Features tab's Primitives button
    ("primitives", ["cube", "sphere", "cylinder", "capsule", "ellipsoid",
                    "rounded_box", "polyhedron_solid", "loft", "curve"],
     "Primitives"),
    ("scad_features", ["hole", "thread", "gear", "knurl", "textured",
                       "sheet_metal"], "Mechanical"),
    ("logic", ["for_loop", "while_loop", "if_else", "pattern", "scatter",
               "intersection_for", "let"], "Loops & logic"),
    ("scad_ops", ["resize", "multmatrix", "render", "hull", "minkowski"],
     "Operations"),
    ("shapes2d", ["star", "rounded_polygon", "bezier_shape", "svg_path",
                  "honeycomb"], "2D shapes"),
]
_HEAD_OF = {m: head for head, members, _c in FLYOUTS for m in members}
_CAPTION = {head: caption for head, _m, caption in FLYOUTS}

#: single tools that leave the SolidWorks tabs for the OpenSCAD tab
MOVED_ACTIONS = {"resize", "multmatrix", "render", "hull", "minkowski"}


def key_of(action):
    data = action.data()
    if isinstance(data, str) and data:
        return data
    if action.text().replace("&", "").startswith("Gumball"):
        return "gumball"
    return None


def group(actions):
    """*actions* as items: [action] alone or [members...] of a flyout.
    An action already placed (the same tool twice in a panel) is
    dropped."""
    items, flyout_at, seen = [], {}, set()
    for act in actions:
        if id(act) in seen:
            continue
        seen.add(id(act))
        head = _HEAD_OF.get(key_of(act))
        if head is None:
            items.append([act])
        elif head in flyout_at:
            items[flyout_at[head]].append(act)
        else:
            flyout_at[head] = len(items)
            items.append([act])
    for head, i in flyout_at.items():
        order = [m for _h, ms, _c in FLYOUTS if _h == head for m in ms]
        items[i].sort(key=lambda a: order.index(key_of(a)))
    return items


def head_of(items):
    """The flyout head of an item, or None."""
    return _HEAD_OF.get(key_of(items[0])) if len(items) > 1 else None


class FlyoutButton(QToolButton):
    """One button for a family: shows the last variant used."""

    def __init__(self, head, actions, parent, label):
        super().__init__(parent)
        self.head = head
        self.label = label           # (action, button) -> text to show
        self.setObjectName("flyout")
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        for act in actions:
            menu.addAction(act)
        self.setMenu(menu)
        self.setPopupMode(QToolButton.MenuButtonPopup)
        # the theme gives the arrow strip no style, and it painted a black
        # block: a slim clear strip with our own chevron (paintEvent)
        self.setStyleSheet(
            "QToolButton { padding-right: %dpx; }"
            "QToolButton::menu-button { border: none; background: "
            "transparent; width: %dpx; }"
            "QToolButton::menu-arrow { image: none; }"
            % (ARROW_W + 1, ARROW_W))
        keys = [key_of(a) for a in actions]
        last = QSettings(*_SETTINGS).value(KEY + head, "")
        shown = actions[keys.index(last)] if last in keys else actions[0]
        self._show(shown)
        menu.triggered.connect(self._picked)

    def _picked(self, action):
        if action is self.defaultAction():
            return
        self._show(action)
        QSettings(*_SETTINGS).setValue(KEY + self.head, key_of(action))

    def _show(self, action):
        self.setDefaultAction(action)
        caption = _CAPTION.get(self.head)
        self.setText(self.label(action, caption))
        self.setToolTip(action.toolTip())

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        color = self.palette().color(self.foregroundRole())
        color.setAlpha(170)
        painter.setPen(QPen(color, 1.3))
        cx = self.width() - ARROW_W / 2.0 - 0.5
        cy = self.height() / 2.0 + 1.0
        painter.drawPolyline(QPolygonF([QPointF(cx - 2.5, cy - 1.3),
                                        QPointF(cx, cy + 1.3),
                                        QPointF(cx + 2.5, cy - 1.3)]))
        painter.end()

    def members(self):
        return list(self.menu().actions())


def flyout_holding(win, action):
    """The visible flyout button whose menu holds *action*."""
    for b in win.findChildren(FlyoutButton):
        if b.isVisible() and action in b.menu().actions():
            return b
    return None


def pick(player, button, action):
    """A mouse script choosing *action* from *button*'s flyout: a click
    on the arrow, then on the menu item. The menu runs its own event
    loop, so the item is clicked from a timer while it is open."""
    from PyQt5.QtCore import QPoint, Qt
    from PyQt5.QtTest import QTest
    done = []

    def click_item(tries=40):
        menu = QApplication.activePopupWidget()
        if not isinstance(menu, QMenu) or not menu.isVisible():
            if tries:
                QTimer.singleShot(50, lambda: click_item(tries - 1))
            return
        rect = menu.actionGeometry(action)
        if rect.isEmpty():
            menu.close()
            return
        try:
            player.glide(menu, rect.center())
        except Exception:
            pass
        QTest.mouseClick(menu, Qt.LeftButton, Qt.NoModifier, rect.center())
        done.append(True)

    QTimer.singleShot(120, click_item)
    arrow = QPoint(button.width() - ARROW_W // 2, button.height() // 2)
    player.click(button, point=arrow)
    if not done:
        menu = QApplication.activePopupWidget()
        if menu is not None:
            menu.close()
        raise RuntimeError("the %s flyout did not open its menu"
                           % button.head)
    return "clicked"            # the arrow, then the menu item
