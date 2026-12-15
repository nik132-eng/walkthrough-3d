"""One command from a floor-plan image to a walkable house bundle, offline and deterministic (no AI service, LLM or
cloud call: OpenCV rules plus the bundled RapidOCR model, then this repo's own build scripts).

usage: python3 tools/plan2house.py PLAN.png --out DIR [--fast] [--px-per-m N | --known-dim X0,Y0,X1,Y1,METRES]
                                   [--style warm|cool|natural] [--mode scan|photo]

Steps (one progress line each, the worker's progress_line/fmt_dur):
  trace    tools/auto_trace.py -> DIR/plan_src.json, DIR/report.json, DIR/overlay.png (every class colour-coded)
  checked  DIR/captured.txt: what was captured from the drawing and what was not found (also printed)
  build    worker/run.py's Job, as `worker/run.py --local` runs it: build_plan (generic route: furniture drawn in the plan
           replaces the room templates), check_rules (reported), then Blender (scene, sun, unwrap, bake) and packing
           into DIR/bundle/ (the files the web app would get). --fast: one 16-sample day bake.
Without Blender's Python (WALK_BPY or .venv-bpy with bpy), it stops cleanly after plan.json and the rule check
(DIR/work/plan.json) and says how to finish on a machine that has it; exit code 3.
Exit codes: 0 bundle built, 2 the image could not be read or held no walls, 3 stopped before Blender (no bpy), 1 failure.
"""
import argparse
import json
import pathlib
import shutil
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "worker"))
import run as W  # noqa: E402  (worker/run.py: Job, progress_line, fmt_dur, PY, BPY)

W.STEP_LABEL.setdefault("trace", "reading the drawing")
W.STEP_LABEL.setdefault("checked", "listing what was captured")
W.STEP_EXPECT.setdefault("trace", 8)
W.STEP_EXPECT.setdefault("checked", 1)


def has_bpy():
    try:
        p = subprocess.run([W.BPY, "-c", "import bpy"], capture_output=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return p.returncode == 0


def checklist_text(report):
    rows = report.get("captured") or []
    got = [r for r in rows if r["status"] == "captured"]
    unsure = [r for r in rows if r["status"] == "unsure"]
    miss = [r for r in rows if r["status"] == "not found"]
    out = ["Captured from your drawing:"]
    out += [f"  [x] {r['item']}: {r['found']}" + (f" ({r['note']})" if r.get("note") else "") for r in got]
    if unsure:
        out.append("Seen but unsure (in the report, not drawn in 3D):")
        out += [f"  [?] {r['item']}: {r['low']} unsure" for r in unsure]
    out.append("Not found (not drawn, or missed: check the drawing and add them in the editor):")
    out += [f"  [ ] {r['item']}" for r in miss] or ["  (nothing)"]
    conf = report.get("confidence") or {}
    if conf:
        out.append(f"Confidence {conf.get('overall', conf.get('score', '?'))}" + ("; review carefully" if conf.get("needs_manual") else ""))
    return "\n".join(out)


def write_living(work, out):
    """The resident audit of the built plan (tools/audit_living.py): DIR/living.md (the walk, item by item) and living.png."""
    try:
        sys.path.insert(0, str(ROOT / "tools"))
        import audit_living as AL
        plan = json.loads((work / "plan.json").read_text())
        g, rep, _ = AL.audit(plan)
        (out / "living.md").write_text(AL.narrative(plan, rep))
        if rep.get("summary"):
            AL.draw(plan, g, rep, str(out / "living.png"))
        s = rep.get("summary") or {}
        print(f"  living: {len(rep['errors'])} errors, {len(rep['warnings'])} warnings: {out / 'living.md'}"
              + (f" ({s.get('rooms_reachable')}/{s.get('rooms')} rooms, {s.get('items_usable')}/{s.get('items')} pieces usable)" if s else ""), flush=True)
    except Exception as e:                                  # a report, never a reason to stop the build
        print(f"  living audit skipped: {e}", flush=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("image")
    ap.add_argument("--out", required=True, help="output folder")
    ap.add_argument("--fast", action="store_true", help="one quick day bake (16 samples) instead of day + evening")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--px-per-m", type=float, help="known scale in image pixels per metre")
    g.add_argument("--known-dim", help="X0,Y0,X1,Y1,METRES: two image points and the real length between them")
    ap.add_argument("--style", default="warm", choices=("warm", "cool", "natural"))
    ap.add_argument("--mode", choices=("scan", "photo"), help="skip the scan/photo decision")
    ap.add_argument("--gpu", action="store_true", help="bake on the GPU (CYCLES_DEVICE)")
    a = ap.parse_args(argv)
    img = pathlib.Path(a.image)
    if not img.is_file():
        print(f"plan2house: {img}: no such file", file=sys.stderr)
        return 2
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    bpy_ok = has_bpy()
    order = ["trace", "checked", "plan", "rules"] + (["scene", "sun", "unwrap", "bake_day"] + ([] if a.fast else ["bake_evening"]) + ["pack"]
                                                     if bpy_ok else [])
    expect = dict(W.STEP_EXPECT)
    if a.fast:
        expect["bake_day"] = 90
    times = {}
    t_all = time.time()

    def step(name):
        print(W.progress_line(order, expect, times, name, 0.0), flush=True)
        return time.time()

    # 1. trace
    t = step("trace")
    cmd = [W.PY, str(ROOT / "tools/auto_trace.py"), str(img), "--out", str(out / "plan_src.json"), "--report", str(out / "report.json"),
           "--debug-overlay", str(out / "overlay.png")]
    if a.px_per_m:
        cmd += ["--px-per-m", str(a.px_per_m)]
    if a.known_dim:
        cmd += ["--known-dim", a.known_dim]
    if a.mode:
        cmd += ["--mode", a.mode]
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    (out / "trace.log").write_text(p.stdout[-20000:] + p.stderr[-20000:])
    if p.returncode != 0:
        lines = [x for x in p.stderr.strip().splitlines() if x.strip()] or [f"exit {p.returncode}"]
        print(f"plan2house: the drawing could not be read: {lines[-1]}", file=sys.stderr)
        return 2 if p.returncode == 2 else 1
    doc = json.loads((out / "plan_src.json").read_text())
    report = json.loads((out / "report.json").read_text())
    times["trace"] = round(time.time() - t, 1)
    if not doc.get("walls"):
        print("plan2house: no walls found (walls must be drawn as two parallel lines); trace this plan by hand", file=sys.stderr)
        return 2
    c = report.get("counts", {})
    print(f"  traced in {W.fmt_dur(times['trace'])}: " + ", ".join(f"{v} {k}" for k, v in c.items()) +
          f"; scale {report.get('scale', {}).get('px_per_m')} px/m from {report.get('scale', {}).get('source')}", flush=True)
    for w in report.get("warnings", []):
        print(f"  warning: {w}", flush=True)

    # 2. captured / not found
    t = step("checked")
    text = checklist_text(report)
    (out / "captured.txt").write_text(text + "\n")
    print("\n".join("  " + x for x in text.splitlines()), flush=True)
    times["checked"] = round(time.time() - t, 1)

    # 3. build with the worker's own pipeline (worker/run.py --local)
    work = out / "work"
    if work.exists():
        shutil.rmtree(work)
    image = work / ("plan" + img.suffix)
    work.mkdir(parents=True)
    shutil.copyfile(img, image)
    J = W.Job(work, doc, {"stylePreset": a.style}, image, fast=a.fast, gpu=a.gpu, notify=lambda s, m: None)
    J.times = times
    J.expect = expect
    J.order = order
    try:
        if not bpy_ok:
            J.prepare()
            for name, cmd in (("plan", [W.PY, "tools/build_plan.py", "--src", work / "plan_src.json", "--out", work / "plan.json", "--style", a.style]),
                              ("rules", [W.PY, "tools/check_rules.py", "--job", work / "plan.json"])):
                J.run(name, cmd, ok=(0, 1) if name == "rules" else (0,))   # prints its own "[step n/N]" line
            plan = json.loads((work / "plan.json").read_text())
            drawn = sum(1 for f in plan["furniture"] if f.get("from_drawing"))
            write_living(work, out)
            print(f"  plan.json: {len(plan['rooms'])} rooms, {len(plan['furniture'])} pieces ({drawn} from the drawing), "
                  f"{len(plan.get('stairs', []))} stair flights, {len(plan.get('columns', []))} columns, "
                  f"{len(plan.get('projections', []))} projections", flush=True)
            print(f"\nStopped before the 3D build: Blender's Python (bpy) was not found at {W.BPY}.\n"
                  f"Done so far: {out / 'plan_src.json'}, {out / 'overlay.png'}, {out / 'captured.txt'}, {work / 'plan.json'} "
                  f"({W.fmt_dur(time.time() - t_all)}).\n"
                  "To finish on a machine with Blender's Python (WALK_BPY=/path/to/python or .venv-bpy/):\n"
                  f"  python worker/run.py --local {out / 'plan_src.json'} --out {out / 'bundle'}" + (" --fast" if a.fast else ""),
                  flush=True)
            return 3
        files = J.build()
    except W.JobError as e:
        print(f"plan2house: {e} (log: {work / 'build.log'})", file=sys.stderr)
        return 1
    write_living(work, out)
    bundle = out / "bundle"
    if bundle.exists():
        shutil.rmtree(bundle)
    bundle.mkdir(parents=True)
    for rel, src in files:
        (bundle / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, bundle / rel)
    print(f"[{'#' * 20}] 100%  done in {W.fmt_dur(time.time() - t_all)}: {bundle} ({len(files)} files)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
