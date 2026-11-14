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
