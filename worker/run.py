"""Build worker for the self-serve SaaS: turns a traced plan_src.json into a walkable, baked bundle.

  python worker/run.py --api https://APP --once|--loop [--fast]     env WORKER_TOKEN (Bearer token of the web app)
  python worker/run.py --local trace.json --out DIR [--intake intake.json] [--image plan.png] [--fast]

Pipeline per job (each stage runs this repo's own scripts in a fresh work folder, worker/jobs/<id>/ by default):
  BUILDING  plan_src.json -> tools/build_plan.py --src (generic route) -> plan.json; tools/check_rules.py --job (reported,
            not fatal); blender/textures.py once per machine; blender/build_scene.py
  LIGHTING  blender/lighting.py (sun study), blender/bake.py unwrap, bake day (--fast: 16 samples, CPU, 1024 px lightmaps;
            else day + evening, 64 samples, 2048 px; --gpu with CYCLES_DEVICE=CUDA|OPTIX|HIP|METAL)
  PACKING   tools/pack_assets.mjs into bundle/; payload <= 30 MB; every bundle file PUT to the web app; done
Any exception posts `fail` with the tail of the job log. HTTP contract: the SaaS contract (worker HTTP API).

A job of kind TRACE ("Auto-trace my plan") is much smaller: GET the plan image -> tools/auto_trace.py (OCR on, its own
process under WALK_PY, seconds, no Blender) -> POST /api/worker/jobs/<id>/trace {trace, report}; the web app saves the draft
as the version's trace and nothing is built or committed. Failures go to the same fail route.

Interpreters: WALK_PY (numpy/scipy/pillow; default .venv/bin/python, else this Python), WALK_BPY (bpy; default
.venv-bpy/bin/python), NODE (default node). Python 3.11 stdlib only.
"""
import argparse
import datetime
import json
import mimetypes
import os
import pathlib
import re
import shutil
import subprocess
import sys
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
PAYLOAD_MAX = 30e6
FILE_MAX = 4_400_000                  # web app: per-file upload cap (same as the admin upload)
SEGMENT = re.compile(r"^(?!\.+$)[A-Za-z0-9._-]{1,120}$")    # web app: path rules of a house file (apps/web/src/lib/access.ts)
STAGE_TIMEOUT = 2.5 * 3600            # the web app re-queues a job claimed more than 3 h ago
LOG_TAIL = 1800
TRACE_TIMEOUT = 600                   # auto_trace takes 1-3 s per plan (plus OCR model load); a hung one is killed


def _py(env, default):
    p = os.environ.get(env)
    if p:
        return p
    d = ROOT / default
    return str(d) if d.exists() else sys.executable


PY = _py("WALK_PY", ".venv/bin/python")
BPY = _py("WALK_BPY", ".venv-bpy/bin/python")
NODE = os.environ.get("NODE", "node")


class JobError(Exception):
    """A failure to report to the user (message is shown on the project page)."""


# ------------------------------------------------------------------------------------------------ HTTP client
class Api:
    def __init__(self, base, token, timeout=60):
        self.base, self.token, self.timeout = base.rstrip("/"), token, timeout

    def req(self, method, path, body=None, ctype="application/json", tries=3):
        data = json.dumps(body).encode() if isinstance(body, (dict, list)) else body
        for k in range(tries):
            r = urllib.request.Request(self.base + path, data=data, method=method,
                                       headers={"Authorization": f"Bearer {self.token}", "Content-Type": ctype,
                                                "User-Agent": "walkthrough-worker/1"})
            try:
                with urllib.request.urlopen(r, timeout=self.timeout) as resp:
                    raw = resp.read()
                    return resp.status, raw, resp.headers.get("Content-Type", "")
            except urllib.error.HTTPError as e:
                raw = e.read()
                if e.code >= 500 and k < tries - 1:
                    time.sleep(2 * (k + 1))
                    continue
                return e.code, raw, e.headers.get("Content-Type", "")
            except (urllib.error.URLError, TimeoutError, ConnectionError):
                if k == tries - 1:
                    raise
                time.sleep(2 * (k + 1))

    def json(self, method, path, body=None):
        code, raw, _ = self.req(method, path, body if body is not None else {})
        if code >= 300:
            raise RuntimeError(f"{method} {path} -> HTTP {code}: {raw[:300].decode(errors='replace')}")
        return json.loads(raw) if raw else {}

    def claim(self):
        code, raw, _ = self.req("POST", "/api/worker/jobs/claim", {})
        if code == 204:
            return None
        if code != 200:
            raise RuntimeError(f"claim -> HTTP {code}: {raw[:300].decode(errors='replace')}")
        return json.loads(raw)["job"]

    def image(self, jid):
        """(bytes, content type), or None when the project has no image (404)."""
        code, raw, ctype = self.req("GET", f"/api/worker/jobs/{q(jid)}/image", None)
        if code == 404:
            return None
        if code != 200:
            raise RuntimeError(f"image -> HTTP {code}")
        return raw, ctype

    def status(self, jid, status, message=""):
        return self.json("POST", f"/api/worker/jobs/{q(jid)}/status", {"status": status, "message": message[:500]})

    def put_file(self, jid, rel, path):
        ctype = mimetypes.guess_type(path.name)[0] or {".ktx2": "image/ktx2", ".glb": "model/gltf-binary", ".webp": "image/webp"}.get(path.suffix, "application/octet-stream")
        code, raw, _ = self.req("PUT", f"/api/worker/jobs/{q(jid)}/files/{'/'.join(q(p) for p in rel.split('/'))}", path.read_bytes(), ctype)
        if code >= 300:
            raise RuntimeError(f"upload {rel} -> HTTP {code}: {raw[:300].decode(errors='replace')}")

    def done(self, jid):
        """{"ok": true, ...}, or {"missing": [...]} when the web app answers 422 (files it did not get; the job stays running)."""
        code, raw, _ = self.req("POST", f"/api/worker/jobs/{q(jid)}/done", {})
        body = json.loads(raw) if raw else {}
        if code == 422 and isinstance(body.get("missing"), list):
            return {"missing": body["missing"]}
        if code >= 300:
            raise RuntimeError(f"done -> HTTP {code}: {raw[:300].decode(errors='replace')}")
        return body

    def trace(self, jid, doc, report):
        """POST the auto-trace draft; JobError with the web app's reason when it refuses (409: plan changed, published)."""
        code, raw, _ = self.req("POST", f"/api/worker/jobs/{q(jid)}/trace", {"trace": doc, "report": report})
        if 400 <= code < 500:
            try:
                why = str(json.loads(raw).get("error"))[:300]
            except (ValueError, AttributeError):
                why = f"HTTP {code}"
            raise JobError(f"the draft was not saved: {why}")
        if code >= 300:
            raise RuntimeError(f"trace -> HTTP {code}: {raw[:300].decode(errors='replace')}")
        return json.loads(raw) if raw else {}

    def fail(self, jid, error):
        return self.json("POST", f"/api/worker/jobs/{q(jid)}/fail", {"error": error[-2000:]})


def q(s):
    return urllib.parse.quote(str(s), safe="")


mimetypes.add_type("image/ktx2", ".ktx2")
mimetypes.add_type("model/gltf-binary", ".glb")
mimetypes.add_type("image/webp", ".webp")


# ------------------------------------------------------------------------------------------------ pipeline
class Job:
    def __init__(self, workdir, trace, intake, image=None, fast=True, gpu=False, notify=None):
        self.dir = pathlib.Path(workdir)
        self.trace, self.intake, self.image = trace, dict(intake or {}), image
        self.fast, self.gpu = fast, gpu
        self.notify = notify or (lambda status, msg: None)
        self.log_path = self.dir / "build.log"
        self.times = {}

    def log(self, text):
        with self.log_path.open("a") as f:
            f.write(text if text.endswith("\n") else text + "\n")
        print(text.rstrip("\n"), flush=True)

    def tail(self, n=LOG_TAIL):
        t = self.log_path.read_text(errors="replace") if self.log_path.exists() else ""
        return t[-n:]

    def run(self, name, cmd, env=None, ok=(0,), timeout=STAGE_TIMEOUT):
        t = time.time()
        self.log(f"$ {' '.join(str(c) for c in cmd)}")
        e = dict(os.environ, **(env or {}))
        with self.log_path.open("a") as f:
            p = subprocess.run([str(c) for c in cmd], cwd=ROOT, env=e, stdout=f, stderr=subprocess.STDOUT, timeout=timeout)
        dt = time.time() - t
        self.times[name] = round(self.times.get(name, 0) + dt, 1)
        self.log(f"[{name}] exit {p.returncode} in {dt:.1f}s")
        if p.returncode not in ok:
            raise JobError(f"{name} failed (exit {p.returncode})")
        return p.returncode

    def prepare(self):
        self.dir.mkdir(parents=True, exist_ok=True)
        self.log_path.write_text("")
        doc = json.loads(json.dumps(self.trace))
        if not isinstance(doc, dict) or not doc.get("rooms"):
            raise JobError("the trace has no rooms: trace at least one room before building")
        # room type: the trace's rooms[].type (owner set it) wins, then intake.rooms, then build_plan infers it from the name
        types = self.intake.get("roomTypes") or self.intake.get("rooms") or {}
        if isinstance(types, list):                       # [{id, type}] as the intake form sends them
            types = {r.get("id"): r.get("type") for r in types if isinstance(r, dict)}
        for r in doc["rooms"]:
            t = types.get(r.get("id"))
            if t in ("bedroom", "living", "kitchen", "dining", "toilet", "pooja", "wash", "lobby", "verandah", "other") and not r.get("type"):
                r["type"] = t
        if self.image:
            doc["image"] = self.image.name
        doc.pop("$schema", None)
        (self.dir / "plan_src.json").write_text(json.dumps(doc, indent=1))
        intake = dict(self.intake)
        # the owner's "Build my walkthrough" (after reviewing the trace and its 3D preview) is the job's sign-off
        intake.setdefault("signedOff", datetime.date.today().isoformat())
        if not intake["signedOff"]:
            intake["signedOff"] = datetime.date.today().isoformat()
        (self.dir / "intake.json").write_text(json.dumps(intake, indent=1))

    def build(self):
        d = self.dir
        t0 = time.time()
        self.prepare()
        style = self.intake.get("stylePreset") or "warm"
        self.notify("BUILDING", "Building the 3D plan")
        self.run("plan", [PY, "tools/build_plan.py", "--src", d / "plan_src.json", "--out", d / "plan.json", "--style", style])
        plan = json.loads((d / "plan.json").read_text())
        if not plan.get("rooms"):
            raise JobError("the plan has no rooms")
        rc = self.run("rules", [PY, "tools/check_rules.py", "--job", d / "plan.json"], ok=(0, 1))
        if rc:
            self.log("design rules: some checks fail (reported, not fatal); see above")
        env = {"WALK_PLAN": str(d / "plan.json"), "WALK_OUT": str(d / "out"), "WALK_INTAKE": str(d / "intake.json")}
        if not (ROOT / "blender/out/tex/tile_beige.png").exists():
            self.run("textures", [BPY, "blender/textures.py"])
        self.run("scene", [BPY, "blender/build_scene.py"], env)
        self.notify("LIGHTING", "Lighting the rooms (light bake)")
        self.run("sun", [BPY, "blender/lighting.py"], env)
        self.run("unwrap", [BPY, "blender/bake.py", "unwrap"], env)
        dev = [] if self.gpu else ["--cpu"]
        if self.fast:
            self.run("bake_day", [BPY, "blender/bake.py", "bake", "day", *dev, "--samples=16", "--res=1024"], env)
        else:
            self.run("bake_day", [BPY, "blender/bake.py", "bake", "day", *dev, "--samples=64"], env)
            self.run("bake_evening", [BPY, "blender/bake.py", "bake", "evening", *dev, "--samples=64"], env)
        self.notify("PACKING", "Packing for phones")
        bundle = d / "bundle"
        if bundle.exists():
            shutil.rmtree(bundle)
        self.run("pack", [NODE, "tools/pack_assets.mjs"], {"PACK_SRC": str(d / "out"), "PACK_DST": str(bundle), "PACK_PLAN": str(d / "plan.json")})
        files = self.bundle_files()
        self.check_bundle(files)
        self.times["total_build"] = round(time.time() - t0, 1)
        (d / "timings.json").write_text(json.dumps(self.times, indent=1))
        self.log("timings: " + json.dumps(self.times))
        return files

    def check_bundle(self, files):
        """What the web app would refuse (payload, per-file cap, path rules) or need (the contract's files)."""
        bundle = self.dir / "bundle"
        size = sum(p.stat().st_size for _, p in files)
        self.log(f"bundle: {len(files)} files, {size / 1e6:.2f} MB")
        if size > PAYLOAD_MAX:
            raise JobError(f"bundle is {size / 1e6:.1f} MB, over the {PAYLOAD_MAX / 1e6:.0f} MB phone budget")
        for rel, p in files:                      # the web app refuses these; fail here with a clear message instead
            if p.stat().st_size > FILE_MAX:
                raise JobError(f"bundle file {rel} is {p.stat().st_size / 1e6:.2f} MB, over the {FILE_MAX / 1e6:.1f} MB upload limit per file")
            parts = rel.split("/")
            if len(parts) > 4 or not all(SEGMENT.match(x) for x in parts):
                raise JobError(f"bundle file name not allowed by the web app: {rel}")
        for need in ("assets.json", "house.glb", "plan.json", "materials.json", "lightmaps.json"):
            if not (bundle / need).exists():
                raise JobError(f"bundle lacks {need}")

    def bundle_files(self):
        b = self.dir / "bundle"
        return sorted((p.relative_to(b).as_posix(), p) for p in b.rglob("*") if p.is_file())


# ------------------------------------------------------------------------------------------------ auto-trace
def auto_trace(image, work):
    """Draft plan_src.json and report for a plan image: tools/auto_trace.py with OCR, in its own process (WALK_PY has
    OpenCV and rapidocr; the Python running this script may be a bare 3.11). JobError with a short reason on failure."""
    draft, report = work / "draft.json", work / "report.json"
    try:
        p = subprocess.run([PY, "tools/auto_trace.py", str(image), "--out", str(draft), "--report", str(report)],
                           cwd=ROOT, capture_output=True, text=True, timeout=TRACE_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise JobError(f"auto-trace took longer than {TRACE_TIMEOUT // 60} minutes")
    (work / "build.log").write_text(p.stdout[-20000:] + p.stderr[-20000:])
    if p.returncode != 0:
        lines = [x for x in p.stderr.strip().splitlines() if x.strip()] or [f"exit {p.returncode}"]
        why = lines[-1].replace(f"auto_trace: {image}: ", "").replace(str(image), "plan image")   # no local paths for the owner
        raise JobError(f"auto-trace could not read the plan: {why}" if p.returncode == 2 else f"auto-trace failed: {why}")
    doc, rep = json.loads(draft.read_text()), json.loads(report.read_text())
    doc.pop("$schema", None)                     # the trace API's documents carry neither (image = the stored file)
    doc.pop("image", None)
    if rep.get("photo"):
        # the draft's pixels are those of the straightened working image (report photo.H), not of the uploaded photo,
        # which is what the editor shows under it: say so until the web app can store the straightened image
        rep.setdefault("warnings", []).insert(0, "Traced from a photo: the draft is drawn on a straightened copy, so in the "
                                                 "editor it will not sit exactly on your photo. Check sizes, not positions on the image.")
    if not doc.get("walls"):
        warn = "; ".join(rep.get("warnings") or []) or "no walls found"
        raise JobError(f"auto-trace found no walls ({warn}). It needs walls drawn as two parallel lines; trace this plan by hand")
    return doc, rep


def run_trace_job(api, job, work):
    """kind TRACE: image -> auto_trace -> POST trace. Never uploads files or calls done (no house version is built)."""
    jid = job["id"]
    t = time.time()
    try:
        got = api.image(jid)
        if got is None:
            raise JobError("the project has no plan image: upload it, then press Auto-trace again")
        raw, ctype = got
        ext = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}.get(ctype.split(";")[0].strip(), ".img")
        image = work / f"plan{ext}"
        image.write_bytes(raw)
        doc, rep = auto_trace(image, work)
        res = api.trace(jid, doc, rep)
        c = rep.get("counts", {})
        print(f"job {jid} auto-trace done in {time.time() - t:.1f}s ({res.get('status')}): {c.get('walls')} walls, {c.get('doors')} doors, "
              f"{c.get('windows')} windows, {c.get('rooms')} rooms; scale {rep.get('scale', {}).get('source')}; "
              f"confidence {(rep.get('confidence') or {}).get('score')}{' (photo)' if rep.get('photo') else ''}", flush=True)
        return True
    except Exception as e:
        msg = str(e) if isinstance(e, JobError) else f"{type(e).__name__}: {e}"
        print(f"job {jid} auto-trace failed: {msg}", flush=True)
        if not isinstance(e, JobError):
            traceback.print_exc()
        try:
            api.fail(jid, msg[:1000])
        except Exception as e2:
            print(f"job {jid}: could not post fail: {e2}", flush=True)
        return False


# ------------------------------------------------------------------------------------------------ modes
def run_remote_job(api, job, args):
    jid = job["id"]
    work = pathlib.Path(args.workdir) / str(jid)
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    if job.get("kind") == "TRACE":
        return run_trace_job(api, job, work)
    image = None
    if job.get("hasImage"):
        try:
            got = api.image(jid)
            if got is None:
                raise LookupError("the project has no plan image (404)")
            raw, ctype = got
            ext = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}.get(ctype.split(";")[0].strip(), ".img")
            image = work / f"plan{ext}"
            image.write_bytes(raw)
        except Exception as e:                       # the image is reference only; the build uses the trace
            print(f"job {jid}: plan image not downloaded ({e}); building from the trace", flush=True)

    def notify(status, msg):
        api.status(jid, status, msg)
        J.log(f"status {status}: {msg}")

    J = Job(work, job.get("trace"), job.get("intake"), image, fast=args.fast, gpu=args.gpu, notify=notify)
    try:
        files = J.build()
        t = time.time()
        for rel, p in files:
            api.put_file(jid, rel, p)
        J.times["upload"] = round(time.time() - t, 1)
        J.log(f"uploaded {len(files)} files in {J.times['upload']}s")
        res = api.done(jid)
        if res.get("missing"):                    # 422: re-upload what the web app lacks, retry done once
            J.log(f"done: web app misses {res['missing']}; uploading them again")
            by = dict(files)
            for rel in res["missing"]:
                if rel not in by:
                    raise JobError(f"web app wants {rel}, which the bundle does not have")
                api.put_file(jid, rel, by[rel])
            res = api.done(jid)
            if res.get("missing"):
                raise JobError(f"web app still misses {res['missing']} after a second upload")
        J.log(f"job {jid} done ({res.get('status', 'ok')}): " + json.dumps(J.times))
        if not args.keep:
            for sub in ("out",):
                shutil.rmtree(work / sub, ignore_errors=True)
        return True
    except Exception as e:
        msg = str(e) if isinstance(e, JobError) else f"{type(e).__name__}: {e}"
        J.log(traceback.format_exc())
        try:
            api.fail(jid, f"{msg}\n--- log tail ---\n{J.tail()}")
        except Exception as e2:
            print(f"job {jid}: could not post fail: {e2}", flush=True)
        return False


def remote(args):
    token = os.environ.get("WORKER_TOKEN", "")
    if len(token) < 16:                       # the web app answers 401 to every call with a shorter token
        sys.exit("WORKER_TOKEN is not set or shorter than 16 characters (the web app refuses it)")
    api = Api(args.api, token)
    while True:
        try:
            job = api.claim()
        except Exception as e:
            print(f"claim failed: {e}", flush=True)
            job = None
            if args.once:
                return 1
        if job:
            print(f"claimed {job.get('kind', 'BUILD')} job {job['id']} ({job.get('slug')} v{job.get('version')})", flush=True)
            ok = run_remote_job(api, job, args)
            if args.once:
                return 0 if ok else 1
            continue
        if args.once:
            print("no job queued", flush=True)
            return 0
        time.sleep(args.poll)


def local(args):
    trace = json.loads(pathlib.Path(args.local).read_text())
    intake = json.loads(pathlib.Path(args.intake).read_text()) if args.intake else {"stylePreset": "warm"}
    work = pathlib.Path(args.workdir) / ("local-" + pathlib.Path(args.local).stem)
    if work.exists():
        shutil.rmtree(work)
    image = None
    if args.image:
        work.mkdir(parents=True, exist_ok=True)
        image = work / ("plan" + pathlib.Path(args.image).suffix)
        shutil.copyfile(args.image, image)
    J = Job(work, trace, intake, image, fast=args.fast, gpu=args.gpu, notify=lambda s, m: print(f"status {s}: {m}", flush=True))
    files = J.build()
    out = pathlib.Path(args.out)
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(work / "bundle", out)
    print(f"bundle: {out} ({len(files)} files); work folder {work}; timings {json.dumps(J.times)}")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="walkthrough build worker")
    ap.add_argument("--api", help="web app base URL, e.g. https://app.example.com")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--once", action="store_true", help="claim at most one job, then exit")
    g.add_argument("--loop", action="store_true", help="keep polling for jobs")
    ap.add_argument("--local", help="build this plan_src.json without the web app")
    ap.add_argument("--out", help="--local: folder for the bundle")
    ap.add_argument("--intake", help="--local: intake.json (stylePreset, rooms types)")
    ap.add_argument("--image", help="--local: plan image (reference only)")
    ap.add_argument("--fast", action="store_true", help="day bake only, 16 samples, 1024 px lightmaps (v1 default on CPU)")
    ap.add_argument("--gpu", action="store_true", help="bake on the GPU (set CYCLES_DEVICE=CUDA|OPTIX|HIP|METAL)")
    ap.add_argument("--keep", action="store_true", help="keep the Blender output folder after a job")
    ap.add_argument("--workdir", default=str(ROOT / "worker/jobs"), help="where job folders go")
    ap.add_argument("--poll", type=float, default=15.0, help="--loop: seconds between claims when idle")
    a = ap.parse_args(argv)
    if a.local:
        if not a.out:
            ap.error("--local needs --out")
        return local(a)
    if not a.api or not (a.once or a.loop):
        ap.error("give --api URL with --once or --loop, or --local trace.json --out DIR")
    return remote(a)


if __name__ == "__main__":
    sys.exit(main())
