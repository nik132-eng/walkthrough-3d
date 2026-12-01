# Phase 2 plan: fridge, basement, exterior, trees

Phase 1 is finished and live (https://walkthrough-3d.vercel.app): ten ground-floor rooms, all critic "yes".
Phase 2 adds what the owner asked for after seeing it:

1. The kitchen fridge is badly placed.
2. A view of the house from outside, with the exterior detailed to match `plan/exterior-reference.webp`.
3. The basement in `plan/basement-plan.png`.
4. Proper trees and landscape.

Each chunk below is sized for one working session. Do them in order unless a chunk says it is independent.
Tick the matching box in `docs/remaining-work.md` (section "Phase 2") when a chunk's **Done** line is true.

---

## Rules for every chunk

- Read `README.md`, this file and `.claude/skills/finish-walkthrough/SKILL.md` first.
- Git identity: `git config user.name "nik132-eng"`, `git config user.email "nikunjrohit10@gmail.com"`,
  remote `git@github-nik132:nik132-eng/walkthrough-3d.git`. Commit at the end of each chunk with `git add <named paths>`,
  never `git add -A` (renders/tmp holds large scratch files).
- Never hand-edit `data/plan.json` or `viewer/public/house/*`. Sources: `tools/plan_src.py` (trace), `tools/design_src.py`
  (furniture, lights), `blender/*.py` (geometry, materials), `viewer/src/*` (app). `tools/build_plan.py` writes plan.json;
  `node tools/pack_assets.mjs` writes the viewer copy.
- After any change to `plan_src.py` or `design_src.py`:
  `.venv/bin/python tools/build_plan.py && .venv/bin/python tools/check_paths.py && node tools/audit_nav.mjs`.
  `check_paths` must report `unreachable=[]` at 0.68 m and `audit_nav` must print `PASS`.
- Blender: `.venv-bpy/bin/python blender/build_scene.py`, then
  `.venv-bpy/bin/python blender/render_rooms.py --cpu --samples 48 --size 1080x720 <views>`. GPU Cycles crashes in the
  sandboxed shell; always pass `--cpu` (bake: `blender/bake.py bake day --cpu`).
- Look at every render you produce before claiming a change works. Scratch files go in `renders/tmp/`.
- Critic reviews: pack with `.venv/bin/python tools/critic_pack.py <round> <ids>`, give each fresh subagent the exact file
  paths, check every claim against `data/plan.json` before acting, log in `docs/critic-log.md`.
- Do not re-bake before chunk 8 or deploy before chunk 9. Bakes take about 30 min on CPU.

## Coordinates you will need

| Drawing | Scale | Origin (metre 0,0) | Notes |
|---|---|---|---|
| `plan/floor-plan.png` (ground floor) | 92.169 px/m | px (193, 208) = north-west outer corner | x east, y south. All `plan_src` / `design_src` numbers use these pixels. |
| `plan/basement-plan.png` | 70.5 px/m (715 px = 33'3", 804 px = 37'4.5") | px (337, 437) = basement north-west outer corner | Measured from the written dimensions; both axes agree within 0.2%. |

Heights: ground-floor finished floor = 0. Outside ground = -0.6 (`meta.ground_z`). Ceilings 3.0 m (living, verandah) and 2.7 m elsewhere.

---

## Decisions (defaults are used unless the owner says otherwise)

| # | Question | Default | Why |
|---|---|---|---|
| D1 | **Confirmed by the owner (2026-11-30): rainwater tank.** The block between the six columns is labelled both "RAINWATER STORAGE TANK" and "BEDROOM 13'3"x16'0"" (the BEDROOM size equals the tank's inner size). | **Covered tank sunk below the basement floor** (revised in chunk 2): cover slab flush with the floor, 0.6 m manhole, depth 2.0 m assumed; the six columns stand on its walls. | The drawn car sits on the entrance axis, so vehicles drive over the tank block; a tank with walls to the ceiling would block the entrance. |
| D2 | Basement floor level | **-2.85 m** (2.7 m clear under a 0.15 m ground-floor slab) | Not written on the drawing. |
| D3 | How the basement lines up under the ground floor | **North-west outer corners coincide.** The basement is then 0.30 m wider (east) and 0.65 m longer (south) than the ground floor. | The basement stair block then sits exactly under the existing external north stair (`plan_src.EXT_STAIR`, x 0.7-4.1 m), which is how stacked stairs are normally built. Confirm with the overlay in chunk 2. |
| D4 | North road level and vehicle entrance | **Walk-out basement** (revised in chunk 2): apron and road at **-2.70 m**, one 2.68 m ramp (5.6%) down to the floor at -2.85 m, opening 3.36 m wide in the north wall (x 6.56-9.92 m). | The exterior render shows the opening's sill at road level, and the drawing shows a 0.7 m ramp trapezoid, not a long ramp. The forecourt (-0.6 m) sits 2.1 m above the road behind the curved retaining wall. |
| D5 | Upper floor | **Visual only** (not walkable): the stair-head room with the water tank, the front room, terrace parapets with black railings and the glass balustrade, as in the exterior render. | The upper floor has no plan. |

Chunks 1, 4 (upper-floor massing), 5 (trees) and 7 (orbit view) do not depend on D1-D4.
If an answer arrives later, the change is local: D1 to D4 live in `plan_src.py` constants created in chunk 2.

---

## Chunk 1: fix the fridge (independent, small)

**Problem (verified).** `design_src.py` places `kt_fridge` at px 1011-1077 x 802-872 (north-east corner) with `face="s"`.
The east counter `kt_base_e` starts at y 872 directly in front of it, so the fridge doors face the counter end: they cannot
open and the visitor sees only the fridge's side. The architect's plan draws an L counter (north run, then the east run with
hob and sink) and no fridge, so the position is a design choice.

**Change.**
1. Swap the fridge and the short north counter: fridge at px ~958-1022 x 802-872, `face="s"`, doors facing the open floor.
2. Make the corner (px 1022-1077 x 802-872) a base cabinet so the L counter is continuous; move `kt_wall_n` (wall cabinet)
   and the under-cabinet light `L("kitchen", "strip", 984, 838, ...)` over the corner unit.
3. Keep 0.7 m clear between the fridge front (y 872) plus an open door and the dining chairs; the path check enforces it.

**Check.** Build + `check_paths` + `audit_nav` pass. Render `kitchen`, `dining`, `stair`; the fridge front with handles is
visible and nothing sits in front of it.
**Done.** Renders checked; a fresh kitchen critic still says yes; `docs/human-check.md` "North kitchen counter" note
updated if the counter layout changed.

---

## Chunk 2: trace the basement (data only)

**Goal.** `data/plan.json` gains a `basement` block, built from new constants in `tools/plan_src.py` (basement-plan pixels,
converted with the scale and origin above, then shifted per D3).

**Contents to trace** (`plan/basement-plan.png`):
- Outer wall rectangle px (337, 437)-(1052, 1241); inner face about px (352, 452)-(1036, 1225), so walls about 0.21 m.
- Six columns (magenta hatched squares) at px x 726 and 1027, y 461, 633, 822 (about 0.23 m square).
- Tank block (D1): double cyan lines px (718, 453)-(1036, 830).
- Stair: L shape. Straight flight in the strip north of the basement, px x 352-625, y 365-437, rising east to ground level;
  three winder/entry treads turn south into the basement at px x 352-417, y 437-494.
- Vehicle opening and ramp walls on the north side, px x 768-1035 (dashed lines up to the road edge at y 248).
- Car parking bay: the drawn car at px (808, 893)-(955, 1170).
- Levels: `floor_z` (D2), `road_z` (D4).

**Also.** Extend `build_plan.py`'s overlay to write `docs/overlay-basement.png` (traced lines on the basement drawing) and
print an overlap score like the ground floor's.

**Check.** `build_plan.py` runs; open `docs/overlay-basement.png` and confirm traced walls, columns, stair and opening sit on
the drawn lines; the overlap score is printed. Ground-floor `check_paths` and `audit_nav` still pass (nothing on the ground
floor changed).
**Done.** Overlay checked by eye; D3 alignment confirmed: the east end of the traced basement stair flight (x 4.09 m) matches the east end of `ext_stair` (x 4.09 m) within 0.15 m.

---

### Chunk 2 result (done)

Traced in `tools/plan_src.py` (`B_*` constants), converted by `tools/build_plan.py` into `plan.json["basement"]`, with
`docs/overlay-basement.png` (96.3% of the traced outline within 3 px of the drawn lines) and `tools/check_basement.py`
(12 asserts, all pass). What the trace established, measured from pixel scans:

- Scale 21.5 px/ft (70.54 px/m), origin px (336, 437). Outer 10.14 x 11.41 m; walls 0.227 m; clear height 2.7 m.
- **Tank** outer x 5.41-9.92 m, y 0.23-5.57 m; inner 4.04 x 4.88 m = the written 13'3" x 16'0". Six columns 0.24 m on its walls.
- **Stair**: arrow = up. 3 treads north from the basement floor, a corner landing, then 11 treads east: 16 risers of 6 3/4" (0.171 m).
  Its platform (x 4.09-6.43 m, y -0.92-0 m) is at z -0.107 m, directly in front of the ground-floor **north door D2**
  (x 5.35-6.40 m). The flight's east end and strip width match `ext_stair` (x 4.09 m, y -0.91-0 m) within 0.01 m, so D3 holds.
- **Opening** in the north wall x 6.56-9.92 m (3.36 m; drawn 768..1035 px but the stair block's east face intrudes), the drawn dashed driveway lines run 1.97 m long to the road line. The road is drawn 3.05 m wide with a dashed centreline.
- **Car bay**: the drawn car is 2.1 x 4.0 m at the south end, on the entrance axis.
- **Not traced / unclear**: the north wall's inner face has no drawn line (inferred from the other walls' thickness), the
  drawing's slanted ramp side lines, and the cyan hidden lines around the stair platform.

**Consequences for later chunks**
- Chunk 3: the tank is a floor-level cover over a sunk tank, not a walled block; the basement stair surfaces at D2.
- Chunk 4: the north yard is at -2.70 m (road level), so the solid wall under the external stair and the grass strip
  at its base run down to -2.70 m, as in the reference render. `ext_stair` still starts at -0.6 m in `plan_src.py`; check it.
- Chunk 6: D2 is a **closed** door in the ground-floor trace. The basement stair arrives at it. Either keep D2 closed
  (visitors reach the basement by the driveway) or open it; decide there and re-run `check_paths`/`audit_nav`.

---

## Chunk 3: build the basement in Blender

**Files.** `blender/shell.py` (new `build_basement(B)`, called from `build_shell`), `blender/materials.py`,
`tools/design_src.py` (basement lights and a parked car), `blender/render_rooms.py` (cameras).

**Steps.**
1. Floor slab at `floor_z`, retaining walls from `floor_z` to the ground-floor slab underside, columns, beams under the
   ground-floor walls (simple 0.23 x 0.45 m drop beams on the column lines).
2. Tank (D1): sunk below the floor: build the tank walls and water void below `floor_z` (depth `basement.tank.depth`), a cover slab flush with the floor with a 0.6 m manhole, and the six columns rising from its walls.
3. Stair: build `basement.stair` (3 treads, corner landing, 11-tread flight east, platform at -0.107 m), enclosed by `bs_n`/`bs_e`, with a handrail on the open side.
4. North opening (`basement.opening`, head 2.4 m) with a roller shutter (open), the 2.68 m ramp (`basement.ramp`, 5.6%) and 0.23 m retaining walls along both sides; chunk 5 reshapes the plot around them (parapets as in the reference render, the road).
5. Materials: power-floated concrete floor with parking bay lines, plastered and painted walls, exposed slab soffit.
6. Lights: batten tube lights on the slab soffit (add to `design_src.py` as `L("basement", ...)`), one wall light at the
   stair foot.
7. Furniture: one parked car in the drawn bay (simple procedural car body, no brand styling), a two-wheeler optional.
8. Cameras: `basement` (from the ramp opening looking south-west), `basement_b` (from the stair foot looking east).

**Check.** Scene builds; render both views and look at them; nothing on the ground floor moved (re-render `kitchen` and
compare with the previous render).
**Done.** Both basement renders checked; a fresh critic with `basement-plan.png` + renders says yes (repeat until it does,
logging each round as "Basement round N").

---

## Chunk 4: exterior detail to match the reference

**Reference.** `plan/exterior-reference.webp`, seen from the north-east: the east facade (verandah, wood-clad columns,
stone pier by the main door, paved forecourt) on the left, the north facade (external stair rising across it, basement
opening below) on the right.

**Files.** `blender/shell.py` (new `build_upper(B)`, extend `build_site`), `blender/materials.py`, `blender/render_rooms.py`.

**Steps.**
1. Upper floor (D5): stair-head room above the internal stair with a door and the white water tank on its roof; front room
   above the living room with a door; terrace parapets with black horizontal railings; glass balustrade at the front
   terrace; slab edges with grey bands as in the reference. Visual only, no collision.
2. Ground-floor facades: check the stone-clad pier, wood-clad verandah columns, window frames (thin black) and the high
   slit windows on the north wall against the reference; add sunshades (chajjas) over windows where the reference shows them.
3. External north stair: solid stepped flight with a side wall rising along the north facade, as in the reference.
4. Exterior cameras: `ext_ne` (the reference viewpoint: from the north-east corner of the plot, eye 1.6 m above the road),
   `ext_e` (front, from the forecourt), `ext_n` (north side), `ext_aerial` (45 degrees down from the south-east).

**Check.** Render the four exterior views; put `ext_ne` next to the reference and list the differences; fix the large ones.
Interior renders that look out of windows (`living`, `bedroom`, `kitchen`) still look right.
**Done.** A fresh critic with the reference + four renders says yes ("Exterior round N" in the critic log).

---

## Chunk 5: site, landscape and trees

**Files.** `blender/shell.py` (`build_site`), `blender/furniture.py` (new tree and plant models), `blender/materials.py`.

**Steps.**
0. DONE in chunk 4: the black ground band north of the plot was a redundant lawn strip coplanar inside the north grass band (coincident faces render black); removed. `tools/check_coplanar.py` now gates this bug class: run it after every scene change, and build pieces that abut, never overlap.
1. Ground shaping per D4: east forecourt at -0.6 in grey pavers; north road at `road_z` with a kerb; vehicle ramp from the
   road down to the basement opening with side walls; low white compound wall with a gate on the road side, as in the
   reference.
2. Trees, procedural, no downloaded assets: a coconut palm (curved trunk, 12-16 frond cards), two or three conifers
   (stacked cones with leaf-card noise), two broadleaf trees (branching trunk, clustered leaf cards). Keep each tree under
   about 3k triangles; leaf cards use an alpha-tested leaf texture made in `materials.py`.
3. Planting: potted plants along the forecourt edge and the verandah steps, a planter strip by the compound wall, lawn
   strips. Place to match the reference.
4. Replace the old blob trees in `build_site`.

**Check.** Render the four exterior views again plus `verandah` and `wash` (their backdrop changes). Triangle count printed by
`build_scene.py` for the `site` group stays under about 60k.
**Done.** Renders checked against the reference; exterior critic still says yes.

**Result (built).** See "Phase 2, chunk 5" in `docs/critic-log.md`. Deviations from the steps above: trees are solid low-poly (no alpha leaf cards); the plot boundary is x -4.5..17, the road edge is the plan's y = -2.68; the forecourt is the whole plot paving, not only the east side; the viewer does not see any of this until chunk 8.

---

## Chunk 6: viewer, walking outside and into the basement

**Problem.** `viewer/src/nav.js` has one ground grid (x -1..14.5, y -1..13.5 m) kept only where it connects to the living room,
and `height()` is 0 everywhere except the internal stair. The basement is directly under the ground floor, so one 2D grid
cannot hold both.

**Design.**
1. Levels: `ground` (house, verandah, site) and `basement`. Add `state.level`, like the existing `state.onStair` flag.
2. Height on the ground level: 0 inside the house and verandah, a ramp over the verandah steps, -0.6 on the forecourt and
   lawn, following D4 on the north side.
3. Transitions: walking down the external stair or the vehicle ramp switches `level` to `basement` at its foot, and back.
   Model them as walled ramps, the same way the internal stair works now.
4. A second segment list and grid for the basement from `plan.basement`; extend the ground grid to the plot
   (x -4.5..17, y -4.5..14.2).
5. `roomAt` and the minimap know the level; the basement gets a minimap layer and a room chip; "Outside" gets a chip too.
6. Extend `tools/audit_nav.mjs` to run both levels and report the basement, forecourt, ramp and both stairs.

**Check.** `node tools/audit_nav.mjs` prints `PASS` with the new spots; `node tools/test_viewer.mjs http://localhost:5199/`
passes all existing checks plus new ones: walk from the verandah down the steps to the forecourt, down the ramp into the
basement, up the basement stair to the outside.
**Done.** All tests pass at 390 px width.

---

## Chunk 7: viewer, exterior orbit view (independent of 6)

**Steps.**
1. Add an "Outside" button that switches to an orbit camera (`three/examples/jsm/controls/OrbitControls.js`) around the
   house centre: drag to rotate, pinch to zoom, polar angle limited so the camera never goes under the ground, distance
   8-35 m. Start at the `ext_ne` viewpoint.
2. Leaving orbit returns the walker to where it was. Room label shows "Outside view". The share link encodes orbit mode.
3. Keep all geometry visible in orbit mode; the house is a closed shell from outside.

**Check.** Extend `tools/test_viewer.mjs`: enter orbit, rotate, screenshot, leave orbit, position restored, no page errors.
**Done.** Test passes at 390 px; screenshot looked at.

---

## Chunk 8: freeze, critic pass, bake, pack

1. Whole-home critic again with one render per room plus the basement and exterior views.
2. Geometry freeze. Then `blender/bake.py unwrap`, `bake day --cpu`, `bake evening --cpu`. Add a `basement` bake group
   (2048 px) and raise `site` to 2048 px in `bake.py GROUPS`; the exterior needs it.
3. `node tools/pack_assets.mjs`; payload must stay under 30 MB (phase 1 is 10.24 MB).
4. Day/evening toggle check (see how phase 1 did it in the critic log): both modes load all lightmaps with HTTP 200.

**Done.** Payload printed under 30 MB; toggle check passes; `.ktx2` files committed through Git LFS.

## Chunk 9: test, contact sheet, deploy, docs

1. `node tools/test_viewer.mjs http://localhost:5199/` at 390 px: all checks pass.
2. `renders/contact-sheet.png`: one render per room plus basement and the four exterior views.
3. Update `README.md` status, `docs/human-check.md` (D1-D5 and any new limits), tick `docs/remaining-work.md`.
4. Deploy: `cd viewer && vercel deploy --prod --yes --scope nik132engs-projects` (project `walkthrough-3d` is already
   linked). Ask the owner before deploying unless they have said not to ask.
5. Run the 390 px test against https://walkthrough-3d.vercel.app/; all checks pass.

**Done.** Live test passes; commit and push.

---

## Order and dependencies

```
1 fridge ───────────────────────────────┐
2 basement trace → 3 basement build ─┐  │
4 exterior detail → 5 site + trees ──┼──┼→ 8 freeze, bake, pack → 9 test, deploy
6 viewer levels (needs 2, 5) ────────┤  │
7 viewer orbit (any time) ───────────┘──┘
```

Chunks 3, 4 and 5 all edit `blender/shell.py`: run them one after another, not in parallel.


---

## Status at the end of the build (chunks 1-9)
All nine chunks are built and checked. Open for the owner: the exterior (chunk 4) and site (chunk 5) critic bars were not met on style, tone and trim only (see `docs/critic-log.md`), and two corrections after the owner's review of the build: no room on the terrace and the stair ends at the living room's door D2 (done), the kitchen stair's head enclosure with the water tank is kept pending the owner's word.
