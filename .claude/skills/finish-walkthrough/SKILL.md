---
name: finish-walkthrough
description: Drive the 3D walkthrough project to done by working docs/remaining-work.md top to bottom, one room or item at a time. Use when asked to continue, finish or complete the walkthrough project.
---

# Finish the walkthrough

Goal: every box in `docs/remaining-work.md` ticked, every room a critic "yes", site deployed.

## Loop (one item at a time, never batch rooms)
1. Open `docs/remaining-work.md`, take the first unticked item.
2. Fix it in the source (`tools/design_src.py` for furniture/lights, `blender/furniture.py` for how a piece looks, `blender/shell.py` for shell/site). Never edit `data/plan.json` by hand.
3. Rebuild: `.venv/bin/python tools/build_plan.py && .venv/bin/python tools/check_paths.py` then `.venv-bpy/bin/python blender/build_scene.py`. A failing path check at 0.68 m is a blocker.
4. Render only the touched rooms: `.venv-bpy/bin/python blender/render_rooms.py --cpu --samples 48 --size 1080x720 <views>` (GPU crashes in restricted shells). Look at each image yourself.
5. Critic round: pack with `.venv/bin/python tools/critic_pack.py rN <room>`; give each fresh subagent the EXACT file names (`render_<view>_day.jpg`, `plan_crop.png`) plus `plan/exterior-reference.webp`. Check every critic claim against `data/plan.json` before acting; critics misread plans.
6. Log verdicts and fixes in `docs/critic-log.md`, tick the box, commit and push as nik132-eng (remote `git@github-nik132:nik132-eng/walkthrough-3d.git`).

## Order
Critic rounds until all ten rooms say yes, then one whole-home pass, then final bakes (`blender/bake.py unwrap`, `bake day`, `bake evening`, then `node tools/pack_assets.mjs`), then `renders/contact-sheet.png` (`tools/contact_sheet.py`), then deploy `viewer/` and test at 390 px (`tools/test_viewer.mjs`).

## Rules
- Geometry freezes before bakes; bakes take about 10 min each.
- Do not claim a room fixed without a render you looked at.
- Deploy only after the final bake, test and pack; report failures with output.
