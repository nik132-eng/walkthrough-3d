# Project State

Current milestone: M5 (movable furniture v1) on branch `ccr-7688400a-m2plo3`, which also carries M4 (furniture templates) and M6 (auto Tour); no PR yet. M0 (PR #2), M2 (PR #3) and M1 (PR #4, CI fix PR #5) are merged.

## Done
- Phase 1 and 2 baseline live at https://walkthrough-3d.vercel.app (deployed by hand with the Vercel CLI; that public site is not behind a login yet).
- M0: `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `STATE.md`, CI. M2: `tools/check_rules.py` (+ `data/rule_waivers.json`), intake and sign-off gate (`data/intake.json`, `tools/intake.py`), `tools/critic_pack.py`.
- M1 (PR #4), `apps/web` (Next.js 16, Prisma 7 + PostgreSQL): `/login`, `/admin` (houses, users, grants with expiry, version upload and switch), `/h/<slug>`; own sessions (SHA-256 token hash, httpOnly cookie), argon2id, DB login limit (5 / 15 min), same-origin writes, open-redirect guard; `/api/h/<slug>/asset/<ver>/<path>` checks access on every request (missing house = 403); local or Vercel private Blob storage (Blob untested). CLI: `npm run seed`, `npm run upload-house`.
- M4: `tools/furnish.py` templates place every room; `design_src.py` holds `ROOMS` + 9 `OVERRIDES`; `tools/test_furnish.py` in CI.
- M6: Tour button, `viewer/src/tour.js` (30 s from the main door through `plan.views`), audited in `tools/audit_nav.mjs`, 7 checks in `tools/test_viewer.mjs`.
- M5, movable furniture v1:
  - Check first (`node tools/list_glb_nodes.mjs`): the packed `house.glb` has 9 nodes; all furniture is one merged `furn` node (44 primitives). No bpy here, so no re-export.
  - Data: `movable` on every item (`furnish.MOVABLE`: loose floor pieces; counters, wardrobes, sanitary ware, mandir, rugs, wall and ceiling pieces stay fixed): 28 of 104 movable. `test_furnish.py` checks the flag and that the JS and Blender copies of the list are equal; the viewer falls back to the same list for the packed `plan.json`, which predates the flag.
  - Rules (`viewer/src/layout_rules.js`, pure JS): the turned footprint's box must stay in its room, clear of walls, columns, stair runs, door openings and swings (port of `swing_hits`), windows (solid pieces), fixed solids and other pieces (designer overlaps and seats under tables allowed), and the 0.68 m path from the main door to every room must still exist (port of `check_paths.py`: 5 cm grid, exact distance transform). `tools/test_layout_rules.mjs`: JS = `check_paths.py` on the designer layout and 6 moved layouts, doorway and swing drops refused; one full check 3 to 6 ms on a laptop.
  - Viewer: Rearrange button (✥) → tap a piece → TransformControls (Move: x/z arrows and floor square, Turn: y ring, snap 5 cm / 15°; ↻ button turns 15°), camera look paused while dragging, refused drop turns red and snaps back after 0.45 s with the reason in a toast, Reset, Done. The walker's collision and paths are rebuilt from the layout after each accepted drop (22 ms on a laptop).
  - Pieces without nodes: a selected or moved piece's triangles are split out of the merged `furn` mesh at run time (each triangle goes to the plan.json box that holds it; lamps go with the piece they stand on; vertex buffers shared, 40 to 50 ms once); unmoved pieces go back into the merged mesh, so the house draws as before. Placeholder box only if a piece has no triangles (none today).
  - Light: unmoved pieces keep the baked lightmap (same pixels). A moved piece gets flat materials coloured by the baked floor light around its new place (read from `lm/fc_<mode>_lo.webp`) with a fixed up/down shading term, plus one blurred contact-shadow plane (fixed texture, no shadow pass). Chair moved: +4 draw calls (3 meshes + shadow).
  - Save: `Layout { id, userId, houseId, version, items Json, updatedAt }` (migration `20261202164524_layout`), `GET/PUT /api/h/<slug>/layout`: session + grant (expiry) on both, missing house = 403, PUT needs a matching Origin and a JSON body (≤ 32 kB, read capped), ids must be movable pieces of the live version's `plan.json` with finite numbers inside the plot, version must be live (409), empty list = reset; audit log `layout-save` / `layout-reset`. Standalone viewer keeps the layout in localStorage. The layout loads after the house is on screen.
  - Blender (`blender/lib.py`, `furniture.py`, `bake.py split_movable`): faces carry their movable piece id; `bake.py unwrap` exports each as node `mv_<id>` (origin at the footprint centre, still in the furn lightmap atlas) after saving `scene.blend`, so the bake is unchanged. The viewer uses `mv_<id>` nodes when present. UNVERIFIED: written without bpy.
  - Tests: `tools/test_rearrange.mjs` 15/15 standalone and behind the login (real drag of a chair, save, reload, still moved; doorway and path drops refused; 15° turn; Reset); `apps/web` 9 Playwright tests (3 new for the layout API); CI runs all of them.
  - Payload: +49 kB JS raw (+15.6 kB gzip), +0.6 kB CSS, +0.7 kB HTML; no new files in `public/`; house bundle 13.8 MB.

## Next
- Owner (needed to go live): Neon `DATABASE_URL`, Vercel private Blob `BLOB_READ_WRITE_TOKEN`, real house slug and name, admin login; in Vercel env vars, not in chat. Vercel Root Directory `apps/web`. Then `prisma migrate deploy`, `npm run seed`, `upload-house`, phone check.
- Owner, M5: on the Nord CE2 Lite, try Rearrange (drag feel, the ring, FPS with a few pieces moved, how a moved piece looks next to baked ones).
- After sign-off: `build_scene.py`, `bake.py unwrap` (check `node tools/list_glb_nodes.mjs` lists `mv_*` nodes), bake, pack, then `test_viewer.mjs` and `test_rearrange.mjs`.
- M3 trace editor.

## Open
- Not verified: Blender export change (no bpy), real-phone touch drag and FPS, GitHub CI run of the new steps, Vercel build, Blob, Neon.
- `tools/test_viewer.mjs` "renders above 30 fps" fails in this sandbox (SwiftShader on 4 CPUs: 6 fps); same 5 to 6 fps before M5 (checked on 9e32c93), so it is the machine, not M5. The other 29 pass standalone and behind the login.
- With per-piece `mv_` nodes every movable piece is its own draw call even unmoved (about 60 more calls); the run-time split avoids that today.
- The floor keeps the baked shadow where a piece used to stand; moved pieces are flat-lit (no baked detail). Taste: owner phone check.
- Footprint rules run in the browser; the server checks ids, numbers and bounds only, so a hand-made PUT can store an "illegal" layout, visible only to that user.
- 7 tool buttons in the right column fit a portrait phone; in landscape (390 px tall) they overflow (true since M6 with 6).
- `viewer/public/house/plan.json` (packed) predates M4 and the `movable` flag; it matches the baked GLB. `docs/overlay*.png` not regenerated (macOS font).
- Tour pace (2.9 m/s for 62 m in 30 s) is a taste decision (`TOUR.seconds`). Rule thresholds and template sizes are the lead's choices.
- `npm audit`: 7 high, transitive (zod via @vercel/blob, effect via Prisma CLI). The 4.5 MB Vercel request limit is from memory.
