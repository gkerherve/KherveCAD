# KherveCAD — a parametric CAD GUI on OpenSCAD.
# Copyright (C) 2026 the KherveCAD authors. GPL-3.0-or-later; see LICENSE.
"""MCP ``toby_check``: the gate before a competition mass (Too Tall Toby).

Every lost answer was a READING error the checks would have caught (the
26-WF-01 snow globe: a 3 mm floor no section hatched, +5.1 g). An
instruction to check can be skipped under time pressure; a tool that
will not give the mass until the checks are in cannot. So this refuses
until it has:

- the LEDGER: every number and note on the sheet, each with what it is
  used as in the model (an unused row is a misread);
- per body a MATERIAL, a DENSITY and a HAND-ESTIMATED volume;

and then answers with ONE picture — the drawing beside the model
rendered from the drawing's angles (Bottom included: open floors show
there) — the true-circle volume of each body, its gap to the hand
estimate, and the total mass only when every gap is under ``MAX_GAP``.
"""

import os

MAX_GAP = 0.03
DEFAULT_VIEWS = ["Isometric", "Bottom", "Front", "Right", "Top"]
_BAD_USE = {"", "unclear", "unused", "?", "none", "todo"}


class CheckError(Exception):
    pass


def _ledger(rows):
    if not isinstance(rows, list) or not rows:
        raise CheckError(
            "ledger is required: one row per number and note on the sheet, "
            "{text, used_as}. Read the sheet in tiles first.")
    unused = []
    for i, r in enumerate(rows):
        if not isinstance(r, dict) or not str(r.get("text", "")).strip():
            raise CheckError(f"ledger row {i} needs 'text' as printed.")
        if str(r.get("used_as", "")).strip().lower() in _BAD_USE:
            unused.append(str(r["text"]))
    if unused:
        raise CheckError(
            "Every ledger row must be used in the model. Not placed yet: "
            + "; ".join(unused) + ". A number you cannot place means a "
            "misunderstood feature — resolve it before the mass.")
    return len(rows)


def _bodies(rows):
    if not isinstance(rows, list) or not rows:
        raise CheckError("bodies is required: one per BOM body, "
                         "{node_id, name, material, density_kg_m3, "
                         "hand_volume_mm3}.")
    out = []
    for i, b in enumerate(rows):
        if not isinstance(b, dict) or b.get("node_id") is None:
            raise CheckError(f"body {i} needs node_id.")
        name = str(b.get("name") or f"Body {i + 1}")
        material = str(b.get("material") or "").strip()
        if not material or material.lower() == "undefined":
            raise CheckError(f"{name}: give its material as the drawing "
                             "names it (never Undefined).")
        try:
            density = float(b["density_kg_m3"])
            hand = float(b["hand_volume_mm3"])
        except (KeyError, TypeError, ValueError):
            raise CheckError(f"{name}: density_kg_m3 and hand_volume_mm3 "
                             "(your own estimate, worked by hand from the "
                             "drawing) are required.")
        if density <= 0 or hand <= 0:
            raise CheckError(f"{name}: density and hand volume must be > 0.")
        out.append(dict(node_id=int(b["node_id"]), name=name,
                        material=material, density=density, hand=hand))
    return out


def _picture(ex, drawing, views, width):
    """The drawing on the left, the model's views on the right."""
    from PyQt5.QtCore import Qt
    from PyQt5.QtGui import QColor, QImage, QPainter
    sheet, extra = ex._contact_sheet(
        views, width, None, dict(distance=None, target=None,
                                 projection="Orthographic", zoom=1.0,
                                 overlay=False))
    image = QImage(drawing)
    if image.isNull():
        raise CheckError(f"Cannot read the drawing {drawing!r}.")
    image = image.scaledToHeight(sheet.height(), Qt.SmoothTransformation)
    out = QImage(image.width() + sheet.width(), sheet.height(),
                 QImage.Format_ARGB32)
    out.fill(QColor("#ffffff"))
    p = QPainter(out)
    p.drawImage(0, 0, image)
    p.drawImage(image.width(), 0, sheet)
    p.end()
    return out, extra


def mcp_toby(ex, params):
    from .mcp_server import IMAGE_KEY
    drawing = str(params.get("drawing") or "")
    if not drawing or not os.path.isfile(drawing):
        raise CheckError("drawing: the path of the competition sheet "
                         "image is required.")
    rows = _ledger(params.get("ledger"))
    bodies = _bodies(params.get("bodies"))
    views = params.get("views") or DEFAULT_VIEWS
    ex._wait_for_render(60)
    results, total, passed = [], 0.0, True
    for b in bodies:
        m = ex._t_mass_properties({"node_ids": [b["node_id"]],
                                   "density_kg_m3": b["density"]})
        vol = float(m["volume_mm3"])
        gap = (vol - b["hand"]) / b["hand"]
        ok = abs(gap) <= MAX_GAP and not m.get("approximate")
        passed &= ok
        grams = vol * b["density"] / 1e6
        total += grams
        results.append({
            "name": b["name"], "node_id": b["node_id"],
            "material": b["material"], "density_kg_m3": b["density"],
            "volume_mm3": round(vol, 1), "hand_volume_mm3": b["hand"],
            "gap_percent": round(gap * 100, 2), "mass_g": round(grams, 2),
            "true_circles": bool(m.get("true_circles")),
            "ok": ok})
    image, extra = _picture(ex, drawing, list(views),
                            int(params.get("max_width") or 1100))
    out = {IMAGE_KEY: ex._png(image), "ledger_rows": rows,
           "bodies": results, "passed": passed, **extra}
    if passed:
        out["total_mass_g"] = round(total, 2)
        out["before_you_answer"] = (
            "Compare EVERY tile with the drawing's own pictures, feature "
            "by feature (Bottom: open or closed floors; sections: what is "
            "hatched is material, unhatched is empty). Name each "
            "difference; any difference = fix it and call toby_check "
            "again.")
    else:
        bad = [r["name"] for r in results if not r["ok"]]
        out["refused"] = (
            "No mass: " + ", ".join(bad) + " differs from your hand "
            f"estimate by more than {MAX_GAP:.0%} (or is approximate). "
            "Either the model or the reading is wrong — find which with "
            "the picture, fix it, and check again. Never adjust the hand "
            "estimate to match.")
    return out
