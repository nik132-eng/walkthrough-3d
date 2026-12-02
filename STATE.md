# Project State

Current milestone: M0 (foundation files + CI committed on `m0-ci-deploy`; awaiting CI run, Vercel Git/LFS, phone check)

## Done
- Phase 1 & Phase 2 baseline live at https://walkthrough-3d.vercel.app (10 rooms + basement + exterior + site + orbit view).
- M0 files added: `AGENTS.md` (54 lines), `CLAUDE.md`, `GEMINI.md`, `.github/workflows/ci.yml`, `STATE.md`, Linux/CI WebGL support in `tools/test_viewer.mjs`.
- Local M0 checks passed: `check_paths.py` (0.68 m clear), `check_basement.py` (ALL PASS), `audit_nav.mjs` (PASS), `viewer` build, `test_viewer.mjs` (23/23 checks at 390 px, 15.02 MB, 0 errors).

## Next
- Push `m0-ci-deploy` -> open PR -> verify GitHub Actions CI passes.
- Connect Vercel to GitHub with Git LFS enabled -> verify preview `.ktx2` size & Nord CE2 Lite test.
- Proceed through M2 (intake + `check_rules.py` + `critic_pack.py`), M1 (multi-house Next.js + Prisma + Blob), M3, M4, M5, M6.

## Owner actions needed (M0)
1. Connect Vercel project to `nik132-eng/walkthrough-3d` and enable Git LFS in Vercel project settings.
2. Confirm PR preview URL on OnePlus Nord CE2 Lite (load, walk, basement, outside view, day/evening switch).
