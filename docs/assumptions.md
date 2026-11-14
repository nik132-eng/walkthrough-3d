# Assumptions log

One line per decision made without asking.

## Setup
- Blender app install via Homebrew was declined on this machine, so Blender runs as the official `bpy` Python module (5.0.1) inside the project-local `.venv-bpy`. Same engine and Cycles baker, no system install.
- Plan tracing helpers (image analysis, overlay) use a second local venv `.venv` with Pillow, NumPy and SciPy.
- Git identity for this repo is `nik132-eng`; the repo is private.

## Scale
- Scale taken from the written overall dimensions: outer walls span 906 px for 32'3" and 990 px for 35'3", both 28.09 px/ft (92.2 px/m). Likely error under 0.5% (about 1 px per wall face, roughly 11 mm).
- Overlap check: 95.9% of the traced wall outline lies within 3 px (about 33 mm) of plan ink. The yard walls of the wash area are drawn as single lines, so only one face can match.

## Trace decisions
- Tracing scripts live in `tools/` (image analysis, plan.json generation, path check); `blender/` holds only Blender scripts.
- Walls are 230 mm (9 in) where drawn about 21 px thick and 115 mm where drawn about 10 px (toilet partitions, pooja walls).
- Wash area walls marked CB1 are drawn as single lines on the west and south: modelled as 115 mm yard walls 1.8 m high, open to the sky.
- Door D2 on the north wall is kept closed (outer door); main door D1, the wash-area door and all room doors stand open at the swing drawn on the plan.
- Pooja has no door on the plan: modelled as a 0.9 m open archway.
- The line inside the common toilet at about 0.95 m from the west wall is read as a floor kerb, not a wall.
- Ceiling: 3.0 m in the living room and verandah, 2.7 m false ceiling elsewhere, 150 mm roof slab above 3.0 m.
- Door heads 2.1 m (main door 2.25 m); window sills 0.9 m, kitchen W4 sill 1.02 m as written (S.L. 40"), ventilators V1 at 1.75 to 2.25 m.
- Plinth is 0.6 m above ground: the verandah has 4 steps drawn, taken as 4 risers of 150 mm.
- Internal stair: 6 treads + 2 winders + 10 treads as drawn = 18 risers of 175 mm to 3.15 m. The plan note reads "16c"; the drawn tread count was used.
- Stair direction follows the plan arrow: start at the east end near the wash door, turn at the SW corner, finish going north.
- The stair shaft above the roof and the external north stair are modelled simply; the upper floor is not part of this tour.
- North is up on the plan, as the compass shows.

## Architect checks
- Main door leaf (1.21 m) swings onto the wall where the plan shows the TV unit: TV unit moved 0.1 m west and shortened to 1.54 m so the leaf clears it.
- Dining table sits partly under the upper stair flight, as drawn. Soffit height there runs from about 2.8 m down to 1.9 m, so it works seated; the low end is blocked for walking.
- Bedroom north window W2 sits directly under the high end of the external stair, so it gets little daylight. Kept as drawn and flagged in human-check.
- Clear path check (tools/check_paths.py): every room is reachable with 0.8 m clear width except two places kept as drawn: the common toilet door D3 (0.82 m opening) and the 1.2 m deep wash yard beside the wash platform (0.7 m).
- Kitchen base run on the east wall stops 0.15 m short of the plan outline to keep a 0.95 m passage to the wash door and the stair.
- Lobby has no window; it borrows light from the living room.

## Design
- No style note given: warm modern, mid-range finishes. Palette warm white, greige, charcoal, terracotta accent; oak and walnut; brushed brass.
- Fridge is not on the plan: placed in the NE corner of the kitchen. The north counter starts 0.33 m east of where the plan draws it, because the drawn counter left only 0.58 m between its corner and the dining chairs; the gap is now 0.9 m. Triangle fridge, hob, sink is about 4 m.
- Hob and sink stay under window W4 where the plan draws them, so there is no chimney hood.
- Sofa pulled 0.1 m off the kitchen wall and centred on the TV wall; a two-seater sits under window W3 where the plan draws the return.
- Common toilet keeps the Indian pan drawn on the plan; the attached toilet has a wall-hung style WC, basin and a glass shower screen.
- Verandah gets a hanging swing seat and planters; wash area gets a washing machine, stone wash platform and drying rack.
- Ceiling fans (living room and both bedrooms) and split AC units (both bedrooms) added after critic feedback; they are not on the plan.
- A ceiling-hung chimney hood sits over the hob, because the hob is under window W4 and a wall hood cannot be fitted.
- North kitchen counter is a single 0.58 m unit plus the fridge; a full-length run as drawn would close the walking route past the dining chairs.
- Dining set sits 0.2 m east of the plan position so the pendants clear the stair; the south-west seat still has only about 1.9 m of headroom under the flight.
- Wash-yard walls lowered to 1.5 m with a tiled dado; verandah columns are wood clad and the stone cladding is limited to the strip between door and window, following the exterior render.
