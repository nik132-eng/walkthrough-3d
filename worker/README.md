# Build worker

Turns a traced floor plan (the editor's `plan_src.json`, single floor, no basement) into the walkable, light-baked bundle
the viewer loads (`assets.json`, `house.glb`, `plan.json`, `materials.json`, `lightmaps.json`, `lm/*`, `tex/*`), and
hands it to the web app. It runs this repo's own scripts; nothing here is a separate code base.

```
claim -> BUILDING  build_plan.py --src (generic route) -> check_rules.py --job (reported) -> blender/build_scene.py
      -> LIGHTING  blender/lighting.py (sun study) -> bake.py unwrap -> bake.py bake day [evening]
      -> PACKING   tools/pack_assets.mjs -> checks (30 MB, 4.4 MB per file, path rules) -> PUT every file -> done
any error -> fail (reason + last 1800 characters of the job log)
```

Auto-trace jobs (`kind: "TRACE"`, the project page's "Auto-trace my plan") take seconds and no Blender:

```
claim -> GET image -> tools/auto_trace.py (OCR, as a WALK_PY subprocess, 10 min cap) -> POST /api/worker/jobs/<id>/trace {trace, report}
any error (unreadable image, no walls found, web app refused the draft) -> fail (short reason, no log tail)
```

The web app saves the draft as the version's trace and nothing is built or committed; the owner reviews it in the editor.

Where things go: `worker/jobs/<job id>/` holds `plan_src.json`, `intake.json`, `plan.json`, `build.log`,
`timings.json`, `out/` (Blender; deleted after a job unless `--keep`) and `bundle/`.

## Run it on a laptop (Linux or macOS)

Once, from the repo root:

```bash
git lfs install && git lfs pull
python3 -m venv .venv && .venv/bin/pip install pillow numpy scipy opencv-python-headless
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

`--fast` (v1 default to use on a CPU): day light only, 16 samples, 1024 px lightmaps; about 1.5 min for a 3 to 10
room house on 4 CPU cores. Without `--fast`: day and evening, 64 samples, 2048 px lightmaps (several times longer; use a GPU).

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
python3 worker/test_fake_api.py           # HTTP contract against a stub web app (stand-in build, seconds)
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
