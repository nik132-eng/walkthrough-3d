# Project State

Current milestone: M3 (click-to-trace editor) on branch `ccr-7688400a-m2plo3`, which also carries M4, M5 and M6; no PR yet. M0 (PR #2), M2 (PR #3) and M1 (PR #4, CI fix PR #5) are merged.

## Done
- Phase 1 and 2 baseline live at https://walkthrough-3d.vercel.app (deployed by hand; that public site is not behind a login).
- M0: `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `STATE.md`, CI. M2: `tools/check_rules.py` (+ waivers), intake and sign-off gate, `tools/critic_pack.py`.
- M1 (`apps/web`, Next.js 16, Prisma 7 + PostgreSQL): login, `/admin` (houses, users, grants, version upload/switch), `/h/<slug>`, access check on every asset; argon2id, DB login limit, same-origin writes. CLI `npm run seed`, `upload-house`.
- M4: `tools/furnish.py` templates; `design_src.py` holds `ROOMS` + 9 overrides. M6: Tour button (`viewer/src/tour.js`), audited.
- M5: movable flag (28 of 104 pieces), rules in `viewer/src/layout_rules.js` (JS port of the path check), Rearrange mode, `Layout` table + `GET/PUT /api/h/<slug>/layout`, `tools/test_rearrange.mjs` 15/15. Blender `mv_<id>` export written but UNVERIFIED (no bpy).
- M3, click-to-trace editor:
  - `plan_src.json` (`schemas/plan_src.schema.json`): plan_src.py's data in image pixels with named fields. `tools/plan_src_json.py` (load, validate, namespace, merge), `tools/plan_src_to_json.py` writes `data/plan_src.json` (`--check` in CI; `build_plan.py` also refreshes it). `build_plan.py --src X.json [--base data/plan_src.json] [--out] [--no-overlay] [--geometry-only]`: the JSON route gives a byte-identical `data/plan.json`. `--base` fills what the editor does not trace (stairs, verandah, basement, site, slabs) after moving the trace into the base pixel frame through metres.
  - `tools/diff_plan.py`: walls, doors, windows matched by position (Hungarian), 5 cm gate incl. heights; headers, rooms, hinges reported.
  - `tools/scan_lines.py` (OpenCV 5.1): faces of straight ink runs >= 18 px as `{h: [[y, x0, x1]], v: [[x, y0, y1]]}`; 74% of traced wall faces lie on a line (the rest are hidden joins). `plan/floor-plan.lines.json` committed (checked current in the test).
  - `tools/check_overlay.py`: build_plan's metric (now `build_plan.outline_score`) on any plan_src.json: 95.93% today; `check_rules.py` fails under 95% or when `data/plan_src.json` is stale.
  - `apps/web`: `Trace { houseId, version, data, lines, imageKey, updatedById, updatedAt }` (migration `20261202170251_trace`). `/admin/trace/<houseId>?v=N` (requireAdmin; "Trace plan" link on /admin). API `GET/PUT /api/admin/trace/<id>/<v>` (+ `/image` PUT/GET, `/lines` PUT): admin role, strict Origin, JSON only, caps 512 kB doc / 1 MB lines / 4 MB image, image type by magic bytes (PNG/JPEG/WebP; SVG/HTML refused), schema check (same JSON schema as Python, copied at build), read-only once that house version is committed (409), audit `trace-save|lines|image vN`.
  - Editor (plain canvas, no library): tap = point, one-finger drag = pan, pinch/wheel = zoom; tools Scale (two taps + length in m/cm/mm/ft-in), Wall, Beam, Door, Window (on a wall: spans its thickness), Room (by name; same name adds a part), Select (edit ids, heights, tags, sill/head, door state, hinge end, swing side), Undo, Delete, Save, Import/Export plan_src.json. Snap per axis to traced edges, then plan lines, then a 5 cm grid; never further than 5 cm. Export adds door headers, splits walls under doors, puts the origin at the NW wall corner.
  - Preview: three.js 0.170 (dynamic import, admin page only): walls with openings cut, beams, glass, open leaves, coloured floors, no roof, OrbitControls (touch turn/zoom), render on change, no shadows.
  - Tests: `tools/test_plan_src_json.py` (converter, namespace, byte-identical build, diff 4 cm pass / 6 cm fail, editor-style trace at 80% scale merged within 5 cm, schema, overlay, snap lines). Playwright (18 in all, 9 new): model units; tiny synthetic plan traced with taps at 390 px (scale, 6 walls, door, room, export JSON checked, reload, preview turns); API guards; real ground floor re-traced through the UI (clicks off by up to 1.2 px) -> export -> `build_plan.py --src --base` -> `diff_plan.py` PASS (walls 3.8 cm, doors 3.2 cm, windows 3.3 cm worst) and overlay 95.86%.
  - Payload: viewer and house bundle untouched (no `viewer/` changes; house 13.8 MB).

- SaaS beta, web half (branch `saas-web`): `/signup`, `/projects`, `/projects/<id>` (plan + exterior upload, intake with room types, preview + walk mode, Build, 5 s status, invite), owner may use the trace editor/API (own newest version only), `BuildJob` + worker API `/api/worker/jobs/*` (Bearer `WORKER_TOKEN`, SKIP LOCKED claim, 3 h requeue, `APPROVAL_REQUIRED`), admin approve/retry. Migration `20261207145642_saas`; `tests/saas.spec.ts` (6) + 18 existing pass.
- SaaS beta, worker half (branch `saas-worker`): `tools/generic_plan.py` (any single-floor trace -> full plan.json: room types, furniture templates, lights, views), `blender/shell_generic.py` + `WALK_PLAN/WALK_OUT/WALK_INTAKE` job dirs, viewer copes with one level, `worker/run.py --api URL --loop [--fast]` (+ Dockerfile, README, `worker/test_fake_api.py` 17/17). End to end on the real web app (2026-12-07): sign up -> project -> plan + trace -> Build -> worker (79 s, `--fast`, 4 CPU) -> READY -> `/h/<slug>` renders at 390 px, no errors. Not verified: Docker image build, GPU bake, full-quality bake time, real phone.

## Next
- Owner (to go live): Neon `DATABASE_URL`, Vercel private Blob token, house slug/name, admin login (Vercel env vars). Vercel Root Directory `apps/web`; then `prisma migrate deploy`, seed, upload-house, phone check.
- Owner, M3: open `/admin/trace/<id>` on the Nord CE2 Lite: trace a wall and a door with taps, open the 3D preview (turn, pinch). A human re-trace of the ground floor from scratch (the automated one replays the hand trace's corners).
- Owner, M5: Rearrange feel and FPS on the phone. After sign-off: Blender build, `bake.py unwrap` (check `mv_*` nodes), bake, pack, tests.

## Open
- Not verified: real phone (M3 editor and preview, M5), GitHub CI run of the new steps, Vercel build, Blob, Neon, Blender export (no bpy).
- Window ends: the hand trace puts windows on the inner frame lines, about 8 px (8.7 cm) inside the jamb lines the detector finds; with a snap radius over 5 cm the editor snapped to the jambs and failed the 5 cm diff. The 5 cm snap cap fixes it; which line is right is a taste/drafting question (owner).
- furnish.py needs room rects that share edges exactly; snapping gives that, a sloppy trace without snap may stop the build (error names the room).
- scan_lines finds axis-aligned lines only; slanted walls get the 5 cm grid. The editor makes axis-aligned rect walls only (as plan_src.py).
- Replacing a plan image with another type leaves the old file in storage (key per extension).
- `tools/test_viewer.mjs` "renders above 30 fps" fails in this sandbox (SwiftShader, 6 fps), as before M5.
- `npm audit`: 7 high, transitive (zod via @vercel/blob, effect via Prisma CLI). The 4.5 MB Vercel request limit is from memory.
