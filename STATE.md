# Project State

Current milestone: M6 (auto Tour) on branch `ccr-7688400a-m2plo3`, which also carries M4 (furniture templates); no PR yet. M0 (PR #2), M2 (PR #3) and M1 (PR #4, CI fix PR #5) are merged.

## Done
- Phase 1 and 2 baseline live at https://walkthrough-3d.vercel.app (10 rooms, basement, exterior, site, orbit view), deployed by hand with the Vercel CLI. That public site is not behind a login yet.
- M0: `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `STATE.md`, CI, CI WebGL support in `tools/test_viewer.mjs`.
- M2: `tools/check_rules.py` (+ waivers in `data/rule_waivers.json`), intake form and sign-off gate (`data/intake.json`, `tools/intake.py`), `tools/critic_pack.py`.
- M1 (PR #4), app in `apps/web` (Next.js 16, Prisma 7 + PostgreSQL, own package.json):
  - Pages: `/login`, `/admin` (create houses and users, grant or remove access with optional expiry, upload a version, switch active version), `/h/<slug>` (the unchanged viewer, only for users with access).
  - Auth: own sessions (random token, SHA-256 hash in DB, httpOnly cookie, 14 days), argon2id passwords, DB-backed login limit (5 failures / 15 min per username+IP), same-origin check on writes, open-redirect guard. Chosen instead of Auth.js: fewer moving parts, same checks.
  - Assets: `/api/h/<slug>/asset/<ver>/<path>` checks access on every request; no access and missing house look the same (403) for non-admins. Versions are immutable once committed; rollback = switch active version.
  - Storage: local folder (dev, tests) or Vercel private Blob (production, `STORAGE_DRIVER=blob`). The Blob driver is untested: no token yet.
  - Viewer: one-line change in `viewer/src/main.js` (asset base from `data-asset-base`); standalone viewer unchanged.
  - Tests: 6 Playwright access tests (`cd apps/web && npm test`) and the 23 viewer checks at 390 px behind login. Both run in the CI job `web`.
  - CLI: `npm run seed`, `npm run upload-house <base-url> <slug> <version> <folder>`.
- M4, furniture from templates:
  - `tools/furnish.py` places each room from its polygon, doors and windows (templates: bedroom, living, kitchen, dining, toilet, pooja, wash, lobby, verandah). `python tools/furnish.py` places, runs `check_rules` and prints the failing rooms only; `--diff` lists pieces that differ from `data/plan.json`.
  - `tools/design_src.py` now holds `ROOMS` (template per room; options: bed size, toilet pan, extras) and `OVERRIDES` (9 patches by item id, was 104 hand-placed pieces). Lights, views, style and the basement pieces are unchanged.
  - Same 104 ids. Against the old plan: 71 pieces within 1 cm, 21 within 1 to 3 cm, 12 within 3 to 10 cm (largest 7.1 cm), none beyond 10 cm; no face, height or solid flag changed.
  - `tools/test_furnish.py` (in CI): plan.json equals what the sources produce, overrides work, the layout survives quarter turns of the plan, a bedroom of another shape clears its door swing.
- M6, auto Tour (Tour button in the right-hand column, `viewer/src/tour.js`):
  - `planTour(plan, nav)` is pure geometry: the main door, then every `plan.views` room in order; `Nav.route` legs relaxed away from walls and furniture; timed to 30 s (rest in each stop, cruise 2.9 m/s, turning limited to 4 rad/s). `main.js` moves the walker state `S` along it each frame, so camera, minimap, room pill and share link work as before; the room name sits in a bar at the bottom. Any tap (on the canvas it does not also walk), key press or wheel turn stops it where it stands and returns the controls; the Tour button toggles; the end does the same.
  - `tools/audit_nav.mjs` checks the path: starts at the main door, rooms in views order, 30 s, every centimetre on walkable cells and 0.34 m or more (the 0.68 m rule) from every collision segment (exact distances: 6479 points, nearest 0.369 m), `Nav.move` never pushes the walker back, peak speed 2.9 m/s, each view shown at rest. Passes on `data/plan.json` and on the packed `viewer/public/house/plan.json`.
  - `tools/test_viewer.mjs`: 7 new checks, 30 in all (door start and bottom label, label changes >= 5, walkable samples, tap, key and button stop it, seek to the end lands in the wash area). All 30 pass standalone and behind the login in `apps/web` (its build, typecheck and 6 access tests pass too).
  - Payload: +8.1 kB JS, +0.6 kB CSS, +0.2 kB HTML raw (+3.4 kB gzip); no new files in `public/`.

## Next
- Owner (needed to go live): Neon database (`DATABASE_URL`), Vercel private Blob store (`BLOB_READ_WRITE_TOKEN`), real house slug and name, admin username and password; put them in Vercel env vars, not in chat. Vercel project Root Directory must be `apps/web`.
- Then: production `prisma migrate deploy`, `npm run seed`, `upload-house`, phone check on the production URL.
- M3 trace editor, M5 movable furniture.
- Owner: read `data/intake.json`, set `signedOff` to a date. Until then Blender steps stay blocked.

## Open
- `viewer/public/house/plan.json` (the packed copy the browser reads) is not refreshed: `tools/pack_assets.mjs` copies `data/plan.json` there and needs Blender output. It still holds the old furniture, which matches the baked GLB and lightmaps; the new plan differs by at most 7.1 cm. After the next Blender rebuild, bake and pack, re-run `tools/test_viewer.mjs` (its sofa check reads `data/plan.json`).
- `docs/overlay.png` and `docs/overlay-basement.png` were not regenerated (the header font is macOS only); walls and doors are unchanged, furniture outlines moved about 7 px at most.
- Overrides left in `design_src.py`: the living alcove's console and second plant (their D2 swing overlaps are waived), lobby runner and art, master AC, dining table, one chair, two pendants. Kitchen and dining read the stair's `headroom_block_from_y`, so they assume the stair runs along y.
- Vercel Git deploy/preview never appeared; owner skipped it on 2026-12-02. Not verified: Vercel build of `apps/web`, Blob driver, Neon.
- Nord CE2 Lite check: not done. For the tour it covers the pace and the planning time (25 ms on a laptop, run behind the quick fade when the button is pressed).
- Tour pace is a taste decision: the views order makes a 62 m route (the toilet is reached through the master bedroom, the verandah and the wash area come last), so 30 s means 2.9 m/s. `TOUR.seconds` in `tour.js` changes it (45 s gives 1.7 m/s).
- `npm audit` shows 7 high findings in `apps/web`, all transitive (zod via @vercel/blob, effect via Prisma CLI); `--force` would downgrade @vercel/blob, so not applied.
- The 4.5 MB request limit behind the per-file upload (MAX_BYTES 4.4 MB; each file is under 1.8 MB) is from memory, not checked against Vercel docs.
- Rule thresholds in `check_rules.py`, and the sizes and gaps in the `furnish.py` templates, are the lead's choices, not owner decisions.
