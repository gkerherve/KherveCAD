---
name: too-tall-toby
description: Compete on a Too Tall Toby (CAD vs CAD) mass challenge in kCAD over MCP — read EVERY dimension, note and picture of the drawing into a written ledger first, model it, verify against the drawing's own isometrics and a hand estimate, then report mass and elapsed time. Use whenever the user sends a Too Tall Toby / CAD-vs-CAD drawing, a "What is the MASS of this part" sheet, or says "start" with a competition drawing.
---

# Too Tall Toby mass challenge

The user sends one screenshot of a competition drawing (views, sections,
isometric pictures, a title block with unit system, material, density).
Build the part in the live kCAD window over MCP and report the mass and
the time from receiving the drawing to giving the mass.

A wrong mass loses, however fast. Every past miss was a READING error,
never a modelling error:

- 24-WC-33 wheel bracket: a .50 slot read as .25 (only the top view
  showed it), a rib left poking through a curved wall.
- 26-WF-30 Y port: Ø26 (a counterbore at the flange face) taken for the
  branch's outside — it was Ø34; the (4) next to it was a chamfer, not
  a depth; the bottom isometric showed the error and was never compared.
- 26-SUM-32 potato smasher: the plate's sides are arcs, not straight;
  the tabs' outer face is "CURVED SURFACE"; the 88 (tab inner faces) was
  never placed.
- 26WC-011 wedged rod mount: every number read right, but the wall was
  built as hull-minus-circle (horns, then a cut-away left side, then a
  spike) and mirrored — three wrong masses. Fixed by sketch-then-feature
  and an edge-by-edge outline walk (steps 4, 5).
- 26-WC-036 dog drive coupling: reading right, but the mass was taken
  from the FACETED preview (9146 g; answer 9152, true-circle hand
  estimate 9150.7). Step 5.4 now demands true-circle mass.
- 26-WF-01 snow globe: the globe's Ø52 neck is OPEN at the bottom (a
  ring, Ø46 hole) — I closed it with a 3 mm floor, +5.1 g (173.0 for
  167.9). In a section, a bottom drawn only as two short hatched
  stubs at the sides is OPEN; a closed floor is hatched all across.
  Never assume a floor or lid that no hatch shows.
- 25-WC-31 wheel: "THIS FACE IS FLAT" on a hub chamfer was read as the
  hub's EDGE being flat (a pentagon); the hub is a Ø100 circle — the
  note meant the 15x45 chamfer is a plane, not a cone (+9.3 g). A note
  describes the face its leader touches, nothing more; a Ø dimension
  makes a circle.
- 25-WC-31 wheel (answer 2005 g, mine 1954): 50.6 g short and never
  explained — exactly what the hub's 15x45 chamfers (39.4 g) and the
  spoke chamfers (10.4 g) removed as I modelled them. Lessons: (1) I
  modelled before a hand estimate, so no gap could warn me; (2) the
  section's hub corner measured 12.8 x 15, not 15 x 15 — a measured
  size that disagrees with its callout is a misread to resolve, not
  noise; (3) for each chamfer / pocket, compute its grams BEFORE the
  answer and list the big ones as risks.

So the procedure below exists to make reading complete and checkable.
Do every step; do not skip one to be faster.

**Low effort is not a reason to read less.** The user runs this skill on
a fast, low-effort model on purpose. Save time in the MODELLING (one
apply_code, no exploration), never in the reading: the tiles (step 1),
the written ledger (step 2) and the four checks (step 5) are mandatory
at any effort level. A fast wrong mass is worth nothing.

## Hard gates (time pressure never opens them)

Every miss so far came from skipping a step "to be faster" — and each
skip cost more time than the step. These are gates, not advice:

- **GATE 1 — no modelling** until table B lists EVERY number and note
  on the sheet (go tile by tile; count them) and each row names its
  feature and the edges its leader / extension lines touch. A feature's
  size in each direction must come from a row: a pad drawn "square"
  because only one side was read (26-SUM-34: 3.250 × 5.00, the 5.00
  only in the right view) is the classic miss.
- **GATE 2 — no mass** until kCAD's model is rendered from the drawing's
  own isometric angles (and Bottom / Top / Front / Right as the sheet
  shows), placed beside the tiles, and every difference named. Render
  what kCAD BUILT (`render_view`), never trust your own code — kCAD may
  rewrite curves on import (it once turned offset() corners into
  chamfers and dropped a stadium to 32 segments: write curves as
  explicit points).
- **GATE 3 — every row used.** A dimension not used in the model is a
  misread; resolve it before answering.
- **Fillets are modelled, never added by hand.** A hand correction got
  two inside fillets backwards. Model them (rotate_extrude profiles,
  hull with tori for convex prisms) and let the exact render count them.

## 0. Start the clock

First tool call on receiving the drawing: `date +%T`. Say the time.

## 1. Read the sheet in tiles, never whole

The screenshot is small; dimensions blur. Save it and cut it into
enlarged, overlapping tiles, then READ EVERY TILE:

```bash
.venv/bin/python -m khervecad.tools.drawing_tiles DRAWING.png TILES_DIR --cols 3 --rows 3 --scale 2
```

Add `--box x0,y0,x1,y1` tiles around each section, each detail and each
isometric picture (scale 3 for the smallest text). If the drawing is
only an attachment path, use it directly; tiles go in the scratchpad.

## 2. Write the ledger before any modelling

In the reply (visible to the user), write three tables:

**A. Title block** — unit system (MMGS / IPS), material(s), density per
body, the question's units (g, lbs) and tolerance, BOM if multi-body.

**B. Every text item on the sheet**, one row each, read from the tiles:

| # | Text exactly as printed | View | Leader / extension lines go to | Means | Used in model as |

Rules for this table:
- Copy the text exactly: "Ø26", "(4)", "4X Ø6 THRU ALL", "⌴ Ø12 ↧ 4",
  "R8 (4) PLACES", "3 OFFSET TYP", "CORADIAL", "TANGENT", "VERTICAL",
  "CURVED SURFACE", "FLAT SURFACE", "SYM", "THRU", "TYP".
- Follow each leader and the two extension lines to the EDGES they
  touch; name those edges. A diameter's leader ends on a circle: which
  one — outside, bore, counterbore? A dimension with arrows across a
  section: from which face to which face?
- Parentheses = reference dimension: it must come out of the model
  (step 5), never drive it.
- A word note ("CURVED SURFACE", "TANGENT", "6 POCKET (8mm WALL)") is a
  shape instruction, as binding as a number.
- No row may say "unclear" when you go on. If something cannot be read,
  STOP and ask the user for a crop of that region before modelling.
- Every row must end up used. A number you cannot place (the 88) means
  you have misunderstood a feature — resolve it first.

**C. Features**, one row per feature (body, boss, slot, pocket, hole,
fillet, chamfer, rib, tab...): which views show it, its defining
dimensions (rows of table B), and what each picture (section, isometric)
says about its shape. Read the isometric pictures feature by feature:
what is curved, flat, hollow, chamfered, where one body pokes into
another's pocket. Count repeated features in every view (slots per row,
holes) and check the counts agree.

## 3. Cross-check the views

For each feature, its size must agree in every view it appears in
(front width = top width, section depth = side depth). Measure the
pixel scale of each view from a known dimension and check unlabelled
sizes against it; a disagreement over ~5 % means a misread — go back
to table B. Third-angle vs first-angle: check the projection symbol.

## 3b. Think MIRROR first — every part, every mode

Before the first sketch, list the part's symmetry planes (top / bottom,
front / back, left / right) and decide what to build ONCE: a half or a
quarter with its bosses, cuts and fillets, then Mirror by plane (twice
for two symmetries; HUMAN modes: the Features ▸ Mirror window, the body,
then Front / Top / Right or a reference plane). Fillet only the quarter's
edges — never the ones lying on a mirror plane. Say in the plan which
features are mirrored. (25-WC-23 thimble, 2026-12-11: 14 R9 and 17 R4
fillet edges clicked one by one on all four sides — the user: "when
having a part, you should always think of mirroring".)

## 4. Three modes — ask which if the user did not say

- **FAST** — one OpenSCAD program (apply_code). Below.
- **HUMAN FAST** — sketch-then-feature over MCP (reference_geometry
  sketch, add_node shapes, sketch_feature, hole_wizard, fillet_edges):
  a SolidWorks-like History tree, but no Sketch Mode on screen. Below
  as "HUMAN mode".
- **HUMAN SLOW** — the same features done BY MOUSE in the window
  (computer-use): Sketch on a plane / face, Sketch Mode on screen, draw
  the profile, Smart Dimension each size, Exit Sketch, the Extruded
  Boss / Cut window, Hole Wizard window, Chamfer — so the user WATCHES
  it built like a person. No MCP edits (reading tools such as
  mass_properties / render_view are fine for checks). A click that
  fails is an app bug to note, not a reason to switch to MCP.
  **Play the clicks with the MCP tool `mouse_script`, not with
  computer-use screenshots**: it sends the same real clicks from inside
  kCAD, a whole feature per call (default speed 1 — the user's pace,
  2026-12-11; never raise it unasked).
  Most of the time goes between calls, not in them: one call per WHOLE
  feature, `picture: false` on the calls in between, and look at the
  picture once the feature is done. Call it with no steps to read
  the screen (tabs, button keys, tool-window fields), then one feature
  per call, e.g. tab Sketch → press create_sketch → click plane Top →
  press rect_center → two sketch clicks → values ["88", "50"] → press
  con_dimension → edge click + placing click, twice → key Escape → tab
  Features → press linear_extrude → type height 18 → ok. Read the rows
  (`ok`, `changed`, notes such as "typed 88") and the picture after
  each call. Fall back to computer-use only for something mouse_script
  cannot reach (a native file dialog).
  **Every size by Smart Dimension, never Properties** (2026-12-11, the
  user, after the bird house: radii and a rectangle fixed by typing
  into Properties "is not human"). Draw roughly, then con_dimension:
  a circle's edge + placing click = Ø; an edge + placing click = its
  length; a point and the origin (or another point) + placing click =
  its position — dimension the POSITION too, a shape is fully defined
  only then. The values go in `values` before the clicks. A polygon's
  corners: dimension each side and angle (con_dimension on two lines =
  angle) instead of typing points.
  Bird house lessons: a click on a world point the part hides from the
  current side is refused — add {do: 'view', name: 'Front'} first;
  choosing Cut in the Extrude window sets Through All - Both, so choose
  extent Blind before typing a depth; a new document's first sketch may
  come back small — `fit` after the first feature.
  Second bird-house run: every value MOVES the shape, so after the
  first Smart Dimension pick shapes by name — {do: 'click', in:
  'sketch', on: {shape: 'Rectangle 1', entity: 'e1'}} (rect v0-v3 /
  e0-e3, polygon v<i> / e<i>, circle c / o) — and the whole sketch's
  dimensions go in ONE call. A row with changed: false carries
  `status`, the app's own answer (a refused relation says why there).
  Once a part stands in front, start a plane sketch from its tree row
  ({do: 'tree', name: 'Top Plane'} then press create_sketch) if a
  plane click is refused. Vertical / Horizontal take a line OR two
  points. Before Extruded Boss / Cut, select the sketch's shape row in
  the tree.
  Faces inside a hole (Draft, Fillet picks): a narrow face seen at an
  angle takes clicks on its edge — `zoom {world, times: 8}` on it first.
  To face a wall whose normal points at azimuth φ, from Isometric (yaw
  -65°, pitch 35°) drag dx = (-65 - φ) / 0.5 px, dy = +50 px (pitch 60°
  looks into the hole); a point ON a true circle lies inside the faceted
  wall — click 0.2-0.5 mm into the hole. "6° DRAFT ON TOOTH TYP" means
  the tooth's sides too (26WC-002: they were 1.85 g).
  A sketch left with "1 degree of freedom" is a MISSING relation, not
  a missing number: find what can still move (sketch_constraint list,
  free_to) and tie THAT. The roof had 8 / 8 to its corners but its apex
  could slide sideways; Vertical apex-to-origin fixed it. An extra size
  that merely closes the gap hides the real intent.

All three: same reading (1-3), same checks (5), same mass.


- **FAST mode** ("fast", "code", "race"): ONE `apply_code` OpenSCAD
  program (`$fn = 256`, every curve a true circle / explicit points,
  each statement labelled `// Row`), `mode: replace`. Reading (steps
  1-3) and checks (step 5) are NOT shortened. Use for the clock.
- **HUMAN mode** ("human", "like a person", "sketch mode"): the
  procedure below — sketch on a plane / face, draw the 2D profile,
  Smart Dimensions, Extruded Boss / Cut, Hole Wizard, chamfer — one
  feature at a time with `render_view` after each, so the History tree
  reads like a SolidWorks part. Slower; for showing the method. Its
  mass must equal fast mode's (if a fast model exists, compare).
  The MCP sketch tools build the History tree but do NOT open Sketch
  Mode on screen — the user sees no sketching. If they want to WATCH it
  done like a human, drive the window with the mouse (computer-use:
  Sketch, pick face/plane, draw, Smart Dimension, Exit Sketch, Extruded
  Boss/Cut window). Gotchas met over MCP (2026-12-07): a cut from
  `reference_geometry sketch` came out centred (±depth/2) — set the
  extrude's `center` false and check get_node_bounds; Hole Wizard holes
  drilled before such a fix sat below the floor — raise `extra`.

## 4b. HUMAN mode — SKETCH, THEN FEATURE, built where the user sees it

The user watches the part grow in the live window. Build it the way
the drawing is made (and the way SolidWorks would): one sketch per
profile, one feature per sketch, `render_view` after EACH feature.
Do NOT write the whole part as one OpenSCAD program with apply_code
(26WC-011: a hull-minus-circle wall made horns, the horn fix cut the
wall away, then left a spike — three wrong masses). apply_code only for
a shape the sketch tools cannot make.

- `new_document`, work in mm (inch × 25.4); `get_document_info` first.
- **Sketch** = `reference_geometry action=sketch` with origin + normal
  (Front: normal [0,-1,0] → sketch x = world x, y = world z; Right:
  normal [1,0,0] → sketch x = world y, y = world z; Top: normal
  [0,0,1] → x, y). Check the mapping on the first sketch by rendering.
- **Profile** = add_node shapes INTO the sketch, named after the
  drawing row: lines, circles, polygons, arcs as a `line` with `bulge`
  = tan(sweep / 4). Draw the OUTLINE the view shows, edge by edge (line
  → circle → arc → circle → line); never a hull then a cut. Tangent
  points: compute once (python), or add `sketch_constraint` tangent /
  dimension rows from table B so the solver places them.
- **Feature** = `sketch_feature`: extruded_boss / extruded_cut /
  revolved_*, `regions` = one point inside each area to take (points
  inside circles too, when the circle is part of the outline).
- Gotchas met: a cut only cuts the part its sketch "stands on" — wrap
  earlier features into one `union` "Body" first (or pass part_id); a
  cut on a free plane is CENTRED on the sketch (depth spans both ways)
  — check `get_node_bounds` of the cut and make it deep enough.
- One named Object per BOM body, so each gets its own density.
- Order = the drawing's: main profile, other profile, bosses, holes,
  slots, counterbores, fillets / chamfers (fillet_edges, hole_wizard).
- **Handedness**: from the right view (third angle: its left side is
  the FRONT), decide which side the base / bosses face before the first
  sketch. A mirror image has the right mass but is the wrong part.

## 5. Verify BEFORE answering — all four, every time

1. **Reference dimensions**: measure each (…) one in the model
   (`get_node_bounds`, `measure`, `section`). Each must match.
2. **Pictures**: `render_view` from the angles of EVERY isometric on the
   sheet (and Bottom if a bottom picture is shown); compare feature by
   feature with the tiles. Any visible difference = stop and fix.
   **Outline walk**: render Front / Right / Top orthographic and go
   round each outline of the drawing's view EDGE BY EDGE, writing
   "matches" or the difference for each (left edge, each circle, each
   arc, each slope, base line). No spike, horn or missing wall allowed.
3. **Hand estimate** of each body's volume (areas × thicknesses minus
   holes). More than ~3 % from kCAD = a misread or dropped cut.
4. **Exact mass**: `mass_properties` per body with `density_kg_m3` from
   the drawing. **Define every body's material — never leave it
   "Undefined"**: wrap each body in `color()` with the drawing's
   material (`set_color` material, or `kcad_material("...")`), pass the
   nearest `material` (ABS, Wood, Aluminium 6061...) to mass_properties
   with `set_document_material` on the main body, colour each body like
   the real thing (clear Glass for a clear plastic, Wood + its tint for
   wood, Metal for steel) so the user sees which body is which, so the status-bar
   mass and the saved file carry it; the drawing's density still wins.
   Check the volume against the hand estimate: a hollow body weighed as
   a solid (26-WF-01 globe, cavity filled — fixed in v1230) is caught
   there. Faceting is an ERROR, not noise: a preview circle is a
   polygon and holds less (26-WC-036: 9146 g faceted, answer 9152).
   Use the mass only when the reply says `true_circles: true` (kCAD
   extrapolates to true circles) — or `exact: true` from a render whose
   round objects had high $fn. Arcs typed as polygon points stay faceted:
   give them >= 64 points per quarter or count them in the hand estimate.
   When kCAD and the true-circle hand estimate differ, the hand estimate
   with exact circle formulas wins for round parts; say both.

## 5b. GATE: toby_check — the only source of the answer

Before ANY mass, call the MCP tool `toby_check` with `drawing` (the
sheet's path), the whole `ledger` (table B: text + used_as for every
row) and `bodies` (node_id, name, material, density_kg_m3, and your
hand_volume_mm3 worked from the drawing BEFORE you look at kCAD's
volume). It refuses an unused row, a missing material, and gives no
`total_mass_g` when a body is more than 3 % off your estimate. Look at
its picture (drawing beside Isometric / Bottom / Front / Right / Top),
name every difference, fix, call it again. The answer is its
total_mass_g — never a mass_properties number.

## 5c. DIFFICULT parts only: overlay and grams per feature

Skip this for a simple part (boxes, plates, plain cylinders — the
bird house). Do it when the sheet has a section, pockets, chamfers or
fillets worth grams, bodies meeting at an angle, or a tolerance under
about 0.5 % of the mass (T handle, hose splitter, wheel, stool, lever
bracket). Both tools read only; neither changes the model.

1. **`compare_drawing`** — the model's edges laid OVER one view of the
   sheet. Call it once with only `drawing` to get the sheet with a
   pixel grid, read the box round the PART's outline in a view (not
   its dimensions; a rough box is fine), then call with `view` and
   `box`. For a section add `cut {axis, at}`; for a view of one body
   add `node_ids`. Do EVERY orthographic and section view.
   Green = both agree. RED = only the model has that line. ORANGE =
   only the drawing has it. Explain every red and orange stretch
   before going on (text or an arrow on the sheet is fine; a line is
   not). This is what shows a closed floor (globe), a hole between two
   pipes or a step at the wrong depth (splitter), a ledge (T handle).
   Shaded isometric pictures cannot be overlaid — use toby_check's
   side-by-side for those.
2. **`mass_by_feature`** with `density_kg_m3` and `tolerance_g` — what
   every boss, cut, chamfer and fillet weighs, largest first, and
   `check_first`: the ones heavier than the tolerance. For each of
   those, re-read its size, position and COUNT on the tiles. A feature
   worth 20 x the tolerance (the wheel's hub chamfers: 39 g on ±2 g)
   must be read twice; say the two or three heaviest uncertain ones in
   the answer.

## 6. Answer

Mass in the asked unit and precision, per-body breakdown, elapsed time
(`date +%T` again), and the 2-3 readings you are least sure of.

## 7. When told the answer is wrong

- Never adjust an unread feature to hit the given number. Go back to
  table B and C: which text or picture is not yet fully explained?
- Ask for a crop of the region you doubt rather than guess.
- When found, say which row was misread and why.

## 8. Save

`save_document` to `~/Documents/KherveCAD Library/TooTallToby/<Part>
<drawing no>, <size>, <material>, <mass>.kcad`. Leave it on screen;
start a new document only when the next drawing arrives. Add a line to
the "every past miss" list above when a new kind of misread happens.
