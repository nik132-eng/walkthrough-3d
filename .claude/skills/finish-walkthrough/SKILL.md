---
name: finish-walkthrough
description: Drive the 3D walkthrough project to done by working docs/remaining-work.md top to bottom, one room or item at a time. Use when asked to continue, finish or complete the walkthrough project.
---

# Finish the walkthrough

Goal: every box in `docs/remaining-work.md` ticked, every room a critic "yes", site deployed.

## Step 0: preflight (every session, before anything else)
Run `tools/preflight.sh`. It does `git fetch origin`, fast-forward pulls `main`, and fails if the branch is behind `origin/main`. Then read `STATE.md` and `AGENTS.md`. Never work on a stale checkout: the viewer assets and `plan.json` have gone stale before.

## Loop (one item at a time, never batch rooms)
1. Open `docs/remaining-work.md`, take the first unticked item.
2. Fix it in the source (`tools/furnish.py` for a furniture template, or an override by item id in `tools/design_src.py` for a one-off; `tools/design_src.py` for lights, `blender/furniture.py` for how a piece looks, `blender/shell.py` for shell/site). Never edit `data/plan.json` by hand.
3. Rebuild: `.venv/bin/python tools/build_plan.py && .venv/bin/python tools/check_paths.py && .venv/bin/python tools/check_rules.py` then `.venv-bpy/bin/python blender/build_scene.py` (Blender steps refuse to run until `data/intake.json` is signed off). A failing path check at 0.68 m or any failing rule is a blocker; no critic sees a room until `check_rules.py` passes.
4. Render only the touched rooms: `.venv-bpy/bin/python blender/render_rooms.py --cpu --samples 48 --size 1080x720 <views>` (GPU crashes in restricted shells). Look at each image yourself.
5. Critic round: pack with `.venv/bin/python tools/critic_pack.py rN <room>` (one render and one plan crop per room, each at most 768 px, plus `CHECKLIST.md`). Give each fresh subagent on a smaller, cheaper model than the builder the EXACT file names (`render_<view>_day.jpg`, `plan_crop.png`, `CHECKLIST.md`) plus, for the exterior, `plan/exterior-reference.webp`. Check every critic claim against `data/plan.json` before acting; critics misread plans. Maximum 2 rounds that fail on taste alone; then the owner decides.
6. Log verdicts and fixes in `docs/critic-log.md`, tick the box, commit as nik132-eng on a milestone branch (never directly on `main`, never force-push), push it (remote `git@github-nik132:nik132-eng/walkthrough-3d.git`) and open one PR per milestone with the check output in the body (AGENTS.md rules 1 and 2). Update `STATE.md` at the end of the milestone.

## Order
Critic rounds until all ten rooms say yes, then one whole-home pass, then final bakes (`blender/bake.py unwrap`, `bake day`, `bake evening`, then `node tools/pack_assets.mjs`), then `renders/contact-sheet.png` (`tools/contact_sheet.py`), then deploy `viewer/` and test at 390 px (`tools/test_viewer.mjs`).

## Rules
- Geometry freezes before bakes; bakes take about 10 min each.
- Do not claim a room fixed without a render you looked at.
- Deploy only after the final bake, test and pack; report failures with output.
