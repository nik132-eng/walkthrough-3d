# Remaining work

Master to-do list. Tick items off as they land. Order matters: bake and deploy come last.

## 1. Critic rounds
- [x] Review round 2 renders in `renders/critic/r2/` (done: 3 yes, 7 no)
- [x] Log round 2 verdicts in `docs/critic-log.md`
- [x] Check each round 2 claim against `data/plan.json`, then fix the 7 failing rooms (bedroom, lobby, common toilet, attached toilet, kitchen, verandah, wash) and log the fixes
- [x] Fix round 2 walkability items: kitchen chair-to-stair-rail gap, bedroom south bed side, wash lane under 0.8 m, common toilet bucket and pipe, Pooja door gap by the TV unit, verandah swing
- [x] Repeat rounds until every room gets a yes (round 1: 2 pass, 8 fail; all ten yes after round 6)
- [x] One final whole-home critic pass

## 2. Known limits (fix or accept, see `docs/critic-log.md`)
- [x] North kitchen counter is shorter than drawn (a full run blocks the counter-to-dining route, 0.5 m): accepted
- [x] South-west dining seat has about 1.9 m headroom under the stair: chair removed
- [x] Record the final decision for each in `docs/human-check.md`

## 3. Final light bakes (after geometry is frozen)
- [x] `bake.py unwrap`, then `bake.py bake day` (current day lightmaps predate the round-1 fixes)
- [x] `bake.py bake evening` (not baked yet; the day/evening toggle has nothing to switch to)
- [x] `node tools/pack_assets.mjs`, check payload stays under the 30 MB budget (10.24 MB)
- [x] Commit the regenerated `.ktx2` files (Git LFS)

## 4. Deliverables
- [x] `renders/contact-sheet.png`: one final render per room

## 5. Deploy
- [x] Deploy `viewer/` with the Vercel CLI
- [x] Live test at 390 px width (`node tools/test_viewer.mjs <live url>`)
- [x] Add the live URL to the README (https://walkthrough-3d.vercel.app)

## Housekeeping
- [x] Commit or ignore `renders/critic/r2/` (committed, with r3-r6 and the whole-home pack)

## Phase 2 (plan: `docs/phase2-plan.md`)
- [x] Chunk 1: move the fridge so its doors face the room (kitchen)
- [x] Chunk 2: trace the basement into `data/plan.json`, overlay checked (96.3%, `tools/check_basement.py` passes)
- [x] Chunk 3: build the basement in Blender, basement critic says yes (round 9)
- [ ] Chunk 4: exterior detail and upper-floor massing to match the reference, exterior critic says yes (BUILT, four exterior views, checks pass; critic said no three times on tone and trim only: owner to accept or name changes, see `docs/critic-log.md`)
- [ ] Chunk 5: site, vehicle ramp, landscape and procedural trees (BUILT, checks pass; critic said no three times on style only: owner to accept or name changes, see `docs/critic-log.md`)
- [x] Chunk 6: viewer walks outside and into the basement (levels), tests pass (`tools/audit_nav.mjs` PASS with both levels and 7 walked routes; `tools/test_viewer.mjs` 390 px checks for steps, plot wall, ramp, basement stair, car, door D2)
- [x] Chunk 7: viewer "Outside" orbit view, test passes (orbit button, drag, 8-35 m, polar limit, restore, share link)
- [x] Chunk 8: whole-home critic (round 16), freeze, bake day and evening (5 lightmap groups), pack 14.5 MB under 30 MB, day/evening toggle check passes
- [x] Chunk 9: 390 px tests (23 checks), contact sheet (`renders/contact-sheet.png`, 16 views), docs, deployed to https://walkthrough-3d.vercel.app, live test passes 23/23
- [x] Owner decisions D1-D5 in `docs/phase2-plan.md` confirmed or defaults recorded in `docs/human-check.md` (D1 confirmed, D2-D5 defaults)
