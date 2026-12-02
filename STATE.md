# Project State

Current milestone: M1 (multi-house app with accounts) on branch `m1-multi-house`, PR open. M0 (PR #2) and M2 (PR #3) merged.

## Done
- Phase 1 and 2 baseline live at https://walkthrough-3d.vercel.app (10 rooms, basement, exterior, site, orbit view), deployed by hand with the Vercel CLI. That public site is not behind a login yet.
- M0: `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `STATE.md`, CI, CI WebGL support in `tools/test_viewer.mjs`.
- M2: `tools/check_rules.py` (+ waivers in `data/rule_waivers.json`), intake form and sign-off gate (`data/intake.json`, `tools/intake.py`), `tools/critic_pack.py`.
- M1 (this PR), app in `apps/web` (Next.js 16, Prisma 7 + PostgreSQL, own package.json):
  - Pages: `/login`, `/admin` (create houses and users, grant or remove access with optional expiry, upload a version, switch active version), `/h/<slug>` (the unchanged viewer, only for users with access).
  - Auth: own sessions (random token, SHA-256 hash in DB, httpOnly cookie, 14 days), argon2id passwords, DB-backed login limit (5 failures / 15 min per username+IP), same-origin check on writes, open-redirect guard. Chosen instead of Auth.js: fewer moving parts, same checks.
  - Assets: `/api/h/<slug>/asset/<ver>/<path>` checks access on every request; no access and missing house look the same (403) for non-admins. Versions are immutable once committed; rollback = switch active version.
  - Storage: local folder (dev, tests) or Vercel private Blob (production, `STORAGE_DRIVER=blob`). The Blob driver is untested: no token yet.
  - Viewer: one-line change in `viewer/src/main.js` (asset base from `data-asset-base`); standalone viewer unchanged.
  - Tests: 6 Playwright access tests (`cd apps/web && npm test`) and the 23 viewer checks at 390 px behind login. Both run in the CI job `web`.
  - CLI: `npm run seed`, `npm run upload-house <base-url> <slug> <version> <folder>`.

## Next
- Owner (needed to go live): Neon database (`DATABASE_URL`), Vercel private Blob store (`BLOB_READ_WRITE_TOKEN`), real house slug and name, admin username and password; put them in Vercel env vars, not in chat. Vercel project Root Directory must be `apps/web`.
- Then: production `prisma migrate deploy`, `npm run seed`, `upload-house`, phone check on the production URL.
- M3 trace editor, M4 furniture templates, M5 movable furniture, M6 auto Tour.
- Owner: read `data/intake.json`, set `signedOff` to a date. Until then Blender steps stay blocked.

## Open
- Vercel Git deploy/preview never appeared; owner skipped it on 2026-12-02. Not verified: Vercel build of `apps/web`, Blob driver, Neon.
- Nord CE2 Lite check: not done.
- `npm audit` shows 7 high findings in `apps/web`, all transitive (zod via @vercel/blob, effect via Prisma CLI); `--force` would downgrade @vercel/blob, so not applied.
- The 4.5 MB request limit behind the per-file upload (MAX_BYTES 4.4 MB; each file is under 1.8 MB) is from memory, not checked against Vercel docs.
- Rule thresholds in `check_rules.py` are the lead's choices, not owner decisions.
