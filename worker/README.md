# Build worker

Runs on the **admin's own computer** (Mac or Linux; Windows through WSL2), or for free on **GitHub Actions**
(`.github/workflows/worker.yml`, set up in [docs/cloud-worker.md](../docs/cloud-worker.md): no computer needs to stay
on). Nothing heavy runs on Vercel and no paid build host is needed: the site only queues jobs and receives the finished
files. Plans can be PNG, JPEG, WebP, PDF (page 1) or DXF (drawn at the scale in its units).

## Start it (admin, one command)

```bash
cp worker/.env.example worker/.env      # once: fill in WALK_API (the site, https) and WORKER_TOKEN (same as on Vercel)
worker/start.sh                         # checks this machine, then builds jobs until Ctrl-C
worker/start.sh --check                 # only the check
worker/start.sh --drain                 # shows the waiting jobs and rough times, runs them all with progress, prints a summary, stops by itself (Mac stays awake via caffeinate)
worker/start.sh --clean                 # free disk space: sizes of worker/jobs, outbox, logs, .timings.json, then y/N (--yes, --dry-run)
```

**Progress and time left.** One line, redrawn in place, cut to the terminal's width (never wraps, the whole line is
cleared before each redraw): `job 1/2 | [########............]  42%  step 6/8 baking the evening light: 3m10s so far, about 6 min left`.
- The percent never goes down and stays at 99 or less until the site has accepted the files; then `100%  done`.
- Time left = this machine's step times x this run's speed: `worker/.timings.json` (gitignored) keeps the real seconds
  of each step for the last 5 runs per quality (best/fast, cpu/gpu) with the house size (rooms); the estimate is their
  median blended with the built-in guess (which counts as one run), scaled by rooms (bakes barely grow: fixed-size
  lightmaps). During a run, steps not run yet are scaled by how fast the finished ones were (a slow day bake means a slow
  evening bake; tiny steps count little).
- A step that runs past its estimate is taken to need 15 % more than it has run so far, and the line says
  "taking longer than usual" (it never shows more than 99 %, nor "0m00s left" while working).
- The bakes are measured, not guessed: `blender/bake.py` prints `[walk-progress] bake day: group 2/3 walls` as each
  lightmap group starts and `... encoding` before the denoise/PNG step; from the second group on, the step's time left
  comes from how long the groups really take.
- The same progress goes to the site with each heartbeat (every 60 s and when a step starts), so the project page shows
  "Building 42 % - step 6/8 baking the evening light - about 6 min left - updated 10 s ago".

**Clean-up** (`worker/start.sh --clean`, or `python3 worker/clean.py`): lists `worker/jobs/` (Blender output of failed
or `--keep` jobs is the big part), `worker/outbox/` (finished builds the site has not accepted: deleting them means
building those jobs again), `worker/logs/`, `worker/.timings.json` and `worker/__pycache__/` with sizes and a total, then
asks y/N. `--dry-run` only lists, `--yes` does not ask. It never deletes `worker/.env`, the scripts, or anything outside
`worker/` (a symlink inside is removed as a link; its target stays). Stop the worker first.

The check (`worker/doctor.py`) looks at Python, the plan tools venv (numpy, scipy, pillow, OpenCV), the OCR package for
auto-trace, Node 20+ and `tools/node_modules`, Blender's `bpy`, git LFS, free disk space, `WALK_API` and `WORKER_TOKEN`,
whether the site answers and whether it accepts the token (`GET /api/worker/ping`). Each problem comes with the command
that fixes it; the worker does not start while anything is marked FAIL. `worker/.env` is gitignored: never commit it.

Settings in `worker/.env`: `WORKER_QUALITY=best` (default: day and evening light, 64 samples, 2048 px lightmaps) or `fast`;
`WORKER_GPU=1` with `CYCLES_DEVICE=METAL|OPTIX|CUDA|HIP`; `WORKER_SKIP_BLENDER_CHECK=1` to skip the slow bpy import in the check.

What it does to stay safe:
- **Retries**: network errors, 5xx and 429 are retried with exponential backoff (2 s doubling to 60 s, with jitter).
- **Never loses a finished build**: the packed bundle moves to `worker/outbox/<job id>/` with a manifest (file sizes,
  SHA-256, what was uploaded). If the site stops answering, the job is not failed; the bundle is uploaded on the next
  loop, resuming after the last file that got through. If the site requeued the job meanwhile (3 h rule), the same job
  claimed again reuses the bundle instead of baking again. A `done` whose answer was lost is recognised. Bundles whose job
  never comes back are dropped after 14 days.
- **Heartbeat**: once a minute while a job runs and when a step starts (`POST /api/worker/jobs/<id>/heartbeat`, with the
  progress `{percent, step, steps, label, etaSec, over}`); the project page and `/admin` show it and say "stopped
  answering" after 3 minutes of silence. If the site says the job is no longer running (an admin failed it), the bake is
  stopped. If its project was deleted (`409 {"reason": "deleted"}`), the bake is stopped and the job's folder, outbox
  bundle and inputs are deleted at once (a log stays in `worker/logs/` as `*_deleted.log`).
- **Ctrl-C** (or SIGTERM): the running Blender step is stopped and the job goes back to the queue
  (`POST .../release`); a second Ctrl-C quits at once.
- **Only finished outputs leave the machine**: `assets.json`, `house.glb`, `plan.json`, `materials.json`,
  `lightmaps.json`, `lm/*.ktx2`, `lm/*_lo.webp`, `tex/*.ktx2`. The `.blend`, raw PNG lightmaps and anything else stay
  local. The total must be 30 MB or less (phone budget) and each file 4.4 MB or less; otherwise the job fails before any
  upload, naming the biggest files.
- **Logs and clean-up**: `worker/jobs/<id>/build.log` while it runs; a copy per job in `worker/logs/` (newest 200 kept).
  After a success the job folder is deleted; after a failure its inputs and log stay (pruned after 3 days); Blender
  output is always deleted unless `--keep`.

### Windows

Use WSL2 (Ubuntu): `wsl --install`, then clone the repo inside WSL and follow the Linux steps (`worker/start.sh`).
Without WSL, from PowerShell in the repo: `$env:WALK_API="https://..."; $env:WORKER_TOKEN="..."; py worker\doctor.py`
then `py worker\run.py --loop` (the venvs are found at `.venv\Scripts\python.exe`). Native Windows is not tested.

## What it builds

Turns a traced floor plan (the editor's `plan_src.json`, single floor, no basement) into the walkable, light-baked bundle
the viewer loads (`assets.json`, `house.glb`, `plan.json`, `materials.json`, `lightmaps.json`, `lm/*`, `tex/*`), and
hands it to the web app. It runs this repo's own scripts; nothing here is a separate code base.

```
claim -> BUILDING  build_plan.py --src (generic route) -> check_rules.py --job (reported) -> blender/build_scene.py
      -> LIGHTING  blender/lighting.py (sun study) -> bake.py unwrap -> bake.py bake day [evening]
      -> PACKING   tools/pack_assets.mjs -> checks (30 MB, 4.4 MB per file, path rules) -> PUT every file -> done
any error -> fail (reason + last 1800 characters of the job log); network trouble -> outbox, retried; Ctrl-C -> release
```

Auto-trace jobs (`kind: "TRACE"`, the project page's "Auto-trace my plan") take seconds and no Blender:

```
claim -> GET image -> tools/auto_trace.py (OCR, as a WALK_PY subprocess, 10 min cap) -> POST /api/worker/jobs/<id>/trace {trace, report}
any error (unreadable image, no walls found, web app refused the draft) -> fail (short reason, no log tail)
```

The web app saves the draft as the version's trace and nothing is built or committed; the owner reviews it in the editor.

Where things go: `worker/jobs/<job id>/` holds `plan_src.json`, `intake.json`, `plan.json`, `build.log`,
`timings.json`, `out/` (Blender; deleted after a job unless `--keep`) and `bundle/`.

## Install once (Linux or macOS)

`worker/start.sh --check` tells you which of these are missing. From the repo root:

```bash
git lfs install && git lfs pull
python3 -m venv .venv && .venv/bin/pip install pillow numpy scipy opencv-python-headless pypdfium2 ezdxf   # PDF and DXF plans too
uv venv --python 3.11 .venv-bpy && uv pip install --python .venv-bpy/bin/python bpy numpy     # Blender 5.0 as a module
(cd tools && npm ci)                                                                            # Node 20+: gltf-transform, sharp, basisu
# auto-trace jobs read room names and sizes with OCR (as in the Dockerfile; without it: generic names, scale guessed from walls)
.venv/bin/pip install --no-deps rapidocr-onnxruntime==1.2.3 && .venv/bin/pip install onnxruntime pyclipper shapely pyyaml six
```

Try it without the web app (writes the bundle to a folder):

```bash
python3 worker/run.py --local tools/fixtures/synth_house.json --out /tmp/synth-bundle --fast
python3 worker/run.py --local my_trace.json --intake my_intake.json --out /tmp/my-bundle --fast
```

Serve against the web app (`WORKER_TOKEN` is the same value as the web app's env `WORKER_TOKEN`, 16+ characters):

```bash
export WORKER_TOKEN=...                    # never commit it
python3 worker/run.py --api https://YOUR-APP --once --fast       # one job, then exit (cron-friendly)
python3 worker/run.py --api https://YOUR-APP --loop --fast       # keep polling every 15 s (--poll N)
```

`--fast`: day light only, 16 samples, 1024 px lightmaps; about 1.5 min for a 3 to 10 room house on 4 CPU cores
(measured 2026-12-07). Without `--fast` (what `worker/start.sh` uses by default, `WORKER_QUALITY=best`): day and evening,
64 samples, 2048 px lightmaps; several times longer, not yet timed on a real laptop; a GPU helps.

## Run it on a GPU box (Docker)

```bash
docker build -f worker/Dockerfile -t walkthrough-worker .
docker run -d --restart unless-stopped -e WORKER_TOKEN=... walkthrough-worker --api https://YOUR-APP --loop --fast
# NVIDIA: full-quality bakes on the GPU
docker run -d --restart unless-stopped --gpus all -e CYCLES_DEVICE=OPTIX -e WORKER_TOKEN=... \
  walkthrough-worker --api https://YOUR-APP --loop --gpu
```

Several workers may poll the same web app: a claim is atomic, and a job claimed more than 3 h ago goes back to the queue
(three stale claims fail it). One job at a time per worker process.

## Options and environment

| | |
|---|---|
| `--fast` | day bake only, 16 samples, 1024 px |
| `--gpu` | bake on the GPU; set `CYCLES_DEVICE` to `CUDA`, `OPTIX`, `HIP` or `METAL` (default `METAL`) |
| `--keep` | keep `worker/jobs/<id>/out` (the .blend and raw lightmaps) |
| `--workdir DIR` | job folders somewhere else |
| `WALK_PY`, `WALK_BPY`, `NODE` | interpreters (default `.venv/bin/python`, `.venv-bpy/bin/python`, `node`) |

## What the worker assumes about a job

- `trace`: a `plan_src.json` (`schemas/plan_src.schema.json`) with at least one room. A room's `type` comes from the
  trace (`rooms[].type`), else the intake (`intake.rooms: [{id, type}]`), else the room name (bed, living/hall/lounge,
  kitchen, dining, toilet/bath/wc, pooja/puja, wash/utility, lobby/passage/corridor, verandah/veranda/balcony/porch).
- `intake.stylePreset`: `warm`, `cool` or `natural`: the finish shown first (all three stay switchable in the viewer).
- The owner's "Build my walkthrough" is the job's sign-off: the worker writes the job's `intake.json` with
  `signedOff` = today unless the intake carries a date. The Blender scripts read only that file for a job
  (`WALK_INTAKE`, required whenever `WALK_PLAN` is set); this repo's own house stays gated by `data/intake.json`.
- Exterior photos are ignored in v1. The plan image is downloaded for reference only (a 404 is fine).

## Tests

```bash
python3 worker/test_fake_api.py           # HTTP contract + retries, outbox, resume, heartbeat (+ progress, deleted project), Ctrl-C, budget, doctor,
                                          # progress maths with the owner's real step times, timings file, terminal width, clean.py (stub web app, ~30 s)
python3 worker/test_fake_api.py --real    # the same with the real pipeline on the synthetic house (~1.5 min)
node tools/test_bundle.mjs http://localhost:5199/ /tmp/synth-bundle/plan.json   # viewer smoke test on a bundle, 390 px
```

To look at a bundle in the standalone viewer: copy it to `viewer/public/house/` in a scratch copy of `viewer/`
(do not commit it), `npx vite build && npx vite preview --port 5199`.

## Known limits (v1)

- Furniture comes from the templates; a room whose template does not fit stays empty, and pieces that break a design
  rule (door swing, window, walking path) are dropped. The verandah template needs the house-1 verandah data, so traced
  verandahs stay empty.
- Outside the house is not walkable (the plinth has no steps); the orbit view shows it.
- No stairs, upper floors or basements; walls are axis-aligned rectangles (as the editor draws them).
- The roof slab is baked for shade but not shipped (dollhouse view from outside, as for house 1).
