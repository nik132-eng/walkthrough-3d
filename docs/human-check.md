# Human check before construction

This walkthrough is a visualisation built from one floor plan image. It is not a construction
document. A licensed architect and a structural engineer must verify everything below.

## Structural items (not designed here)
- Column positions were read from the hatched squares on the plan (12 found, about 230 mm square). Sizes, reinforcement and footings are not shown on the plan.
- Beams are not on the plan. The model adds drop beams (soffit 2.4 m) where the living room opens to the dining area and to the lobby, only so the openings look right.
- Roof slab is drawn 150 mm thick with a 0.14 m overhang as a visual assumption.
- The stair headroom box above the roof and the terrace door are assumed from the exterior render.
- Wall types are assumed: 230 mm external and main internal walls, 115 mm partitions around the toilets and pooja room.
- The verandah roof is assumed to be a slab carried by the two drawn columns.

## Dimensions to confirm on site drawings
| Item | Value used | Source |
|---|---|---|
| Overall size | 32'3" x 35'3" (9.83 x 10.74 m) | written on plan |
| Scale error | under 0.5%, about 11 mm per wall face | 1 px of tracing |
| Ceiling height | 3.0 m living and verandah, 2.7 m elsewhere | assumed |
| Door head | 2.1 m, main door 2.25 m | assumed |
| Window sills | 0.9 m; W4 kitchen 1.02 m (S.L. 40" written); ventilators 1.75 m | W4 written, rest assumed |
| Plinth height | 0.6 m (4 verandah steps) | assumed from step count |
| Stair | 18 risers of 175 mm, treads 266 mm (10.5" written), width 1.07 m (3'6" written) | drawn tread count |
| Door widths | D1 1.21 m, D2 about 1.05 m, D3 0.82 m | measured off the plan |

## Points an architect should look at
1. **Stair riser count.** The plan note reads "16c" but 18 risers are drawn (6 + 2 winders + 10). With 3.15 m floor to floor, 16 risers would be 197 mm each, which is steep. Confirm the count and the floor-to-floor height.
2. **Winders at the turn.** The landing is split into two winder treads. Many codes prefer a flat quarter landing; check local rules and comfort.
3. **Headroom under the upper flight.** The dining table sits under it as drawn. Clear height falls to about 1.9 m at the south end of the table and lower beyond. Confirm that the stair soffit is acceptable above the dining seats.
4. **Headroom on the lower flight.** With a 3.0 m slab the clearance at the turn is about 1.95 m. Confirm against the required 2.0 to 2.1 m.
5. **Bedroom north window W2.** It sits under the high end of the external stair, so it gets very little daylight and no view. Consider moving it or relying on W1.
6. **Hob under window W4.** The plan shows the hob and sink under the east window, so a wall chimney hood cannot be fitted there. Decide on a ceiling hood, or swap the hob to the north counter.
7. **Main door swing.** The 1.21 m leaf opens onto the TV wall. The TV unit was shortened so the leaf clears it; confirm the swing or use a door stop.
8. **Common toilet door D3** is about 0.82 m wide and opens inward over the washing area. Check the clear opening and the swing against the Indian pan.
9. **Lobby** has no window; it borrows light from the living room.
10. **Wash area walls (CB1)** are drawn as single lines. They are modelled 115 mm thick and open to the sky, 1.5 m high except the east end wall, raised to 2.4 m so the parked D2 leaf sits against a wall. Confirm height, roofing and drainage.
11. **External north stair.** Modelled as a simple straight flight to the terrace. Its landing, railing and structure are not detailed on the plan.
12. **Wet areas.** Floor drops, slopes, waterproofing and plumbing shafts are not shown and are not modelled.
13. **Electrical and lighting.** Light positions in the tour are a design proposal, not an electrical layout.
14. **Orientation.** North is taken as up, as the compass on the plan shows. Sun direction in the tour is a morning sun from the south-east chosen to show the rooms well; it is not a daylight study.

## What the tour does not include
- Upper floor, terrace and the lower-level parking visible in the exterior render.
- Neighbouring plots, the true road layout and real landscaping: the site is a plot with a compound wall, a road, lawns and procedural trees (see "Site" below).
- Exterior elevation finishes other than a simple match to the render (white walls, stone cladding by the verandah).

## Decisions on known limits (after critic round 2)
- **South-west dining seat (about 1.9 m headroom under the stair).** Resolved by removing that chair; the north-east chair was also removed to keep the walk from the living room clear. The table now seats four. Point 3 above still applies to the remaining west seats and the table edge.
- **North kitchen counter.** Accepted as a single 0.58 m unit. A full-length run closes the 0.5 m walking route between the counter corner and the dining chairs, which the navigation test catches. An architect should decide whether to shift the dining set or shorten the run.
- **Clear width.** Every room is reachable at 0.7 m clear width (the viewer collider is 0.6 m). Common toilet needs 0.7 m, not 0.75 m: its door is 0.825 m wide and the open leaf takes some of that.
- **Kitchen hood.** Kept partly over window W4 because the hob is under that window on the plan (point 6 above).
- **Lobby basin.** Cut to a 0.66 x 0.40 m wall-hung vanity set 0.18 m clear of the common-toilet door jamb. The larger vanity left no 0.6 m route through D3 in the viewer's own collision grid (`tools/audit_nav.mjs`).

## Final walkability check
`node tools/audit_nav.mjs` uses the viewer's own `Nav` code: every room has no cut-off floor, every open door is reachable from both sides, and the stair foot and verandah step top are reachable. `tools/check_paths.py` passes at 0.68 m clear width.

## Phase 2 decisions (owner, 2026-11-30)
- **D1 Basement block:** the owner confirmed it is the **rainwater storage tank**, not a bedroom (the drawing labels it both).
- **D2-D5:** the defaults in `docs/phase2-plan.md` stand: basement floor -2.85 m; basement north-west corner under the ground-floor north-west corner; road at -2.70 m (2.1 m below the plot) with a 5.6% vehicle ramp; no upper floor (the owner says there is no room on the terrace). These levels are assumptions, not on the drawings. Confirm with the architect.
- **Kitchen fridge:** the plan draws an L counter and no fridge. The fridge stands in the north run with its doors facing the room; the corner and east run are one continuous counter.

## Basement (traced from `plan/basement-plan.png`)
- **Levels are assumed, not drawn:** basement floor -2.85 m; road and driveway apron -2.70 m; tank depth 2.0 m; opening head 2.4 m.
- **The tank.** The drawing labels the block between the six columns both "RAINWATER STORAGE TANK" and "BEDROOM 13'3"x16'0"", and the owner confirmed it is the tank. It is modelled as a covered tank sunk below the floor, so cars can drive over it to the bay; the drawing does not say whether it is below or above the floor. The architect should confirm.
- **The stair** (16 risers of 6 3/4") surfaces on a platform in front of the ground-floor north door D2 at -0.107 m, 0.107 m below the door sill. Confirm the sill and the stair-over-stair arrangement with the external stair above it.
- **Vehicle entrance** 3.36 m wide with a six-column row (0.24 m) on its east edge: clear width between the opening's west jamb and that column is 3.1 m. The drawing's ramp lines are only 0.7 m long, so the basement floor can be at most about 0.15 m below the road; confirm the road level.
- The north wall's inner face is not drawn on the basement plan and is inferred from the other walls (0.227 m).
- **Drop beams** (0.24 x 0.40 m) on the column lines are a visual assumption; the basement plan shows none. 2.30 m clear under them.
- **Entrance ramp** is modelled as one 5.6% ramp over the full 2.68 m between the road line and the wall (the drawing shows a 0.7 m trapezoid, which would be 21%).
- **Tank cover** is flush with the floor so cars can drive over it; a vehicle-rated cover and manhole are assumed.

## Exterior and upper floor (chunk 4)
- **There is no room on the terrace (owner correction).** An upper room, a stair up to the terrace and its landing door were first built from the exterior reference render and have been removed. The roof has parapets, the terrace over the verandah has a glass balustrade, and the stair-head enclosure of the kitchen stair carries the water tank; nothing on the roof is walkable.
- **The basement stair** is the only stair on the north side: it climbs from the basement hall and arrives at door D2 of the living room beside the pooja room. It is enclosed by a plain roofed stairwell block north of the house (flat roof at the house's roof level, no windows); there is no stair above it.
- **Window frames** are timber brown on every window except the ventilators, matching the exterior render (they were black).

## Site (chunk 5)
- **Plot and road are assumed.** The drawings show only the near lane of the road (3 m) and the plot boundary at the ramp's top (y = -2.68 m). The plot is taken as x -4.5..17 m, y -2.68..14.15 m; the road is rendered 6.3 m wide at -2.70 m with a kerb and a grass bank across it. Confirm the plot size, boundary walls and road with the architect.
- **Compound wall.** A 0.23 m white retaining wall runs along the road (top 0.3 m above the forecourt) with the 3.4 m vehicle opening, a sliding gate parked open against its east side, and 1.2 m side and rear walls. Heights are judged from the reference render.
- **Trees, shrubs and pots are decoration.** Procedural low-poly trees (broadleaf, cypress, coconut palm, one rust-coloured) fill a ring round the plot and a treeline across the road; none is on the drawings, and none is collidable. Potted topiary along the forecourt edge, two big-leaf plants by the verandah steps and a planter bed against the road wall copy the reference.
- **Not modelled:** cars on the forecourt or road (the reference shows them), a willow, hills, neighbouring houses, a footpath.

## Walking outside and into the basement (chunks 6 and 7)
- **Door D2 is shown open.** The plan draws the living room's north door (D2) closed. The tour shows its leaf swung into the living alcove (hinge on the west jamb) so the basement stair can be reached on foot. Confirm D2 opens that way.
- **How the levels connect.** The walker goes from the living room through D2 onto the stair platform (0.107 m below the door sill, treated as one level change), down the stair into the hall, and out up the vehicle ramp onto the road. The forecourt (a walled plot 2.1 m above the road) does not connect to the road on foot: its only exit is the house. At the door the walker jumps about 0.7 m through the wall (a portal, not a continuous walk).
- **Heights are ramps.** The verandah steps and the basement stair are walked as smooth ramps, like the internal stair; the steps have walled sides.
- **Obstacles outside:** the plot walls, the parked car, planters, pots, the gate leaf and the entrance pit block the walker; trees outside the walls do not.
- **Outside view:** an orbit camera (button with the house icon) around the house, 8-35 m, never below the ground; leaving it puts the walker back where it was. Its position is in the share link.
- **Auto tour (Tour button, the triangle):** about 30 s from the main door through the rooms in the order of `plan.json` `views` (living, pooja, lobby, bedroom, common toilet, toilet, master bedroom, kitchen, verandah, wash), the room name in a bar at the bottom. Any tap, key press or mouse wheel stops it where it stands. The route is 62 m long because the order doubles back (toilet through the master bedroom, verandah and wash at the end), so the camera cruises at about 2.9 m/s and comes to a stop for a moment in each room; `TOUR.seconds` in `viewer/src/tour.js` makes it slower (45 s is about 1.7 m/s). Check the pace on the phone. `tools/audit_nav.mjs` checks every centimetre of the path against the 0.68 m rule.

## Build notes for the packed viewer (chunk 8)
- Trees and plants (`flora`) and the far land and road (`land`) carry no lightmap: the lightmap texels (about 10 cm over the whole site) are too coarse for 0.3 m shrubs. Flora is shaded by vertex colours and land is one flat brightness per time of day, so the shadows of the house and trees do not fall on the lawn beyond the plot or on the road. The plot itself (pavers, lawn, walls, steps) is baked at 2048 px.
- The basement has its own 2048 px lightmap group (`bsmt`). The packed payload is 14.5 MB (budget 30 MB).
- `tools/pack_assets.mjs` no longer merges materials: the glTF carries only colour and roughness, so textured materials with equal values were merged into one and showed the wrong texture.
