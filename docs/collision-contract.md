# Collision contract

What stops the walker in the viewer, what the house shows, and how the two are kept equal. Checked by
`tools/audit_collision.py` (exact geometry) together with `tools/audit_collision.mjs` (the viewer's own `viewer/src/nav.js`
driven through node), and for random houses by `tools/test_generic_robust.py`.

## The walker

| Quantity | Value | Where |
|---|---|---|
| Body | circle, radius `plan.meta.radius` = 0.3 m (a 0.6 m walker) | `nav.js` `resolve()` |
| Eye | `plan.meta.eye` (1.6 m) above the floor | `main.js` |
| Camera | perspective, near plane 0.05 m, field of view 28-95 deg (pinch), phone aspect up to 2.4 | `main.js` |
| Near-plane need | the eye must stay >= 0.15 m from a wall (half-diagonal of the near plane at 95 deg, aspect 2.4) | audit `camera` |
| Move | `Nav.move` in steps of <= 0.08 m; each step pushes the circle out of every segment (4 passes) | `nav.js` |
| Path grid | free cells >= R + 0.02 m from every segment; 0.1 m cells (house 1), 0.05 m (new houses); only cells connected to the entry | `nav.js` `Grid` |

## What is solid (the body band)

A thing stops the walker when it stands in the body band **0.3 m to 1.75 m** above the floor (`generic_plan.BODY`):

1. **Walls**: every wall piece with `z0 < 1.75` and `z1 > 0.3`. A beam (starts above 0.3 m) is not a wall for the walker;
   `blender/shell_generic.py` builds such a piece from `z0` up, so what you see and what stops you agree.
2. **Windows**: the whole window rect (sill wall and glass), also where the trace split the wall round it.
3. **Doors**: a closed door is its rect; an open door is its leaf, a segment from `hinge` to `leaf_end` (a 4 cm board).
   A leaf never swings through a wall or out of the house through an inner door (`generic_plan.fix_leaves`).
4. **Columns** and **stair flights** of a stair that does not climb (a stair the solver refused, or an outside one). A stair that
   climbs (`stair.climb`, docs/upper-floor.md) is not a solid: its box is walled on the sides, the foot is the way in, and
   the walker follows the treads (`nav.js` `onStair`, level `g`) up to the roof terrace (level `u`). On the terrace the
   parapet and the stair head's walls (`plan.upper.collision`) stop the walker.
5. **Furniture** with `solid: true` (by default: reaches below 1.7 m and above 0.3 m). Curtains, rugs, blinds, wall art,
   pendants, fans, a table lamp on a bedside are passable. A floor-standing piece marked not solid (house 1's floor lamp)
   is reported as a warning (`ghost`), not an error.
6. **The floor slab**: new houses fence the walker to `floor_slabs` (no stepping off the plinth into the garden).

House 1 (`data/plan.json`) keeps its own rule in `build_plan.collision` (walls with `z0 <= 1.0` and `z1 >= 0.5`, no windows,
verandah steps, basement stair) so it stays byte-identical; its stair and basement are audited by `tools/audit_nav.mjs`.
New houses (`build_plan.py --src`, `meta.generic`) use `generic_plan.collision` (the rule above).

## Guarantees for a new house

After `build_plan.py --src TRACE.json` the plan must satisfy, and `audit_collision.py` checks:

| Class | Error when | Fixed in the builder by |
|---|---|---|
| `leak` | the walker centre enters or crosses a wall, window, closed door or leaf | windows in the collision, seam fillers, 5 cm path grid |
| `inside` | the walker centre enters a solid piece, column or stair | furniture boxes in the collision |
| `outside` | the walker leaves the floor slab | slab edges in `nav.js`, slab mask in `check_paths.py` |
| `camera` | the eye comes closer than 0.15 m to a tall wall | R = 0.3 >> 0.15 |
| `spawn` | a start or jump point is inside something | `free_views`, `main.js` default view through `nearestFree` |
| `unreachable` | a room has under 0.3 m2 a walker can reach from the entry (doors open, furniture placed) | `fix_leaves` (one or two leaves turned), furniture pruning (one or two pieces), `check_paths` "can stand in the room" |
| `door_blocked` | an open door is narrower than the walker, or a straight walk through it stops | leaf turning |
| `window`, `low_wall`, `high_wall` | a window off every wall; a wall in the body band missing from the collision | `generic_plan.collision` |

Warnings (do not fail): `seam` (slit under 0.6 m between wall ends), `opening` / `exterior_opening` (a gap with no door:
open plan or a trace error), `door_narrow` (clear width under 0.8 m), `door_leaf` (a leaf pointing out of its room),
`ghost`.

## Input contract (`plan_src_json.sanity`, `build_plan.py`)

Refused with exit code 2, one `error: ...` line on stderr, and no plan.json written (the file is written atomically):
schema errors (NaN, non-numbers, coordinates beyond +-100000 px, over 2000 walls / 500 rooms / 1000 doors or windows,
duplicate ids, inverted rects), nothing traced, a wall/door/window under 5 cm long, a room under 0.25 m2, two rooms
overlapping by over 0.5 m2 and 30 % of the smaller, a house under 2.5 m or over 200 m across (wrong `px_per_m`).

Built with a warning in `plan.meta.warnings` (and printed): a house under 4 m or over 60 m across, walls/doors/windows
traced as single lines (given 0.08 m thickness), doors under 0.5 m, rooms no door opens into, no door to the outside,
rooms a 0.68 m walker cannot reach.

## Running it

```bash
.venv/bin/python tools/audit_collision.py data/plan.json --png /tmp/h1.png        # house 1: 0 errors, 9 warnings
.venv/bin/python tools/build_plan.py --src T.json --out /tmp/p.json && .venv/bin/python tools/audit_collision.py /tmp/p.json --quick
.venv/bin/python tools/gen_layouts.py 17 --out /tmp/g17.json                          # a random valid trace (seeded)
.venv/bin/python tools/test_generic_robust.py                                         # CI: ~90 s
```

The overlay PNG marks leaks red, stand-inside orange, off-slab purple, camera magenta, doors yellow, seams dark red,
door-less openings cyan and unreachable rooms grey.

## Not covered

- The look: whether Blender builds the seam fillers and beams as the plan says (`shell_generic.py` is stub-tested only).
- A real phone: touch feel, frame rate, the near plane on the actual screen.
- House 1's stair and basement walk (`tools/audit_nav.mjs` covers them).
