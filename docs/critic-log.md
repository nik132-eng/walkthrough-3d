# Critic log

Every round uses fresh reviewers that have seen none of the work. Each one gets only the renders of
one room, the plan crop for that room and the owner's exterior render. They answer yes or no, list
at most five ranked problems with numeric fixes, and say what already works. Inputs for each round
are kept in `renders/critic/<round>/<room>/`.

## Round 1

| Room | Verdict |
|---|---|
| Living room | yes |
| Master bedroom | yes |
| Bedroom | no |
| Pooja | no |
| Lobby | no |
| Common toilet | no |
| Attached toilet | no |
| Kitchen / dining | no |
| Verandah | no |
| Wash area | no |

### Living room: yes
- Problems raised: outside view is a white void; everything is the same beige; TV small and high; plant and pouf in the walking route; lamp overlaps the art, art off-centre, curtain rods are two stubs.
- Good: layout follows the plan, sofa and table spacing, slatted TV wall, cushions and plants.
- Fixes made: sky gradient and lawn outside; rug field darkened about 25%; wall behind the long sofa painted greige; TV widened to 1.22 m with its centre at 1.12 m; plant moved into the corner by the console; pouf moved beside the coffee table out of the entry route; art centred and resized; one continuous curtain rod; ceiling fan added.

### Master bedroom: yes
- Problems raised: headboard ran into the west window; windows show a grey void; wardrobe barely in frame; no fan or AC; armchair and lamp in front of the south window.
- Good: layout matches the plan, over 1 m of circulation, palette and headboard.
- Fixes made: headboard narrowed from 3.0 m to 1.86 m so it stops before the window; sky backdrop; second camera looking east at the wardrobe; ceiling fan and split AC added; armchair and floor lamp moved 0.3 m north of the window.

### Bedroom: no
- Problems raised: (1) desk chair jammed against the bed foot; (2) camera never shows wardrobe, door or north window, and the north wall is blank; (3) bright strip floating across the window glass; (4) bed tight in the wall width, headboard nearly touching the sill; (5) art oversized and high, hot spot on the north wall.
- Good: bed under W1 as on the plan, bed and rug scale, palette.
- Fixes made: desk and chair moved 0.58 m east and the chair tucked 0.15 m under the desk, leaving 0.6 m at the bed foot; camera pulled back and widened; art added on the north wall; headboard glow moved down to 0.85 m and cut to about a quarter of its strength; headboard lowered to 0.80 m (sill is 0.90 m); south-wall art resized and re-centred over the desk; fan and AC added.

### Pooja: no
- Problems raised: (1) mat pushed to the entry; (2) wall shelf juts into a 1.5 m wide room; (3) mandir too narrow, lamps in front of its doors; (4) backlit panel overexposed, reads as a second window; (5) cream on cream, heavy black window frame.
- Good: mandir on the east wall on the room axis, wood, brass and marble palette.
- Fixes made: mat centred 1.35 m from the east wall at 0.76 x 1.2 m; shelf removed; mandir widened to 1.19 m with three stepped tiers; lamps moved into the gaps beside the unit; backlight halved, warmed and given a solid walnut niche behind the idol; floor darkened about 15%; window frame changed to walnut; bell lowered to 1.95 m in front of the idol.

### Lobby: no
- Problems raised: (1) the basin alcove is not in the picture; (2) black cubes at the top corners of door frames; (3) common toilet shows no door leaf and looks straight at a bucket; (4) bedroom door leaf seems to float; (5) rug and plant cut off, lighting flat.
- Good: warm palette, framed art as a focal point, door positions match the plan.
- Fixes made: camera reframed onto the alcove with a longer lens; door-frame jambs now stop under the head (the cubes were two overlapping pieces); common toilet door set about 75 degrees open so the leaf is visible and the room stays enterable; bucket moved out of the sightline; door leaves start 4 mm above the floor; runner narrowed to 0.6 m.

### Common toilet: no
- Problems raised: (1) camera half behind the door; (2) the drawn division between pan zone and bathing zone is missing; (3) pan plinth oversized, no health faucet; (4) dim, flat light; (5) monotone finishes, a white slab on the door.
- Good: Indian pan at the west end, wall shower, bucket and mug, full-height tiling.
- Fixes made: camera moved past the door swing; 60 mm kerb added on the drawn line 0.95 m from the west wall; plinth cut to about 0.62 x 0.73 m with a health faucet beside it; two downlights instead of one; floor tile darkened about 25%; darker feature tile on the shower wall; floor drain; towel rail moved to the north wall.

### Attached toilet: no
- Problems raised: (1) layout looked unlike the plan; (2) WC boxed in by the glass screen; (3) WC undersized; (4) no door leaf or threshold visible; (5) flat beige finishes.
- Good: walnut vanity, brass tap, lit mirror, louvred ventilator.
- Fixes made: glass screen removed; shower mixer centred on the north wall; WC enlarged to 0.39 x 0.68 m with a 0.42 m seat, 0.45 m from the west wall; stone threshold strips at both toilet doors; feature tile on the shower wall; floor drain, paper holder and a second downlight over the shower end.

### Kitchen / dining: no
- Problems raised: (1) black stair stringer overshoots at both ends; (2) balusters about 1 m apart, no wall rail; (3) table and pendants under the low end of the flight; (4) hob jammed against the fridge, 0.4 m from the sink, no chimney, north counter only a stub; (5) washed-out palette.
- Good: layout matches the plan, oak treads, copper pendants, bright even daylight.
- Fixes made: stringer removed; balusters every 110 mm with the rail at 0.93 m, plus a wall-side handrail; dining set and pendants moved 0.2 m east so the pendants clear the stair by 0.39 m; hob now 0.39 m from the fridge and 0.65 m from the sink; ceiling-hung hood added; base cabinets darkened and a terracotta backsplash added.
- Not done, with reason: the north counter stays a single 0.58 m unit. A full-length run closes the walking route between the counter corner and the dining chairs (0.5 m), which the navigation test caught. The south-west dining seat still has about 1.9 m of headroom; moving the set further east blocks the same route. Both are flagged in `human-check.md`.

### Verandah: no
- Problems raised: (1) white sky, paving seems to continue at porch level; (2) swing almost touching the wall across window W3; (3) side table in the swing arc; (4) plain bulky column and stone over the whole wall, unlike the owner's render; (5) entry not readable, steps and second column out of frame.
- Good: swing, planters, sconce and doormat feel lived-in and Indian.
- Fixes made: sky gradient and lawn beyond the porch; swing moved 0.66 m off the wall and 0.93 m south of the door jamb; table moved to the swing's north end; columns clad in terracotta-toned wood as on the owner's render; stone limited to the 0.67 m strip between door and window, rest off-white; second camera from the south end showing door, steps and both columns.

### Wash area: no
- Problems raised: (1) everything but the floor is blank white; (2) boundary wall looks as tall as the house; (3) counter too deep and long; (4) drying rack in the door swing; (5) a box clips the frame, blue block unreadable.
- Good: layout matches the plan, terracotta floor, sink on the outer wall.
- Fixes made: 1.2 m tiled dado and warm beige paint above; yard walls lowered from 1.8 m to 1.5 m; wash platform kept at 0.42 m deep and 1.52 m long with a light stone top; rack moved 0.9 m clear of the door leaf; blue block removed; camera moved to the door end.

## Round 2

Fresh reviewers again, one per room, same inputs as round 1 (renders in `renders/critic/r2/<room>/`, plan crop, exterior render). Each also reported any corner a visitor could not reach. Findings below are the critics' claims and are not yet checked against `data/plan.json`; critics saw one to three views per room, and some of their plan readings may be wrong. Nothing has been fixed yet.

| Room | Verdict |
|---|---|
| Living room | yes |
| Master bedroom | yes |
| Pooja | yes |
| Bedroom | no |
| Lobby | no |
| Common toilet | no |
| Attached toilet | no |
| Kitchen / dining | no |
| Verandah | no |
| Wash area | no |

### Living room: yes
- Raised: Pooja interior behind its door reads as a white void; sofa reads as two pieces, not one L; plant and pedestal within 0.4 m of the left door jamb; coffee table to sofa gap under 0.45 m; TV unit tight against the Pooja door, leaving under 0.6 m to pass if not pulled back about 0.25 m.
- Walkability: south-east inner sofa corner is tight.

### Master bedroom: yes
- Raised: exterior seen through the windows is a blob and a grey band; armchair about 0.2 m from the wardrobe doors; 1.8 m dresser near D2; random floor plank widths; AC stacked on the curtain rod.
- Walkability: armchair by the wardrobe is the one tight spot (move 0.9 m clear); keep 0.7 m between bed foot, bench and south wall.

### Pooja: yes
- Raised: window blown out and blank; mandir may be wide; mat cropped at the frame edge; flat surfaces. Door end of the room not seen.

### Bedroom: no
- Raised: desk, chair and monitor crowd the south side of the bed near D2; chair in the bed-foot walkway; monitor reads as clipped geometry; east window and curtain size may not match W2; backdrop outside the bed window is a blob.
- Walkability: south side of the bed is the pinch point. D2 and the north-east wardrobe corner were not visible; needs a second camera.

### Lobby: no
- Raised: only one close view; the basin alcove is not shown; right-hand door panel looks oversized; no threshold strip between tile and timber; lobby reads as a back passage.
- Walkability: keep at least 0.8 m clear at the right-hand door leaf; D3 swing clear of the basin.

### Common toilet: no
- Raised: shower rose and riser too big and close; pan reads as a flat slab; black bar across the floor in front of the pan; bucket in the walking line; mismatched wall tile and a flat door slab.
- Walkability: about 0.6 m strip between bucket and south wall; shower pipe and bucket could catch a 0.3 m collider.

### Attached toilet: no
- Raised: critic reports an opening to the bedroom with no door leaf; fixtures do not match its reading of the plan; window on a different wall; one render only; oversized wall tile.
- Walkability: if the opening is real a visitor could walk through the vanity wall. To verify against `plan.json` before acting.

### Kitchen / dining: no
- Raised: chairs only about 0.3 to 0.4 m from the stair rail (critic could not judge exactly); hood covers about 30% of the window; green cone outside the window; stair view looks unfinished; D2 position doubted.
- Walkability: dining chair to stair rail strip too narrow; table end to counter about 1.0 m; a 0.6 m dead pocket by the fridge.

### Verandah: no (close)
- Raised: ground and sky placeholder-grade; swing seat oversized, no visible anchor; steps crude; columns possibly oversized; trees and planters toy-like.
- Walkability: about 1.0 m free floor between door and open side; step opening not seen; far corner behind the swing under 0.6 m.

### Wash area: no
- Raised: door D2 not visible, brown slab unclear; rack and counter squeeze the lane to about 0.6 m; stray folded board; W2 size and position; blown-out wall and green blobs outside.
- Walkability: lane narrows to about 0.6 m where rack and counter overlap; keep 0.8 m clear along the run; dead pocket behind the board.

## Round 3

Fresh critic per room for the seven round-2 failures, each given exact file names (`renders/critic/r3/<room>/render_<view>_day.jpg`, `plan_crop.png`, `plan/exterior-reference.webp`). Every claim was checked against `data/plan.json` and `tools/design_src.py` before acting.

| Room | Verdict |
|---|---|
| Lobby | yes |
| Bedroom | yes (just) |
| Common toilet | no (close) |
| Attached toilet | no |
| Kitchen / dining | no |
| Verandah | no (close) |
| Wash area | no |

### Lobby: yes
- Raised: D3 has no leaf; vanity wider than the plan's small basin; no threshold; runner strip at the living junction; art too big.
- Checked: D3 is the common-toilet door (`d_ct`), drawn open with its leaf inside the toilet, so it is not seen from the lobby. Vessel basin rebuilt as an open bowl (shared vanity model, see attached toilet).

### Bedroom: yes
- Raised: W1 narrower than drawn, W2 glass dark, wardrobe wide, east pier missing, floor plank direction. All cosmetic; left as is.

### Common toilet: no
- Raised: pan reads as a shower tray; pan turned 90 degrees from the plan; north wall tile differs; no drain; door leaf fills the frame.
- Checked: plan crop shows the pan's long axis north-south with footrests east and west: true. North wall used a deliberate feature tile: true, reads as an error. Drain `ct_drain` exists (out of frame): rejected.
- Fixes: squat pan remodelled as a long narrow orissa pan with an outlet and footrests either side of its long axis; one wall tile all round; camera moved 0.3 m into the room.

### Attached toilet: no
- Raised: door on the wrong (east) wall; WC and basin not on the plan's wall; basin reads as a closed box; shower position; no threshold drop.
- Checked: `d_t` is in the south wall at the east end (x 1.84-2.67 m, y 6.63 m) with the leaf folded against the east wall, exactly as the plan draws it; WC and vanity are on the south wall; shower is on the north wall at x 1.3-1.6 m. Door, fixture and shower claims rejected.
- Fix: vessel basin rebuilt as an open bowl (base, four thin walls, steel waste).

### Kitchen / dining: no
- Raised: upper stair flight reads as floating blocks with black notches; stair underside over the table; pendant cords through the flight; table position; pier width.
- Checked: upper flight was separate stepped boxes with no soffit: true. Critic counted six chairs; there are four (two removed in round 2). Pendants sit at x 6.67-6.91 m, east of the flight (x 5.33-6.40 m): rejected. Headroom at the remaining west chairs is over 2.2 m.
- Fix: continuous 0.2 m sloped waist slab under the upper flight; step blocks trimmed to sit on it.

### Verandah: no
- Raised: steps read as flat tiles; a timber half-wall not on the plan; side table in the swing's path; pillar size; lamp size.
- Checked: steps are 4 treads of 0.12 m down to the lawn at -0.6 m but had no edge contrast: true. The half-wall is the plan's 0.9 m parapet on the east side (`verandah.parapets` in plan.json): rejected. Side table is 0.15 m past the swing's north end, not in front of it: rejected. Columns are 0.46 x 0.23 m as traced: rejected. Lamp is 0.25 m tall in source: rejected.
- Fix: dark 50 mm nosing on the verandah edge and every tread edge.

### Wash area: no
- Raised: lane too narrow; rack blocks D2; D2 leaf blocks the lane; platform differs between views; no drain.
- Checked: platform is 0.35 m deep, leaving 0.86 m clear; rack left 0.94 m; the D2 leaf stands at the lane's east end and closes only the last 0.1 m; path check reaches the wash area at 0.68 m. Narrow-lane and leaf claims rejected. Rack sat right beside D2 and its board read as clutter: true.
- Fixes: drying rack removed; floor drain added in front of the platform.

## Round 4

Fresh critics for the five round-3 failures. Prompts now state facts already verified against `data/plan.json` (door positions, measured clearances) so critics do not re-raise round-3 misreadings; every new claim was checked again.

| Room | Verdict |
|---|---|
| Verandah | yes |
| Kitchen / dining | yes (just) |
| Common toilet | no |
| Attached toilet | no |
| Wash area | no |

### Verandah: yes
- Raised: east parapet timber while the others are plaster; parapet end has no coping; steps could contrast more; swing near W3; SW column. Finish-level; left as is.

### Kitchen / dining: yes
- Raised: pendant height; backsplash extent; soffit piece near the stair opening; pier end; W2 size. Finish-level; left as is. Its "under 0.6 m between table and stair rail" is contradicted by `tools/audit_nav.mjs` (kitchen has no isolated floor).

### Common toilet: no
- Raised: pan still a flat slab; trap hole at the wrong end; two-tier platform; camera tilted down; towel rail arm.
- Checked against the plan crop: trap is drawn at the south end: true. Plan shows a single platform edge at 0.93 m while the model had the pan's own plinth plus a kerb: true.
- Fixes: pan rebuilt with a raised rim, recessed bowl, trap at the south end and ribbed footrests; pan plinth removed and the kerb made a single 0.10 m platform from the west wall to the 0.93 m line; camera target raised to cut the tilt.

### Attached toilet: no
- Raised: towel rail behind the open leaf; no shower rose; no ledge behind the WC; WC position; ventilator glass.
- Checked: rail ended 0.035 m from the leaf: true. Plan draws a 0.91 x 0.11 m ledge behind the WC: true. Shower rose exists at 2.1 m, above the frame: rejected. WC centre 0.45 m and basin centre 1.27 m from the west wall match the plan: rejected.
- Fixes: rail shortened to 0.45 m and moved 0.07 m north; tiled ledge added and WC moved 0.11 m north.

### Wash area: no
- Raised: the parked D2 leaf stands above the 1.5 m yard wall and reads as a free-standing door; no clothes drying; no machine services; platform top reads as timber; backdrop style.
- Fixes: east yard wall raised to 2.4 m behind the leaf; drying rack cantilevered from the house wall at 2.1 m (clothes end at 1.75 m, above eye height); platform top changed to dark stone. Services and backdrop left as is.

## Round 5

| Room | Verdict |
|---|---|
| Wash area | yes |
| Attached toilet | yes (narrowly) |
| Common toilet | no |

### Wash area: yes
- Raised: clothes read as boards; D2 opening reads as a slit; gooseneck tap; machine plinth and hoses; stone height. Polish; left as is.

### Attached toilet: yes
- Raised: health faucet not visible; plan draws a wall-hung basin rather than a vanity; cistern in front of the ledge; exhaust fan; threshold drop. Polish; left as is.

### Common toilet: no
- Raised: pan still reads as a flat tray (bowl only 0.02 m deep); towel reads stiff; towel rail beside the shower; no light or fan seen; no mug.
- Checked: the solid 0.10 m platform box filled the space under the pan, so the bowl could not sink: true. Rail was 0.1 m from the shower mixer: true. Ceiling light exists above the frame: rejected.
- Fixes: platform rebuilt as four strips framing the pan; pan deck with a bowl sunk 0.07 m, raised lip, trap at the south end, ribbed footrests; towel rail moved to the south wall clear of the door leaf.

## Round 6

| Room | Verdict |
|---|---|
| Common toilet | yes |

- Raised: towel drape; pan contact shadow; flat lighting; no mug; platform riser same tile as floor. Polish; left as is.
- Walkability question (can a visitor reach the pan zone over the 0.10 m platform): the platform is not a collider in the viewer, and `tools/audit_nav.mjs` passes.

All ten rooms now have a yes: living, master bedroom, pooja (round 2); lobby, bedroom (round 3); verandah, kitchen/dining (round 4); wash, attached toilet (round 5); common toilet (round 6).

## Whole-home pass

One fresh critic saw the full floor plan, the exterior reference and one fresh render per room (`renders/critic/whole/`, the same images as `renders/contact-sheet.png`), reviewing the route verandah -> living -> pooja -> lobby -> bedroom -> master bedroom -> attached toilet -> common toilet -> kitchen/dining -> wash.

**Verdict: yes.** One palette and joinery language throughout, logical floor zoning, neighbouring rooms visible through doorways, fixtures and positions matching the plan.

- Raised: pooja window has a brown timber frame while the other windows are thin black aluminium (true; finish-level, left as is); front lacks stone cladding beside D1 (rejected: `verandah_b` shows the stone pier); steps look too low (rejected: 4 risers down a 0.6 m plinth, as asked); common-toilet doorway may have no leaf (rejected: `d_ct` is open with its leaf against the south wall, visible in the common-toilet render).

## Phase 2, chunk 1: kitchen fridge

Owner complaint: the fridge was not properly placed. Verified: the fridge stood in the north-east corner with its doors facing south, and its front (y 872 px) met the north end of the east counter, so the doors faced the counter end and could not open.

### Round 7 (fridge moved, no side panel): no
- Raised: bare wall above the fridge; fridge 0.16 m deeper than the counter with its side showing; stainless against beige; hinge-side gap under 0.05 m; no landing counter between fridge and hob.
- Checked: bare wall above the fridge and the depth mismatch: true. Hinge-side gap under 0.05 m: rejected, the pier face is at x 7.77 m and the fridge starts at 8.27 m, a 0.50 m gap. Landing counter: rejected, there is 1.15 m of worktop between the fridge zone and the hob and 0.65 m between hob and sink.
- Fixes: fridge depth 0.76 to 0.65 m; loft cabinet over it, top level with the wall cabinets (2.2 m); oak side panel on its exposed west face; corner joined to the east run as one counter.
- A first attempt slid the fridge against the pier to remove the 0.5 m gap. `check_paths.py` then reported the wash area unreachable at 0.68 m and `audit_nav.mjs` failed (kitchen free floor fell from 4.1 to 0.8 m2): that 0.5 m strip is part of the walk-in route from the living room, between the dining chairs and the fridge. Reverted; the fridge stays at px x >= 955, noted in `design_src.py`.

### Round 8 (loft, side panel, 0.65 m depth): yes
- Raised (minor, left as is): loft door has no handle; fridge flush with the side panel; panel is a blank plane in the dining view; light strip stops short.

## Phase 2, chunk 3: basement

Built from `plan.json["basement"]`: floor slab, 0.227 m walls, ground-floor slab soffit, six columns with drop beams, entrance opening with lintel and shutter drum, stair with sloped roof, ramp and retaining walls, tank cover, bay lines, car, distribution board, 14 batten tubes and stair downlights. Four cameras: `basement` (from the driveway), `basement_b` (from the stair foot), `basement_c` (from the south-east corner), `bstair`.

Ground floor unchanged: the kitchen render before and after differs only by scattered edge noise (no structural patches in the difference map), and `check_paths` (0.68 m) and `audit_nav.mjs` still pass.

### Round 9: yes (with defects)
- Raised: ramp slope unverified; stair top may not meet the ground floor; diagonal seam and a dark slot in the stair render; west jamb of the opening is a thin fin and the facade has no flanking parapets; manhole proud of the floor.
- Checked: ramp: the critic misread a 0.7 m drop (the drop is 0.15 m) but the slope was real, 0.15 m over the drawn 0.71 m = 21%. Fixed: the ramp now runs the whole 2.68 m from the road line (5.6%, asserted in `tools/check_basement.py`). Stair top: platform is 0.107 m below the door sill by design (16 x 6 3/4 in from a floor at -2.85 m), recorded in `human-check.md`: left. Seam and slot: first judged a shading edge and left alone; **that was wrong**: in chunk 4 the seam turned out to be coincident faces (the stair roof slab and the wall shared a plane), which Cycles shades black or seamed. Fixed there; the dark slot is the shadowed step where the stair roof meets the taller platform ceiling, left. Thin jamb: true, the traced stair-block wall is 0.13 m; the 0.23 m retaining wall now runs the whole ramp side. Parapets belong to chunk 5. Manhole: true (5 cm proud); the tank cover and manhole are now flush (6 mm and 12 mm).
- Also taken from the critic: drop beams 0.45 to 0.40 m deep, so 2.30 m clear.
- Drivability measured, not estimated: opening 3.36 m wide; 3.12 m from its west jamb to the east column; 4.03 m between the column rows; car bay inside that corridor; 2.25 m headroom under the beams before the change, 2.30 m after.

### Found on the way
- The black rectangles north and south of the plot (outside the boundary wall) already exist in the phase 1 scene and show from high or exterior views. Not caused by the basement; added to chunk 5.

## Phase 2, chunk 4: exterior and upper floor

Built in `blender/shell.py` (`build_upper`, the sloped stair wall in `build_site`): roof parapets and railing sections (railings on the south wing as in the reference), the terrace over the verandah with parapet plus glass balustrade, the set-back upper room with chajja, grey tile panel and door, the stair landing railing, a chajja over the north window, the water tank on the stair-head room, a stone pier with wall light beside the verandah, timber-clad porch columns, dark verandah steps. The external stair is now a solid sloped wall with three slit windows. Four exterior cameras: `ext_ne` (the reference viewpoint), `ext_e`, `ext_n`, `ext_aerial`. The upper floor has no plan: it is a visual-only mass placed by judgement from the reference.

### Round 10: no
- Raised: verandah pillars thin and no porch depth; upper room too small and too far back; stair wall thin and pale with small slits; stone pier pale, door and wall detail missing; uniformly white; black rectangles at the slab ends.
- Checked: the porch depth (2.44 m) and column size (0.46 x 0.23 m) come from the plan, so the critic's metre values were rejected; but the columns' front faces rendered white plaster instead of timber (true, fixed), the stone material was pale (true, darkened), the slits were 0.22 x 1.6 m (enlarged to 0.30 x 2.0 with dark frames), the upper room was moderately enlarged, and a wall light was added to the pier. The landing railing the critic missed already existed. Interiors seen through windows and the open door are intended (the plan draws D1 open). The black rectangles were real: see below.

### Bug class found: coincident faces render black
Two faces in the same plane facing the same way make Cycles shade the surface black (shadow rays hit the duplicate). It was behind: the black ground bands north of the plot (a redundant lawn strip inside the north grass band, present since phase 1), a black diagonal band along the stair wall, the black rectangles at the fascia ends (front and side parapet boxes overlapping at the corners), and the diagonal "seam" the chunk 3 critic reported in the basement stair (which I wrongly dismissed as shading). Fix: pieces abut, never overlap; inset by 1 mm where two meshes must meet. `tools/check_coplanar.py` finds partial overlaps (point-in-polygon sampling) and gates the build: 0 pairs in walls, site, floors, glass; 41 small furniture-detail pairs from phase 1 pieces are reported only.

### Rounds 11 and 12: no, no (closing in on style)
- Round 11 raised: window sizes, a 2 m wide stair block, columns without slats, rubble stone, landing door and balcony. Checked against the plan: window sizes and the 0.91 m stair width are fixed by the architect's drawing (rejected); the landing railing the critic called missing exists; slats, a rubble texture and a landing door were genuinely missing and were added (procedural Voronoi rubble texture in `blender/textures.py`, grooves every 0.15 m on all column faces, the upper room extended to the landing with a door and window on its north face). Adding the larger room created two new coincident faces (the room's east face and the parapet below); `tools/check_coplanar.py` caught them and the room moved in 2 cm.
- Round 12 (prompt now listed the fixed constraints) raised: grey-render fascia and a thicker balcony slab; overall tone (warm grey render, grey cladding strips); brown window frames with projecting sills; a projecting balcony at the stair landing. Taken: brown timber window frames on all windows except ventilators (matches the reference and unifies the interiors), a grey coping along the stair wall's sloped top. Not taken: re-tinting the render and adding fascia and cladding strips (taste, to be judged by the owner), larger windows (fixed by the plan), a projecting landing balcony (the landing is the platform roof with its railing).
- **Chunk 4 critic bar not met**: three "no" verdicts. The rounds moved from massing and broken geometry (round 10) to colour, trim and slab thickness (round 12). The model matches the reference's massing and its main elements; the open differences are tone and trim. Owner decision: accept the exterior as is, or name the elements to change.

### Open exterior differences from the reference (for the owner)
Warm-grey render instead of near-white; grey fascia block on the balcony front and a thicker balcony slab; grey cladding strips; projecting sills; the single-storey south wing with the wood-clad door (not in the plan); real sky, trees, planters and road (chunk 5).

## Phase 2, chunk 5: site, landscape and trees

Built in `blender/shell.py` (`build_site`) and the new `blender/trees.py`: the road at -2.70 m (6.3 m asphalt, kerb along the retaining wall, dashed centre line, kerb and a grass bank on the far side), the 0.23 m retaining wall along the road with the 3.4 m vehicle opening, a sliding gate parked open, 0.6 m side and rear compound walls, grey interlocking pavers over the whole plot, lawn strips, procedural trees (broadleaf, cypress, coconut palm, one rust-coloured) in a near ring and two treeline rows, potted topiary, big-leaf pots, a planter against the road wall, a flower bed, one car on the forecourt (the basement `car` model), and a deeper blue camera sky with soft clouds (`blender/lighting.py`, camera rays only: light rays unchanged). The old blob trees and the 4.5 m boundary wall in the middle of the road were removed. Trees are solid low-poly shapes, not alpha-tested leaf cards (the viewer has no alpha path and the shapes bake with the site lightmap). `site` is 47.9k triangles (budget 60k). `tools/check_coplanar.py` passes (0 pairs in site).

### Round 13: no
Raised: flat saturated lawn and empty fields, house hidden by the long wall in the main view, flat pale sky, repetitive evenly spaced trees, floating orange tree, trees on the roofs, beige paving, tiny pots, no car, straight road without kerb. Taken: sky and tree colours deepened, lawn lightened, two tree rows with a gap south of the house, orange tree moved across the road, paving grey, pots enlarged, a car, kerb, dark road, flower bed, palm moved to the foreground corner, ext_ne camera raised. Not taken: a curved road, birds, a flowering planter on the road itself.

### Round 14: no
Raised: trees on the roofline, orange tree still a blob, car unreadable behind the 1.2 m wall (true: it showed as a dark wedge; side walls lowered to 0.6 m), no kerb (added), pale road (darkened), empty foreground (flower bed), a big tree filling the aerial view (removed), tree rows behind the house (cleared south of it). Not taken: a curved road and the road level (fixed by the plan).

### Round 15: no (no black or missing patches seen)
Raised: road reads slate-blue and long and straight with a centre line; the tall retaining wall is the dominant foreground slab; the car cabin is a dark trapezoid half-hidden behind the wall; flower bed is a few blobs on the lawn; a huge flat saturated lawn (the largest difference: the house sits in an open field, the reference is a tight street frontage); trees repeat and the rust tree overlaps a green one; rear trees still read as on the roof from the ground views; sky still pale at the horizon. Checked against the plan and the images: the wall height and straight road follow the drawn road level and near lane (fixed by the plan); the tree/roof overlaps are depth alignment of trees 10+ m behind the house (the reference has the same); the road slate tint is sky reflection on dark asphalt, and the lawn colour and tree layout are taste. Not taken further: three rounds on style, nothing structural left. **Chunk 5 critic bar not met**; owner decision: accept, or name changes (candidates: shrink the lawn with more paving/hedges near the plot, drop the centre line, brighten the car, remove the rust tree, more saturated sky).

## Phase 2, chunk 8: whole-home pass (round 16)
Fresh critic, 10 rooms + 3 basement renders (day, geometry as frozen for the bake, with the exterior from rounds 13-15).
- **No black or missing patches** in any room. Rooms: yes for living, pooja, lobby, bedroom, toilet, ctoilet, verandah, basement_b, bstair; mostly yes for kitchen, wash, basement; no for mbed.
- **Real defect, fixed:** the master-bedroom armchair had a black rectangle on one side. Cause: the armchair/sofa model (`blender/furniture.py: sofa`) had the base and back boxes sharing their side planes with the arms (coplanar same-direction faces). The base and back now sit 4 mm inside the arms; `check_coplanar.py` furniture pairs went 41 to 31 and the mbed render was checked again.
- **Looked at and rejected:** a dark wedge "floating" above the kitchen stair (it is the stairwell shaft recess in the ceiling, drawn in the plan); the wash foreground door leaf and floating panel (camera framing and the drying rack, by design); diagonal floor seams in the basement (the tank-cover expansion joints seen in perspective); ghost fan shadow (soft shadow of the sun through the window); towel hang angle and scalloped wall-wash pools (taste).
- **Taken:** the car's glass is lighter (`car_glass` `#5E7282`), so the cabin no longer reads as a dark slab.
- **Door D2** (living alcove to the basement stair) is now built open, hinge on the west jamb, for the walk-through (see `docs/human-check.md`); the renders above predate it.

## Owner correction after chunk 8 began: no room on the terrace
The owner pointed out that there is no room on the terrace and that the stair coming up from the basement ends at the living room, beside the pooja room (door D2), not at the terrace. I had built the upper room, an external stair up to the terrace, its landing door, window and railing from the exterior reference render. Removed: the upper room, the sloped external stair wall with its slit windows and treads, the landing railing, the three exterior downlights under the room's chajja. Rebuilt: a plain stairwell block (west end wall, north wall and a flat roof at the house's roof level, parapets on its edges) in `blender/shell.py` (`build_mass`, `build_upper`). The earlier exterior critic rounds (10-15) judged the removed elements against the reference render and are superseded; they are kept above for the record. Kept, to be confirmed by the owner: the stair-head enclosure of the kitchen stair (the plan's own stair continues to the roof at 3.15 m) with the water tank on it.
