# Auto-trace fidelity: what the 3D gets from your drawing

The owner's complaint: the 3D built from an auto-traced plan says less than the drawing. Stairs, columns, furniture
symbols, tags, sill notes, box-window projections, the compass and the dimension strings were not carried over, some
walls and rooms were wrong, and room names showed twice in the editor. This page measures that, before and after the
work on branch `ccr-7688400a-m2plo3` (December 2026).

## How it is measured

- `tools/audit_fidelity.py DRAFT.json [--k SCALE]`: recall and precision per element class against the hand trace of
  `plan/floor-plan.png` (`data/plan_src.json`) plus `tools/fixtures/floor-plan.truth.json` (furniture symbols, free
  tags, projections, dimension strings, compass, stair flights with their walking direction, label positions; image
  pixels, made by hand from the drawing). The tolerances are in metres and are listed in the tool's docstring (walls,
  doors and windows: corners within 0.15 m; rooms 0.30 m; columns 0.15 m; furniture centre 0.35 m or 50 % overlap;
  stairs 40 % overlap; compass 10 degrees).
- `tools/audit_fidelity.py DRAFT.json --checklist tools/fixtures/plan2.checklist.json`: counts only, for the owner's
  second plan. That drawing is **not in the repo** (its title block has personal details), so it is measured locally
  only; the checklist file holds counts and no text from the drawing.
- `tools/test_audit_fidelity.py` (CI) keeps floors a little under today's numbers for the full-size plan and a 60 % copy.
- "Before" is `tools/auto_trace.py` at commit `c544dcb`. A class that version did not write into the draft (columns,
  stairs, furniture, tags, dimension strings, compass) counts as 0: the old report read some tags and dimensions, but
  they never reached the plan or the 3D.

## Plan 1 (`plan/floor-plan.png`) against the hand trace

Recall / precision in %; `-` means nothing was found, so there is no precision. 60 % is the same plan resized to 60 %;
JPEG+blur is a full-size blurred JPEG.

| class | truth | full before | full after | 60 % before | 60 % after | blur before | blur after |
|---|---|---|---|---|---|---|---|
| walls | 24 | 54 / 48 | 54 / 56 | 38 / 25 | 38 / 26 | 42 / 36 | 42 / 36 |
| doors | 7 | 100 / 88 | 100 / 88 | 71 / 71 | 71 / 71 | 57 / 67 | 57 / 67 |
| door_tags | 7 | 100 / 88 | 100 / 88 | 71 / 71 | 71 / 71 | 57 / 67 | 57 / 67 |
| windows | 10 | 100 / 100 | 100 / 100 | 100 / 91 | 100 / 91 | 100 / 100 | 100 / 100 |
| window_tags | 10 | 50 / 100 | 100 / 100 | 60 / 100 | 90 / 90 | 70 / 100 | 100 / 100 |
| sills | 1 | 100 / 100 | 100 / 100 | 100 / 100 | 100 / 100 | 100 / 100 | 100 / 100 |
| rooms | 10 | 70 / 78 | 70 / 78 | 40 / 44 | 40 / 44 | 40 / 44 | 40 / 44 |
| room_names | 10 | 70 / 78 | 70 / 78 | 40 / 44 | 40 / 44 | 40 / 44 | 40 / 44 |
| labels | 9 | 100 / 100 | 100 / 100 | 100 / 100 | 100 / 100 | 100 / 100 | 100 / 100 |
| columns | 12 | 0 / - | 100 / 100 | 0 / - | 100 / 100 | 0 / - | 100 / 92 |
| stairs | 4 | 0 / - | 100 / 100 | 0 / - | 100 / 100 | 0 / - | 75 / 100 |
| stair_dir | 4 | 0 / - | 100 / 100 | 0 / - | 100 / 100 | 0 / - | 50 / 67 |
| projections | 7 | 0 / - | 100 / 100 | 0 / - | 100 / 88 | 0 / - | 100 / 100 |
| f:bed | 2 | 0 / - | 100 / 100 | 0 / - | 100 / 100 | 0 / - | 100 / 100 |
| f:bedside | 4 | 0 / - | 100 / 100 | 0 / - | 50 / 100 | 0 / - | 100 / 100 |
| f:wardrobe | 2 | 0 / - | 100 / 100 | 0 / - | 0 / - | 0 / - | 0 / - |
| f:sofa | 2 | 0 / - | 100 / 100 | 0 / - | 100 / 100 | 0 / - | 0 / 0 |
| f:coffee_table | 1 | 0 / - | 100 / 100 | 0 / - | 100 / 100 | 0 / - | 0 / - |
| f:tv_unit | 1 | 0 / - | 100 / 100 | 0 / - | 100 / 100 | 0 / - | 100 / 100 |
| f:mandir | 1 | 0 / - | 100 / 100 | 0 / - | 100 / 100 | 0 / - | 100 / 50 |
| f:rug | 1 | 0 / - | 100 / 100 | 0 / - | 100 / 50 | 0 / - | 100 / 100 |
| f:dining_table | 1 | 0 / - | 100 / 100 | 0 / - | 100 / 100 | 0 / - | 0 / - |
| f:chair | 6 | 0 / - | 100 / 100 | 0 / - | 100 / 75 | 0 / - | 0 / - |
| f:counter | 2 | 0 / - | 100 / 100 | 0 / - | 50 / 50 | 0 / - | 50 / 100 |
| f:hob | 1 | 0 / - | 100 / 100 | 0 / - | 100 / 100 | 0 / - | 100 / 100 |
| f:sink | 1 | 0 / - | 100 / 100 | 0 / - | 100 / 33 | 0 / - | 100 / 100 |
| f:squat_pan | 1 | 0 / - | 100 / 100 | 0 / - | 0 / - | 0 / - | 100 / 100 |
| f:wc | 1 | 0 / - | 100 / 100 | 0 / - | 0 / - | 0 / - | 0 / - |
| f:basin | 2 | 0 / - | 100 / 100 | 0 / - | 0 / - | 0 / - | 0 / 0 |
| tags | 23 | 52 / 92 | 100 / 100 | 48 / 85 | 96 / 100 | 48 / 85 | 100 / 100 |
| dims | 9 | 0 / - | 100 / 100 | 0 / - | 100 / 100 | 0 / - | 67 / 100 |
| compass | 1 | 0 / - | 100 / 100 | 0 / - | 100 / 100 | 0 / - | 0 / - |
| furniture (all) | 29 | 0 / - | 100 / 100 | 0 / - | 69 / 77 | 0 / - | 45 / 68 |

**Read this with care.** The symbol rules in `tools/auto_symbols.py` were written while looking at this drawing, so the
full-size 100 % figures are an upper bound, not what a new plan will get. The 60 % and blurred copies, and plan 2, are
the fairer test.

## Plan 2 (the owner's second plan, local only) against the checklist

| item | want | before | after |
|---|---|---|---|
| stair flights (straight flight with arrow, small top stair, verandah steps) | 3 | 0 | 3 |
| western WCs | 2 | 0 | 2 |
| Indian WC | 1 | 0 | 1 |
| wash basins | 3 | 0 | **2** |
| beds (2 pillows each) | 3 | 0 | 3 |
| hob | 1 | 0 | 1 |
| sink with drainboard | 1 | 0 | 1 (the bowl only; the drainboard is not drawn in 3D) |
| fridge ('F') | 1 | 0 | 1 |
| L-sofa | 1 | 0 | 1 (two arms) |
| TV unit | 1 | 0 | 1 |
| pooja unit | 1 | 0 | 1 |
| columns (about 10) | 10 +- 3 | 0 | **16** |
| unnamed "Room 1" (wash area / corridor) | 0 | 1 | 0 (now "Passage", type lobby) |
| **items as drawn** | 13 | **0 of 13** | **11 of 13** |

Also on plan 2: 3 bedside pairs, a coffee table, 2 counters, 10 projections, the north arrow, 17 tags, 8 dimension
strings and W3's sill note (S.L. 41") are read. Tracing takes about 4 s per plan on this machine.

## What changed

- `tools/auto_symbols.py` (new, OpenCV rules only; every detection has a confidence, below 0.5 it goes to the report,
  not the draft): stair flights with tread count, width, run and walking direction (arrowhead, turn, or the room it
  leads to), columns (hatched squares), box-window / sunshade projections with their B1/CB1 tags, furniture (bed,
  bedside, wardrobe, sofa incl. L-shapes, coffee table, TV unit, pooja unit, rug, dining table and chairs, counter,
  hob, sink, fridge, western and Indian WC, basin), the north arrow, and tags/dimensions/sill notes as annotations.
- OCR: two passes (upright and turned a quarter) merged so each piece of text is read once; the turned pass only adds
  vertical text and short tags, and is never erased from the wall mask (it read wall stubs as text and cut walls).
- Walls that are furniture outlines (a wardrobe front, the sink's drainboard) are dropped and the rooms rebuilt, unless
  the band has a different room on each side. An unlabelled region that several doors open into, or a long narrow one,
  is named "Passage" (type lobby) instead of "Room N".
- The draft (`plan_src.json`) gains optional `columns`, `stairs`, `furniture`, `projections`, `north`, `annotations`
  (schema, `tools/plan_src_json.py`, the web model). In the generic build, drawn furniture **replaces** the room-type
  template in that room (rooms with nothing drawn keep the template); drawn stairs become flights with heights;
  columns and stairs block walking; `blender/shell_generic.py` builds treads and sunshade slabs. The original house
  (`data/plan.json`) is byte-identical.
- The overlay (`docs/auto_trace-overlay.png`, or `--debug-overlay`) colour-codes every class with a legend; room names
  sit in a chip in the room's corner, not over the drawing's own label. The editor does the same (this was the "text
  read twice" the owner saw), and shows the read stairs, columns, furniture and sunshades.
- The report has a "Captured from your drawing / not found" list (`report.captured`), shown on the project page next
  to the confidence line, and written by `tools/plan2house.py` to `captured.txt`.

## Honest limits (still not captured, or wrong)

- **Walls:** about half of the hand-traced walls match within 15 cm on plan 1 (single-line walls, 1T stubs and the
  pooja stubs are missed). Rooms: 7 of 10 on plan 1; the lobby merges into the living room (the drawing has no lobby
  label and no wall there), the pooja room takes the living-room alcove (its stub walls are missed).
- **Plan 2 rooms:** doors drawn as grey leaves are not recognised, so both master bedrooms leak into the passage
  between them and the split follows the label positions, not the walls. The wash area (drawn beyond the wall line in thin outlines) is now read in full: `tools/auto_enclosure.py`.
- **Plan 2 counts:** one basin missed (3 drawn, 2 found); 16 columns found where the owner counts about 10 (wall-corner
  hatches are counted too). The drainboard is not modelled.
- **Low resolution and blur:** at 60 % wardrobes, WCs and basins are lost; on the blurred copy most living/dining
  furniture and the compass are lost. The report lists them as not found.
- **Stairs in 3D** are tread boxes in a single-storey shell: the flight rises into the roof slab (no stair opening, no
  railing). The "upper" headroom rule of the original house does not apply to them. Drawn pieces that break a design
  rule (an L-sofa's arms block each other's front, chairs under a stair, a TV unit in a mistraced door's swing) are
  kept and listed in `meta.drawn_conflicts`; only a room that cannot be reached at all drops them.
- **Not verified:** the Blender look of the new pieces (bpy is not installed here; the geometry is checked by
  `tools/test_blender_generic_stub.py` only). Check it on the Mac: `worker/start.sh --drain`, or
  `python3 tools/plan2house.py PLAN.png --out DIR --fast`.

## Stairs and enclosures, thought through as a person living there (owner's review of plan 2)

- **Foot at the open end.** You step onto a stair at its foot, so the foot must open onto floor. A drawn arrow can sit on a
  sealed landing (a dog-leg: the arrow marks the upper flight, which returns over the lower one). `auto_trace.stair_access`
  turns a flight whose foot faces a wall round to the open end (`report.stair_access`); both ends sealed is reported.
  Plan 2's stair now starts at the verandah and climbs south to its landing (the elevation shows this stair tower).
- **Landing.** The square with two diagonals (`auto_symbols.landing`, either end) is kept as a `landing` run of the stair: a
  solid platform at the top of the flight in the 3D (`build_plan.detected_stairs`, `shell_generic.build_stairs`).
- **Stair room vs steps outside.** A stair walled on both long sides is `inside` (on the floor); steps in the open start at
  the ground (the verandah steps).
- **No gap at the verandah.** A room grows over a gap of up to 0.6 m (a kerb, the 12 in. rim) to the end of a stair that
  opens onto it (`auto_trace.link_stairs`, `report.stair_links`).
- **Thin-outlined extensions** (the wash area beyond the wall line): a room edge with no wall, two long lines at its ends and a
  closing line (`auto_enclosure.find`) -> the room grows into the box and the lines become thin walls (`report.enclosures`).
- Still a single-storey shell: the stair stops at its landing (about 1.2 m up) and is blocked for the walker; the upper
  floor and the roof terrace the elevation shows are not modelled. Test: `tools/test_stair_access.py`.

## Resident audit: can a person live here? (`tools/audit_living.py`, any plan.json)

A 0.6 m walker starts at the entry on a 5 cm grid of the viewer's own blocked cells. The report (`--md`, `--png`, `--json`; the
worker's plan2house writes `living.md` + `living.png`) says, per room, the route (rooms passed, doors used, metres, narrowest
point); per door whether both sides are floor; per solid piece whether there is a standing spot at its front (chairs, kerbs: any
side); windows reachable; stair feet; unreachable pockets; enclosed gaps that belong to no room. The architect's half checks one
storey height (ceilings under the slab, wall tops, door heads, window heads on the lintel line) and stairs to code (riser 100-190
mm, going >= 250 mm, 2R+G 550-700 mm, width >= 0.9 m, landing, 2.0 m headroom, handrail above 0.6 m).
`generic_plan.repair_access` runs the same audit after the furniture: a door leaf is turned or one piece dropped (template first,
decor first) while that makes more rooms, doors and pieces usable. 35 generated layouts (7 kinds x 5 seeds): before, 10 rooms
unreachable, 11 doors unusable and many pieces unusable; after, 0 errors (`tools/test_generic_robust.py` checks it).
Plan 2 reports one real error, `stair_headroom`: the flight's top is 1.23 m up and the roof slab is at 3.0 m (1.77 m of
headroom); the stair really continues to the first floor / roof terrace (the elevation), which a single-storey model does not
build. That needs the upper-floor plan and a stairwell opening in the slab: not guessed. House 1 (basement, own stair) is audited
by `tools/audit_nav.mjs`.
