# KherveCAD — a parametric CAD GUI on OpenSCAD.
# Copyright (C) 2026 the KherveCAD authors. GPL-3.0-or-later; see LICENSE.
"""Compare with drawing: the model's edges laid over a drawing's view.

Every lost competition mass was a shape the drawing showed and the model
did not have (a globe's floor no section hatched, a hole left between
two pipes, a counterbore 16.5 deep where the section drew 11.5), each
"checked" by glancing at two pictures side by side. Side by side, the
eye sees two alike parts; LAID OVER each other, a line 5 mm out is a
red line beside a black one.

So: give the sheet image, a box round the PART in one of its views (the
part's outline, not its dimensions) and which view it is. The model is
projected the same way — cut first for a section — scaled to the box,
and every line is judged:

- green  a model line the drawing also has;
- red    a model line with no drawing ink under it (the model has
         something the drawing does not, or has it in the wrong place);
- orange drawing ink no model line explains (the drawing has something
         the model lacks).

Drawing ink is the DARK, grey pixels only: a sheet's dimensions (blue),
notes (magenta), centre lines (green) and section hatching (red) are
coloured and so left out by themselves.
"""

import math

from . import cutaway, drawing

#: output picture width, px
WIDTH = 1100
#: margin round the part's box, as a fraction of its larger side
MARGIN = 0.10
#: dark and grey enough to be a part line
INK_VALUE = 175
INK_SATURATION = 60
#: cells across the part in the list of differences
CELLS = 8
#: under these, the view is called a match
OK_MODEL = 6.0
OK_DRAWING = 12.0
OK_ASPECT = 3.0

_TEMP = "Overlay view"


class OverlayError(Exception):
    pass


def _np():
    try:
        import numpy
        return numpy
    except ImportError:
        raise OverlayError("Comparing with a drawing needs numpy.")


def _unit(v):
    n = math.sqrt(sum(c * c for c in v)) or 1.0
    return tuple(c / n for c in v)


def resolve_view(view):
    """A drawing.VIEWS name for *view*: one of its names, or {right,
    up} vectors (an auxiliary view square to a tilted face)."""
    if isinstance(view, dict):
        try:
            r, u = _unit(view["right"]), _unit(view["up"])
        except (KeyError, TypeError):
            raise OverlayError("A custom view needs right and up vectors.")
        if abs(sum(a * b for a, b in zip(r, u))) > 1e-3:
            raise OverlayError("right and up must be square to each other.")
        f = (u[1] * r[2] - u[2] * r[1], u[2] * r[0] - u[0] * r[2],
             u[0] * r[1] - u[1] * r[0])
        drawing.VIEWS[_TEMP] = (r, u, f)
        return _TEMP
    name = str(view or "Front").strip().title()
    if name not in drawing.VIEWS or name == "Isometric":
        raise OverlayError("view must be Front, Top, Right, Left, Back or "
                           "Bottom (or {right, up} vectors).")
    return name


def axes_of(view):
    """{"u": "+x", "v": "+z"}: what the picture's right and up are."""
    def name(v):
        k = max(range(3), key=lambda i: abs(v[i]))
        if abs(v[k]) < 0.999:
            return "(%.2f, %.2f, %.2f)" % tuple(v)
        return ("+" if v[k] > 0 else "-") + "xyz"[k]
    r, u, _f = drawing.VIEWS[view]
    return {"u": name(r), "v": name(u)}


def cut_mesh(tris, view, cut):
    """*tris* cut for a SECTION view: the half the viewer looks at is
    kept, closed by its cut face."""
    axis = str(cut.get("axis", "")).lower()
    if axis not in cutaway.AXES:
        raise OverlayError("cut.axis must be x, y or z.")
    k = cutaway.AXES[axis]
    forward = drawing.VIEWS[view][2]
    if abs(forward[k]) < 0.5:
        raise OverlayError(
            f"A cut across {axis} is seen edge-on in this view: choose the "
            "view that looks along the cut's axis.")
    at = float(cut.get("at", 0.0))
    flip = forward[k] > 0
    kept, _c = cutaway.clip(tris, None, axis, at, flip)
    return list(kept) + list(cutaway.caps(tris, axis, at, flip))


def ink_mask(image, value=INK_VALUE, saturation=INK_SATURATION):
    """Boolean array: the picture's dark, colourless pixels."""
    np = _np()
    from PyQt5.QtGui import QImage
    img = image.convertToFormat(QImage.Format_RGB888)
    w, h = img.width(), img.height()
    ptr = img.constBits()
    ptr.setsize(img.bytesPerLine() * h)
    a = np.frombuffer(ptr, np.uint8).reshape(h, img.bytesPerLine())
    a = a[:, :w * 3].reshape(h, w, 3).astype(np.int16)
    hi, lo = a.max(axis=2), a.min(axis=2)
    return (hi < value) & ((hi - lo) < saturation)


def _grow(mask, r):
    """*mask* grown by *r* pixels (a square brush)."""
    np = _np()
    out = mask.copy()
    for d in range(1, r + 1):
        out[:, d:] |= mask[:, :-d]
        out[:, :-d] |= mask[:, d:]
    wide = out.copy()
    for d in range(1, r + 1):
        out[d:, :] |= wide[:-d, :]
        out[:-d, :] |= wide[d:, :]
    return out


def snap_box(image, box, value=INK_VALUE, saturation=INK_SATURATION):
    """*box* drawn in to the dark ink inside it (a row or column counts
    once it holds three ink pixels), so a rough box still fits."""
    x0, y0, x1, y1 = (int(round(c)) for c in box)
    x0, y0 = max(0, x0), max(0, y0)
    x1, y1 = min(image.width(), x1), min(image.height(), y1)
    if x1 - x0 < 8 or y1 - y0 < 8:
        raise OverlayError("box is too small or outside the picture.")
    ink = ink_mask(image.copy(x0, y0, x1 - x0, y1 - y0), value, saturation)
    cols = [i for i, n in enumerate(ink.sum(axis=0)) if n >= 3]
    rows = [i for i, n in enumerate(ink.sum(axis=1)) if n >= 3]
    if not cols or not rows:
        raise OverlayError("No part lines found in that box: it must hold "
                           "the part's dark outline in one view.")
    return (x0 + cols[0], y0 + rows[0], x0 + cols[-1] + 1, y0 + rows[-1] + 1)


def _lines_mask(size, segments, to_px, width):
    np = _np()
    from PyQt5.QtCore import QLineF, Qt
    from PyQt5.QtGui import QColor, QImage, QPainter, QPen
    w, h = size
    img = QImage(w, h, QImage.Format_Grayscale8)
    img.fill(0)
    p = QPainter(img)
    pen = QPen(QColor(255, 255, 255))
    pen.setWidthF(width)
    pen.setCapStyle(Qt.RoundCap)
    p.setPen(pen)
    for a, b in segments:
        p.drawLine(QLineF(*to_px(a), *to_px(b)))
    p.end()
    ptr = img.constBits()
    ptr.setsize(img.bytesPerLine() * h)
    a = np.frombuffer(ptr, np.uint8).reshape(h, img.bytesPerLine())[:, :w]
    return a > 127


def _register(ink, segments, to_px, centre, size):
    """The small scale and shift that lay the model's lines best on the
    ink: a box drawn by eye (or snapped onto an arrowhead) is a few
    pixels out, and every line would then read as a difference. Scale
    within 6 %, shift within 5 % of the part's size."""
    np = _np()
    pts = []
    for a, b in segments:
        (x0, y0), (x1, y1) = to_px(a), to_px(b)
        n = max(1, int(math.hypot(x1 - x0, y1 - y0) / 3.0))
        for i in range(n + 1):
            t = i / n
            pts.append((x0 + (x1 - x0) * t, y0 + (y1 - y0) * t))
    if len(pts) < 20:
        return {}
    pts = np.array(pts, np.float32)
    if len(pts) > 6000:
        pts = pts[:: len(pts) // 6000 + 1]
    c = np.array(centre, np.float32)
    H, W = ink.shape

    def score(mask, k, dx, dy):
        q = c + (pts - c) * k
        x = np.rint(q[:, 0] + dx).astype(np.int32)
        y = np.rint(q[:, 1] + dy).astype(np.int32)
        ok = (x >= 0) & (x < W) & (y >= 0) & (y < H)
        return int(mask[y[ok], x[ok]].sum())
    reach = int(0.05 * size)
    best = (score(_grow(ink, 3), 1.0, 0, 0), 1.0, 0, 0)
    coarse = _grow(ink, 3)
    step = max(2, reach // 10)
    for k in [1.0 + i * 0.01 for i in range(-6, 7)]:
        for dx in range(-reach, reach + 1, step):
            for dy in range(-reach, reach + 1, step):
                v = score(coarse, k, dx, dy)
                if v > best[0]:
                    best = (v, k, dx, dy)
    fine = _grow(ink, 1)
    _v, k0, dx0, dy0 = best
    best = (score(fine, k0, dx0, dy0), k0, dx0, dy0)
    for k in [k0 + i * 0.0025 for i in range(-3, 4)]:
        for dx in range(dx0 - step, dx0 + step + 1):
            for dy in range(dy0 - step, dy0 + step + 1):
                v = score(fine, k, dx, dy)
                if v > best[0]:
                    best = (v, k, dx, dy)
    return {"k": best[1], "dx": float(best[2]), "dy": float(best[3])}


def compare(image, tris, view="Front", box=None, cut=None, hidden=True,
            tolerance_px=None, max_width=WIDTH, snap=True, unit="mm",
            refine=True):
    """(picture, facts) — *image* is the sheet (QImage), *tris* the
    model's world triangles, *box* (x0, y0, x1, y1) in the sheet's
    pixels round the part's outline in *view*."""
    np = _np()
    from PyQt5.QtCore import QRect, Qt
    from PyQt5.QtGui import QImage
    if image.isNull():
        raise OverlayError("Cannot read the drawing.")
    if not box or len(box) != 4:
        raise OverlayError("box [x0, y0, x1, y1] is required: the pixels "
                           "of the sheet round the PART's outline in one "
                           "view (not its dimensions).")
    if not tris:
        raise OverlayError("The model has no geometry to compare.")
    view = resolve_view(view)
    if cut:
        tris = cut_mesh(tris, view, cut)
        if not tris:
            raise OverlayError("The cut leaves nothing of the model.")
    box = tuple(float(c) for c in box)
    if box[2] < box[0]:
        box = (box[2], box[1], box[0], box[3])
    if box[3] < box[1]:
        box = (box[0], box[3], box[2], box[1])
    if snap:
        box = snap_box(image, box)
    lines = drawing.view_lines(tris, view, hidden_lines=bool(hidden))
    u0, v0, u1, v1 = lines["bounds"]
    mw, mh = max(u1 - u0, 1e-9), max(v1 - v0, 1e-9)
    bw, bh = box[2] - box[0], box[3] - box[1]
    # the crop, enlarged
    pad = MARGIN * max(bw, bh)
    cx0, cy0 = int(max(0, box[0] - pad)), int(max(0, box[1] - pad))
    cx1 = int(min(image.width(), box[2] + pad))
    cy1 = int(min(image.height(), box[3] + pad))
    zoom = max(1.0, float(max_width) / max(1, cx1 - cx0))
    zoom = min(zoom, 6.0)
    crop = image.copy(QRect(cx0, cy0, cx1 - cx0, cy1 - cy0)).scaled(
        int((cx1 - cx0) * zoom), int((cy1 - cy0) * zoom),
        Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    W, H = crop.width(), crop.height()
    # ONE scale for both directions, from the longer side: a model of
    # the wrong proportions then shows, where two scales would hide it
    sx, sy = bw / mw, bh / mh
    s = sx if mw * sx >= mh * sy else sy
    aspect_gap = (sx / sy - 1.0) * 100.0
    bcx, bcy = (box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0
    mcu, mcv = (u0 + u1) / 2.0, (v0 + v1) / 2.0

    fit = {"k": 1.0, "dx": 0.0, "dy": 0.0}

    def to_px(p):
        k = s * fit["k"]
        return ((bcx + (p[0] - mcu) * k - cx0) * zoom + fit["dx"],
                (bcy - (p[1] - mcv) * k - cy0) * zoom + fit["dy"])

    def to_mm(x, y):
        k = s * fit["k"]
        return (mcu + ((x - fit["dx"]) / zoom + cx0 - bcx) / k,
                mcv - ((y - fit["dy"]) / zoom + cy0 - bcy) / k)
    tol = int(tolerance_px or max(4, round(2.5 * zoom)))
    ink = ink_mask(crop)
    # a shaded picture's dark FACES are not lines: drop what is thicker
    # than any line could be
    thick = max(6, int(round(2.0 * zoom)))
    fill = ~_grow(~ink, thick)
    if fill.any():
        ink &= ~_grow(fill, thick + 2)
    if refine:
        fit.update(_register(ink, lines["visible"], to_px,
                             to_px((mcu, mcv)), max(bw, bh) * zoom))
    vis = _lines_mask((W, H), lines["visible"], to_px, 2.0)
    hid = _lines_mask((W, H), lines["hidden"], to_px, 2.0) \
        if hidden else np.zeros((H, W), bool)
    near_ink = _grow(ink, tol)
    near_line = _grow(vis | hid, tol)
    inside = np.zeros((H, W), bool)
    px0, py1 = to_px((u0, v0))
    px1, py0 = to_px((u1, v1))
    ix0, ix1 = max(0, int(px0) - tol), min(W, int(px1) + tol + 1)
    iy0, iy1 = max(0, int(py0) - tol), min(H, int(py1) + tol + 1)
    inside[iy0:iy1, ix0:ix1] = True
    good = vis & near_ink
    bad = vis & ~near_ink                       # model only
    lone = ink & ~near_line & inside            # drawing only
    n_vis = int(vis.sum()) or 1
    n_ink = int((ink & inside).sum()) or 1
    model_only = 100.0 * int(bad.sum()) / n_vis
    drawing_only = 100.0 * int(lone.sum()) / n_ink
    # where: the worst cells of a grid over the part
    cells = []
    gx = max(1, (ix1 - ix0) // CELLS)
    gy = max(1, (iy1 - iy0) // CELLS)
    least = max(14, 3 * tol)
    for y in range(iy0, iy1, gy):
        for x in range(ix0, ix1, gx):
            b = int(bad[y:y + gy, x:x + gx].sum())
            d = int(lone[y:y + gy, x:x + gx].sum())
            if b < least and d < least:
                continue
            u, v = to_mm(x + gx / 2.0, y + gy / 2.0)
            cells.append({"at": [round(u, 2), round(v, 2)],
                          "model_only_px": b, "drawing_only_px": d,
                          "what": "model has a line the drawing lacks"
                          if b >= d else
                          "drawing has a line the model lacks"})
    cells.sort(key=lambda c: -(c["model_only_px"] + c["drawing_only_px"]))
    # the picture
    rgb = crop.convertToFormat(QImage.Format_RGB888)
    ptr = rgb.bits()
    ptr.setsize(rgb.bytesPerLine() * H)
    arr = np.frombuffer(ptr, np.uint8).reshape(H, rgb.bytesPerLine())
    pix = arr[:, :W * 3].reshape(H, W, 3)
    base = pix.astype(np.float32)
    base = 255.0 - (255.0 - base) * 0.75        # fade the sheet a little
    out = base.astype(np.uint8)
    out[_grow(lone, 2)] = (255, 150, 0)
    out[hid & ~vis] = (110, 150, 255)
    out[_grow(good, 1)] = (0, 165, 80)
    out[_grow(bad, 2)] = (230, 20, 30)
    pix[:, :, :] = out
    del arr, pix
    picture = rgb.copy()
    _legend(picture, view, cut, model_only, drawing_only, aspect_gap)
    ok = model_only <= OK_MODEL and drawing_only <= OK_DRAWING
    facts = {
        "view": view, "axes": axes_of(view),
        "box": [round(c) for c in box],
        "model_size": [round(mw, 3), round(mh, 3)], "unit": unit,
        "px_per_unit": round(s * fit["k"], 4),
        "fit": {"scale": round(fit["k"], 4),
                "shift_px": [round(fit["dx"] / zoom, 1),
                             round(fit["dy"] / zoom, 1)]},
        "proportion_gap_percent": round(aspect_gap, 2),
        "model_only_percent": round(model_only, 1),
        "drawing_only_percent": round(drawing_only, 1),
        "tolerance_px": tol, "match": ok,
        "differences": cells[:12],
    }
    if cut:
        facts["cut"] = {"axis": str(cut.get("axis")).lower(),
                        "at": float(cut.get("at", 0.0))}
    if abs(aspect_gap) > 2 * OK_ASPECT:
        facts["proportions"] = (
            f"The model is {mw:.4g} x {mh:.4g} {unit} in this view; the "
            f"box is {bw:.0f} x {bh:.0f} px — proportions "
            f"{abs(aspect_gap):.1f} % apart. Either the box is not tight "
            "round the part, or the model's overall size is wrong.")
    facts["read_it"] = (
        "GREEN = model line the drawing has. RED = model line with no "
        "drawing line under it. ORANGE = drawing line the model lacks. "
        "BLUE = the model's hidden edges. Explain every red and orange "
        "stretch (a real difference, or text / an arrow on the sheet) "
        "before trusting the mass; `differences` gives where, in the "
        "view's own axes.")
    return picture, facts


def _legend(picture, view, cut, model_only, drawing_only, aspect):
    from PyQt5.QtCore import QRectF, Qt
    from PyQt5.QtGui import QColor, QFont, QPainter
    p = QPainter(picture)
    font = QFont()
    font.setPixelSize(15)
    font.setBold(True)
    p.setFont(font)
    name = view if view != _TEMP else "Auxiliary view"
    if cut:
        name += f" — section {str(cut.get('axis')).lower()} = " \
                f"{float(cut.get('at', 0.0)):g}"
    items = [(QColor(0, 0, 0), name),
             (QColor(0, 165, 80), "model = drawing"),
             (QColor(230, 20, 30), f"model only {model_only:.0f} %"),
             (QColor(255, 150, 0), f"drawing only {drawing_only:.0f} %")]
    if abs(aspect) > 2 * OK_ASPECT:
        items.append((QColor(230, 20, 30),
                      f"proportions {aspect:+.1f} %"))
    fm = p.fontMetrics()
    width = sum(fm.horizontalAdvance(t) + 26 for _c, t in items) + 8
    p.fillRect(QRectF(0, 0, width, 24), QColor(255, 255, 255, 225))
    x = 8
    for colour, text in items:
        p.setPen(colour)
        p.drawText(QRectF(x, 0, 900, 24), Qt.AlignVCenter, text)
        x += fm.horizontalAdvance(text) + 26
    p.end()


def gridded(image, step=None, max_width=1500):
    """The whole sheet with a pixel grid and numbers along it, to read a
    view's box from."""
    from PyQt5.QtCore import Qt
    from PyQt5.QtGui import QColor, QFont, QImage, QPainter, QPen
    if image.isNull():
        raise OverlayError("Cannot read the drawing.")
    w, h = image.width(), image.height()
    step = int(step or (100 if max(w, h) <= 2400 else 200))
    zoom = min(1.0, float(max_width) / w) if w > max_width else 1.0
    out = image.convertToFormat(QImage.Format_ARGB32)
    if zoom != 1.0:
        out = out.scaledToWidth(int(w * zoom), Qt.SmoothTransformation)
    p = QPainter(out)
    font = QFont()
    font.setPixelSize(11)
    p.setFont(font)
    for x in range(0, w, step):
        p.setPen(QPen(QColor(0, 120, 255, 110), 1))
        p.drawLine(int(x * zoom), 0, int(x * zoom), out.height())
        p.setPen(QColor(0, 70, 200))
        p.drawText(int(x * zoom) + 2, 11, str(x))
    for y in range(0, h, step):
        p.setPen(QPen(QColor(0, 120, 255, 110), 1))
        p.drawLine(0, int(y * zoom), out.width(), int(y * zoom))
        p.setPen(QColor(0, 70, 200))
        p.drawText(2, int(y * zoom) - 2, str(y))
    p.end()
    return out, {"size": [w, h], "grid_step_px": step}


# ------------------------------------------------------------------- MCP
def model_tris(window, nodes=None):
    """World triangles of *nodes*, else of everything in the scope."""
    from . import analysis_dialog, feature_mass
    nodes = feature_mass.scope_nodes(window, nodes)
    if not nodes:
        raise OverlayError("Nothing to compare — the scope is empty.")
    tris, _approx = analysis_dialog.part_tris(window, nodes)
    return tris


def mcp_compare(ex, params):
    import os
    from PyQt5.QtGui import QImage
    from .mcp_server import IMAGE_KEY
    path = str(params.get("drawing") or "")
    if not path or not os.path.isfile(path):
        raise OverlayError("drawing: the path of the sheet image is "
                           "required.")
    image = QImage(path)
    width = int(params.get("max_width") or WIDTH)
    if not params.get("box"):
        picture, facts = gridded(image, params.get("grid_step"),
                                 max(width, 1500))
        facts["next"] = ("Read the box [x0, y0, x1, y1] round ONE view's "
                         "part outline off this grid (sheet pixels) and "
                         "call again with box and view.")
        return {IMAGE_KEY: ex._png(picture), **facts}
    ids = params.get("node_ids")
    nodes = ex._nodes(ids) if ids else None
    ex._wait_for_render(60)
    tris = model_tris(ex._w, nodes)
    picture, facts = compare(
        image, tris, params.get("view") or "Front", params["box"],
        cut=params.get("cut"), hidden=params.get("hidden", True),
        tolerance_px=params.get("tolerance_px"), max_width=width,
        snap=params.get("snap", True), unit=ex._w.model.unit)
    for key, i in (("width", 0), ("height", 1)):
        said = params.get(key)
        if said:
            got = facts["model_size"][i]
            facts[key + "_check"] = {
                "drawing": float(said), "model": got,
                "ok": abs(got - float(said)) <= 0.005 * abs(float(said))
                + 1e-6}
    return {IMAGE_KEY: ex._png(picture), **facts}
