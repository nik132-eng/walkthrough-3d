# Project State

Current milestone: M2 (intake, rule checks, cheaper critic) on branch `m2-intake-rules`, PR open. M0 merged (PR #2).

## Done
- Phase 1 and 2 baseline live at https://walkthrough-3d.vercel.app (10 rooms, basement, exterior, site, orbit view), deployed by hand with the Vercel CLI.
- M0 merged: `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `STATE.md`, CI (`.github/workflows/ci.yml`), CI WebGL support in `tools/test_viewer.mjs`.
- M2 (this PR):
  - `tools/check_rules.py`: path width 0.68 m, door swing, windows not blocked, furniture inside its room, 0.6 m in front of beds and sofas, no seat under a stair, a light in every room, payload under 30 MB and no LFS pointers. Waivers in `data/rule_waivers.json` (2 baseline items at door D2, not owner-reviewed). Self-test: `tools/test_check_rules.py`.
  - `data/intake.json` + `schemas/intake.schema.json` + `tools/intake.py`: owner facts; `blender/build_scene.py`, `bake.py` and `render_rooms.py` stop until `signedOff` is a date.
  - `tools/critic_pack.py`: one render and one plan crop per room at most 768 px, plus `docs/critic-checklist.md`; `--evening` adds the evening render. Skill `finish-walkthrough` updated (smaller critic model, 2 taste rounds max).

## Next
- Owner: read `data/intake.json`, correct it, set `signedOff` to the date. Until then Blender steps stay blocked.
- M1 (multi-house app with accounts) needs the Neon database and Vercel Blob store from the owner.
- M3 trace editor, M4 furniture templates, M5 movable furniture, M6 auto Tour.

## Open
- Vercel is not building previews from Git (no preview appeared on PR #2). Owner skipped it on 2026-12-02. Needed for the Git-deploy and phone-check parts of M0.
- Nord CE2 Lite check of the live site: not done.
- Rule thresholds (0.6 m front clearance, window blocked when more than 25% of the glass is hidden, plants and low pieces exempt) are the lead's choices, not owner decisions.
