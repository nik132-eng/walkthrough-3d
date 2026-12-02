# Critic checklist (copied into every critic pack as CHECKLIST.md)

You see one render and one plan crop of one room. Answer yes or no, then list at most 5 problems, ranked.

Fixed by the plan, do not argue with these: wall positions, door and window positions and sizes, room size, stair position, fixed items listed in `data/intake.json`. If a render seems to disagree with the plan crop, say so as a question, not a defect.

Rule checks already pass before you see this (`tools/check_rules.py`): walkway width, door swing, windows not blocked, furniture inside the room, clearance in front of beds and sofas, light in every room. Do not report those.

Judge only what a script cannot:
1. Does the room read as the room named (bed in a bedroom, kitchen run in a kitchen)?
2. Scale: any piece visibly too big or too small for the room?
3. Floating, intersecting or clipped pieces, black patches, stretched textures.
4. Lighting: too dark to see, blown out, or a wrong day/evening mood.
5. Anything that would make an owner say "that is not my house" (compare with the plan crop).

Taste notes (colours, style) go in a separate "taste" line. Taste alone never fails a room; after 2 rounds with only taste complaints the owner decides.
