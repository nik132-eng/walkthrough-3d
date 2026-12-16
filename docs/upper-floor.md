# The upper floor: a climbable stair and the roof terrace

For houses built by the generic (SaaS) route (`build_plan.py --src`, `meta.generic`). House 1 is untouched (its own stair,
basement and `data/plan.json`, byte-identical).

## What a person finds

A traced stair that stands **inside** the house now goes somewhere. The walker taps the stair or walks to its foot, climbs
every tread (each 17.5 cm or so, the camera rises with the tread under the feet), passes a stair head ("mumty") door
2.1 m high and steps out on the roof terrace: the roof slab's top face (z = 3.15 m, the same everywhere: the storey height
of the house is one number, `meta.slab + meta.slab_t`), guarded by a parapet 1.0 m high along every open roof edge. The
way down is the same stair backwards.

**What it is not.** No first-floor plan exists in the input (a plan is one storey), so the "upper floor" is the roof
terrace plus the stair head, not rooms. `plan.upper.rooms` holds the stair head and the terrace so that a traced
first-floor plan can replace them later (rooms, walls, a floor slab at `SLAB`) without changing the stair or the viewer.

## How the stair is worked out (`tools/stair_climb.py`)

The trace gives a rectangle (flight, plus a landing square when the drawing shows one) and the side the foot is on. The
solver chooses what a builder would draw in that box, rise = floor to terrace (3.15 m):

* **Straight flight** when the box is long enough (about 4.3 m for 18 risers of 0.175 m with a 0.27 m going).
* **U stair (dog-leg)** otherwise: flight A up one side, 1 to 4 winders (or a flat landing) round a 10 cm well, flight B back
  on the other side, ending at the foot edge, where the stair head's door is. The usual plan-2 box (1.98 x 2.79 m) gives 7 + 3
  winders + 7 treads = 18 risers of 17.5 cm, going 27 cm, winders 20+ cm on the walk line, width 0.90 m.
* Refused with a reason when the box is too small or narrow (e.g. 1.6 x 3.2 m: "a U-stair needs about 1.9 x 3.1 m"): the
  build adds `meta.warnings` "No way up to the roof: ...", builds no upper level and the stair stays a closed solid as before.
* Limits: riser 12 to 19 cm, going on the flights at least 25 cm, winders at least 20 cm on the walk line, width at least 90 cm.

`tools/upper_floor.py` then checks the place: someone can step from a room onto the first tread (not walled, not outside), the
stair head stands on the roof and its door opens onto roof (a 1 m wide, 1.2 m deep patch beyond it, clear of the parapet).
Both mirror images of the layout are tried. Furniture keeps a 1 m deep patch in front of the foot clear (`furnish.py`), and
`generic_plan.repair_access` counts an unreachable foot like an unusable door.

## plan.json

* `stairs[i].climb`: `layout` (`straight`/`u`), `from`, `mirror`, `box`, `z0`, `z1`, `riser`, `risers`, `going`, `width`,
  `winders`, `treads` (`poly` in metres, top `z`, `kind` A/B/W), `walk` (the line a person follows, [x, y, z]),
  `enter_line`/`exit_line`/`exit_dir`, `well`, `sides`/`far`/`foot_block`/`well_segs` (collision while on the stair), `E`
  (ground point in front of the foot), `X` (terrace point in front of the door).
* `upper`: `z`, `opening` (the hole in the roof slab = the stair box), `parapet` {`rects`, `h`, `t`}, `head` {`walls` with
  heights, the archway `door` and its lintel, `roof`}, `rooms`, `collision.segments`, `exit_point`, `views.terrace`.
* `meta.levels = ["g", "u"]`; lights: a down light in the shaft and one in the stair head.

## Viewer (`viewer/src/nav.js`, `main.js`)

Ground collision has the box closed on its sides, the foot open. While on the treads (`onStair`, still level `g`) the
collision is the stair's sides, far end and well, the height is the tread under the walker. Through the stair head door
the level becomes `u` (height `upper.z`, terrace grid, parapet and head walls). Routes (tap on a room, the tour) go
ground -> foot -> walk line -> terrace and back. The minimap draws the roof level (slabs, parapet, head, treads) and the
terrace is a room chip.

## Blender (`blender/shell_generic.py`)

One prism per tread from the floor, guard walls along the well, the opening cut through slab and ceiling, parapet, stair
head walls (with the archway under a lintel) and head roof as occupancy-grid solids (`shell_grid()`), outside material
above the slab. **Not verified in Blender** (no bpy here): `tools/test_upper_floor.py` runs the builders against stubs and the
grid. Look (baked light in the shaft, the stair head, the terrace) needs a build on the Mac.

## Checks

* `tools/test_upper_floor.py` (CI): solver, a built house, both audits, negative tests, refusal, shell grid, house 1.
* `tools/audit_collision.mjs` section "the climbable stair and the roof terrace": routes up and down from the entry and every
  room view, random walkers on the treads, at the foot, in the doorway and on the terrace, pushes into parapet and head
  walls: height never jumps more than one riser, nobody leaves the box or the roof slab, nothing leaks.
* `tools/audit_living.py` `climb_rules`: equal risers (6 mm), riser, going, 2R+G comfort, winders, width, headroom to the head
  roof, lintel, guard along the well, terrace floor = roof slab top, parapet >= 0.9 m, every open roof edge guarded.
* `tools/test_generic_robust.py` injects a U stair box into the random layouts (`gen_layouts.add_stair`).

## Limits

* A straight stair whose top is at a wall (no 1.2 m of roof beyond the head door, e.g. a 5 m box wall to wall) is refused:
  the exit would open onto the parapet. A side door is not modelled.
* No handrail on the outer wall (only the well guard); a warning says so. The underside of the treads is solid masonry.
* One stair only (the largest inside one); other inside stairs stay closed.
* The terrace is flat and open (no water tank, no roof slope).
