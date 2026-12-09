"""Build worker: turns a traced plan_src.json into a walkable, baked bundle. Meant to run on the admin's own machine.

  worker/start.sh                                                   checks the machine (doctor.py), then --loop (Mac/Linux)
  python worker/run.py --api https://APP --once|--loop|--drain [--fast]     env WORKER_TOKEN (Bearer token of the web app)
  python worker/run.py --local trace.json --out DIR [--intake intake.json] [--image plan.png] [--fast]

Pipeline per job (each stage runs this repo's own scripts in a fresh work folder, worker/jobs/<id>/ by default):
  BUILDING  plan_src.json -> tools/build_plan.py --src (generic route) -> plan.json; tools/check_rules.py --job (reported,
            not fatal); blender/textures.py once per machine; blender/build_scene.py
  LIGHTING  blender/lighting.py (sun study), blender/bake.py unwrap, bake day (--fast: 16 samples, CPU, 1024 px lightmaps;
            else day + evening, 64 samples, 2048 px; --gpu with CYCLES_DEVICE=CUDA|OPTIX|HIP|METAL)
  PACKING   tools/pack_assets.mjs into bundle/; only the packed outputs (house.glb, *.ktx2, lightmap previews, plan.json and
            the viewer's json files) are kept; payload <= 30 MB; the bundle moves to the outbox; every file PUT; done

Never losing a finished build: a packed bundle sits in worker/outbox/<job id>/ with a manifest of what was uploaded until
the web app accepts `done`. Network errors are retried with backoff; when the web app stays unreachable, the bundle stays
in the outbox and is delivered on the next loop (or reused when the same job is claimed again after a requeue).
Ctrl-C (or SIGTERM): the running step is stopped and the claimed job goes back to the queue (`release`; an older web app
without it gets `fail` with a "press Retry" message). A second Ctrl-C exits at once.
While a job runs, a heartbeat tells the web app the worker is alive; if the web app says the job is no longer running
(an admin failed it, or it was requeued), the build stops.

A job of kind TRACE ("Auto-trace my plan") is much smaller: GET the plan image -> tools/auto_trace.py (OCR on, its own
process under WALK_PY, seconds, no Blender) -> POST /api/worker/jobs/<id>/trace {trace, report}.

Logs: worker/jobs/<id>/build.log while a job runs; a copy per finished job in worker/logs/ (newest 200 kept).
Interpreters: WALK_PY (numpy/scipy/pillow/opencv/rapidocr; default .venv/bin/python, else this Python), WALK_BPY (bpy;
default .venv-bpy/bin/python), NODE (default node). Python 3.10+ stdlib only.
"""
import argparse
import datetime
import hashlib
import http.client
import json
import mimetypes
import os
import pathlib
import random
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
PAYLOAD_MAX = 30e6                    # phone budget for one house (AGENTS.md rule 4)
FILE_MAX = 4_400_000                  # web app: per-file upload cap (same as the admin upload)
SEGMENT = re.compile(r"^(?!\.+$)[A-Za-z0-9._-]{1,120}$")    # web app: path rules of a house file (apps/web/src/lib/access.ts)
# the only files that leave this machine: what tools/pack_assets.mjs writes for the viewer (no .blend, no raw PNG lightmaps)
UPLOAD_ALLOW = re.compile(r"^(assets\.json|house\.glb|plan\.json|materials\.json|lightmaps\.json"
                          r"|lm/[A-Za-z0-9._-]+\.(ktx2|webp)|tex/[A-Za-z0-9._-]+\.ktx2)$")
NEED = ("assets.json", "house.glb", "plan.json", "materials.json", "lightmaps.json")
STAGE_TIMEOUT = 2.5 * 3600            # the web app re-queues a job claimed more than 3 h ago
LOG_TAIL = 1800
TRACE_TIMEOUT = 600                   # auto_trace takes 1-3 s per plan (plus OCR model load); a hung one is killed
BACKOFF = float(os.environ.get("WORKER_BACKOFF", "2"))        # seconds; doubles per retry, capped at BACKOFF_MAX
BACKOFF_MAX = float(os.environ.get("WORKER_BACKOFF_MAX", "60"))
HEARTBEAT = float(os.environ.get("WORKER_HEARTBEAT", "60"))   # seconds between heartbeats while a job runs
OUTBOX_DAYS = 14                      # an undelivered bundle whose job never comes back is dropped after this
KEEP_LOGS = 200
STOP = threading.Event()              # set by the first Ctrl-C / SIGTERM


def _py(env, *defaults):
    p = os.environ.get(env)
    if p:
        return p
    for d in defaults:                # .venv/bin/python on Mac/Linux, .venv/Scripts/python.exe on Windows
        if (ROOT / d).exists():
            return str(ROOT / d)
    return sys.executable


PY = _py("WALK_PY", ".venv/bin/python", ".venv/Scripts/python.exe")
BPY = _py("WALK_BPY", ".venv-bpy/bin/python", ".venv-bpy/Scripts/python.exe")
NODE = os.environ.get("NODE", "node")


def say(msg):
    print(f"[{datetime.datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


# Typical seconds per step on a laptop CPU (from real runs); only used for the progress bar and the time left.
STEP_EXPECT = {"textures": 10, "plan": 3, "rules": 1, "scene": 2, "sun": 2, "unwrap": 8,
               "bake_day": 400, "bake_evening": 430, "pack": 40}
STEP_LABEL = {"textures": "making textures", "plan": "building the 3D plan", "rules": "checking the design rules",
              "scene": "building the 3D scene", "sun": "sun study", "unwrap": "unwrapping the lightmaps",
              "bake_day": "baking the day light (the slowest part)", "bake_evening": "baking the evening light (slow)",
              "pack": "packing for phones"}
SAMPLE_RE = re.compile(r"(?:Sample|Rendered|Path Tracing Tile)\s+(\d+)\s*/\s*(\d+)", re.I)


def fmt_dur(sec):
    sec = int(max(sec, 0))
    return f"{sec // 3600}h{sec % 3600 // 60:02d}m" if sec >= 3600 else f"{sec // 60}m{sec % 60:02d}s"


def progress_line(order, expect, times, name, elapsed, frac=None):
    """One status line: overall percent, step n/N, time spent in the step and a rough time left. Pure function (tested)."""
    exps = {n: expect.get(n, 30) for n in order}
    total = sum(exps.values()) or 1
    done = sum(times.get(n, exps[n]) for n in order[:order.index(name)]) if name in order else 0
    cur_exp = exps.get(name, 30)
    if frac is None:
        frac = min(elapsed / cur_exp, 0.97)
    frac = max(0.0, min(frac, 0.99))
    got = done + frac * cur_exp
    left = max(total - got, 0)
    if name in order and elapsed > cur_exp * 1.15 and frac >= 0.97:
        eta = "taking longer than usual, still working"
    else:
        eta = f"about {fmt_dur(left)} left"
    n = order.index(name) + 1 if name in order else 0
    pct = int(100 * got / total)
    bar = "#" * (pct // 5) + "." * (20 - pct // 5)
    return f"[{bar}] {pct:3d}%  step {n}/{len(order)} {STEP_LABEL.get(name, name)}: {fmt_dur(elapsed)} so far, {eta}"


TRACE_EXPECT = 20          # seconds: auto-trace on the plan image
UPLOAD_EXPECT = 150        # seconds: sending a ~7 MB bundle


def job_expect(job, fast, seen=None):
    """Rough seconds for one queued job. A BUILD this run already finished tells how fast this machine is."""
    if (job.get("kind") or "BUILD") == "TRACE":
        return TRACE_EXPECT
    if seen:
        return seen
    sec = sum(v for k, v in STEP_EXPECT.items() if k not in ("textures", "bake_evening" if fast else ""))
    return sec - (STEP_EXPECT["bake_day"] - 90 if fast else 0) + UPLOAD_EXPECT


def plan_text(jobs, fast):
    """The list shown before a --drain run starts: number, kind, project, rough time, and the total."""
    if not jobs:
        return "nothing is waiting"
    rows, total = [], 0
    for n, j in enumerate(jobs, 1):
        e = job_expect(j, fast)
        total += e
        what = "auto-trace" if (j.get("kind") or "BUILD") == "TRACE" else "build"
        rows.append(f"  {n:>2}. {what:<10} {str(j.get('slug')):<28} v{j.get('version')}   about {fmt_dur(e)}")
    return f"{len(jobs)} job(s) waiting, about {fmt_dur(total)} in all:\n" + "\n".join(rows)


def summary_text(done):
    """The list shown when --drain stops: every job with its result and the time it really took."""
    if not done:
        return "no jobs were run"
    rows = [f"  {n:>2}. {d['what']:<10} {d['slug']:<28} {'done  ' if d['ok'] else 'FAILED'}  {fmt_dur(d['sec'])}" for n, d in enumerate(done, 1)]
    ok = sum(1 for d in done if d["ok"])
    return f"{ok} of {len(done)} job(s) done, {fmt_dur(sum(d['sec'] for d in done))} in all:\n" + "\n".join(rows)


class JobError(Exception):
    """A failure to report to the user (message is shown on the project page)."""


class NetworkError(Exception):
    """The web app could not be reached (or kept answering 5xx) after every retry."""


class JobGone(Exception):
    """The web app says this job is no longer running (failed by an admin, requeued, finished): stop, report nothing."""


# ------------------------------------------------------------------------------------------------ HTTP client
NET_ERRORS = (urllib.error.URLError, TimeoutError, ConnectionError, http.client.HTTPException, OSError)


class Api:
    def __init__(self, base, token, timeout=60):
        self.base, self.token, self.timeout = base.rstrip("/"), token, timeout

    def req(self, method, path, body=None, ctype="application/json", tries=4, timeout=None):
        """(status, body bytes, content type). Network errors, 5xx and 429 are retried with exponential backoff and jitter;
        NetworkError after the last try. 4xx (other than 429) come back to the caller at once."""
        data = json.dumps(body).encode() if isinstance(body, (dict, list)) else body
        last = None
        for k in range(tries):
            if k:
                wait = min(BACKOFF_MAX, BACKOFF * 2 ** (k - 1)) * (0.75 + random.random() / 2)
                say(f"  retrying {method} {path} in {wait:.0f}s ({last})")
                time.sleep(wait)
            r = urllib.request.Request(self.base + path, data=data, method=method,
                                       headers={"Authorization": f"Bearer {self.token}", "Content-Type": ctype,
                                                "User-Agent": "walkthrough-worker/2"})
            try:
                with urllib.request.urlopen(r, timeout=timeout or self.timeout) as resp:
                    return resp.status, resp.read(), resp.headers.get("Content-Type", "")
            except urllib.error.HTTPError as e:
                raw = e.read()
                if e.code >= 500 or e.code == 429:
                    last = f"HTTP {e.code}"
                    continue
                return e.code, raw, e.headers.get("Content-Type", "")
            except NET_ERRORS as e:
                last = f"{type(e).__name__}: {e}"
        raise NetworkError(f"{method} {path}: web app not reachable after {tries} tries ({last})")

    def json(self, method, path, body=None, tries=4):
        code, raw, _ = self.req(method, path, body if body is not None else {}, tries=tries)
        if code >= 300:
            raise RuntimeError(f"{method} {path} -> HTTP {code}: {raw[:300].decode(errors='replace')}")
        return json.loads(raw) if raw else {}

    def queue(self):
        """The waiting jobs [{id, kind, slug, version}], oldest first; [] when the web app is older and does not list them."""
        code, raw, _ = self.req("GET", "/api/worker/ping", None)
        if code != 200:
            return []
        try:
            return [j for j in json.loads(raw).get("jobs", []) if isinstance(j, dict) and j.get("id")]
        except ValueError:
            return []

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
        if code == 409:
            raise JobGone(why(raw, code))
        if code != 200:
            raise RuntimeError(f"image -> HTTP {code}")
        return raw, ctype

    def status(self, jid, status, message=""):
        code, raw, _ = self.req("POST", f"/api/worker/jobs/{q(jid)}/status", {"status": status, "message": message[:500]})
        if code == 409:
            raise JobGone(why(raw, code))
        if code >= 300:
            raise RuntimeError(f"status -> HTTP {code}: {why(raw, code)}")

    def heartbeat(self, jid):
        """"ok" (job still running here), "gone" (the web app no longer runs it), "unsupported" (older web app)."""
        code, _, _ = self.req("POST", f"/api/worker/jobs/{q(jid)}/heartbeat", {}, tries=2, timeout=20)
        return "ok" if code == 200 else "gone" if code == 409 else "unsupported" if code in (404, 405) else f"HTTP {code}"

    def release(self, jid, reason):
        """Put a claimed job back in the queue (Ctrl-C). Falls back to fail on an older web app. True if the web app took it."""
        code, _, _ = self.req("POST", f"/api/worker/jobs/{q(jid)}/release", {"reason": reason[:300]}, tries=2, timeout=15)
        if code == 200:
            return True
        if code in (404, 405):
            self.fail(jid, f"{reason}. Press Retry to build it again.", tries=2)
            return True
        return False

    def put_file(self, jid, rel, path):
        ctype = mimetypes.guess_type(path.name)[0] or {".ktx2": "image/ktx2", ".glb": "model/gltf-binary", ".webp": "image/webp"}.get(path.suffix, "application/octet-stream")
        code, raw, _ = self.req("PUT", f"/api/worker/jobs/{q(jid)}/files/{'/'.join(q(p) for p in rel.split('/'))}", path.read_bytes(), ctype, tries=6, timeout=300)
        if code == 409:
            raise JobGone(why(raw, code))
        if code >= 300:
            raise RuntimeError(f"upload {rel} -> HTTP {code}: {why(raw, code)}")

    def done(self, jid):
        """{"ok": true, ...}, or {"missing": [...]} when the web app answers 422 (files it did not get; the job stays running).
        A 409 saying the job is already READY or REVIEW means an earlier `done` went through and its answer was lost."""
        code, raw, _ = self.req("POST", f"/api/worker/jobs/{q(jid)}/done", {}, tries=6, timeout=120)
        body = json.loads(raw) if raw and raw[:1] == b"{" else {}
        if code == 422 and isinstance(body.get("missing"), list):
            return {"missing": body["missing"]}
        if code == 409:
            msg = str(body.get("error", ""))
            if re.search(r"\bis (READY|REVIEW)\b", msg):
                return {"ok": True, "status": msg.split(" is ")[1].split(",")[0].strip(), "repeat": True}
            raise JobGone(msg or "HTTP 409")
        if code >= 300:
            raise RuntimeError(f"done -> HTTP {code}: {raw[:300].decode(errors='replace')}")
        return body

    def trace(self, jid, doc, report):
        """POST the auto-trace draft; JobError with the web app's reason when it refuses (409: plan changed, published)."""
        code, raw, _ = self.req("POST", f"/api/worker/jobs/{q(jid)}/trace", {"trace": doc, "report": report})
        if 400 <= code < 500:
            raise JobError(f"the draft was not saved: {why(raw, code)}")
        if code >= 300:
            raise RuntimeError(f"trace -> HTTP {code}: {raw[:300].decode(errors='replace')}")
        return json.loads(raw) if raw else {}

    def fail(self, jid, error, tries=6):
        return self.json("POST", f"/api/worker/jobs/{q(jid)}/fail", {"error": error[-2000:]}, tries=tries)


def why(raw, code):
    try:
        return str(json.loads(raw).get("error"))[:300]
    except (ValueError, AttributeError):
        return f"HTTP {code}"


def q(s):
    return urllib.parse.quote(str(s), safe="")


mimetypes.add_type("image/ktx2", ".ktx2")
mimetypes.add_type("model/gltf-binary", ".glb")
mimetypes.add_type("image/webp", ".webp")


class Heartbeat:
    """Background thread: POST heartbeat every HEARTBEAT s while a job runs. Sets `gone` when the web app answers 409."""

    def __init__(self, api, jid):
        self.api, self.jid, self.gone, self._stop = api, jid, None, threading.Event()
        self._t = threading.Thread(target=self._run, daemon=True, name=f"heartbeat-{jid}")

    def __enter__(self):
        self._t.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()

    def _run(self):
        while not self._stop.wait(HEARTBEAT):
            try:
                r = self.api.heartbeat(self.jid)
            except NetworkError:
                continue                       # a blip: keep building; uploads retry on their own
            except Exception:
                continue
            if r == "gone":
                self.gone = "the web app no longer runs this job (an admin failed or requeued it)"
                return
            if r == "unsupported":
                return                         # older web app: no heartbeat route; nothing to do


# ------------------------------------------------------------------------------------------------ pipeline
class Job:
    def __init__(self, workdir, trace, intake, image=None, fast=True, gpu=False, notify=None, cancelled=None):
        self.dir = pathlib.Path(workdir)
        self.trace, self.intake, self.image = trace, dict(intake or {}), image
        self.fast, self.gpu = fast, gpu
        self.notify = notify or (lambda status, msg: None)
        self.cancelled = cancelled or (lambda: None)     # -> reason to stop the running step, or None
        self.log_path = self.dir / "build.log"
        self.times = {}
        self.skipped = []
        self.order = []
        self.prefix = os.environ.get("WORKER_JOB_PREFIX", "")
        self.expect = dict(STEP_EXPECT)
        self._inline = False

    def log(self, text):
        self.dir.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("a") as f:
            f.write(text if text.endswith("\n") else text + "\n")
        if self._inline:
            print("\r" + " " * 110 + "\r", end="", flush=True)
            self._inline = False
        print(text.rstrip("\n"), flush=True)

    def tail(self, n=LOG_TAIL):
        t = self.log_path.read_text(errors="replace") if self.log_path.exists() else ""
        return t[-n:]

    def run(self, name, cmd, env=None, ok=(0,), timeout=STAGE_TIMEOUT):
        """Run one step in its own process group (so Ctrl-C reaches us, and we stop the whole step cleanly)."""
        t = time.time()
        self.log(f"$ {' '.join(str(c) for c in cmd)}")
        e = dict(os.environ, **(env or {}))
        kw = {"start_new_session": True} if os.name == "posix" else {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)}
        expect = dict(self.expect)
        if "bake_day" in self.times and name == "bake_evening":
            expect["bake_evening"] = self.times["bake_day"] * 1.1     # same samples as the day bake: use how fast this machine is
        if self.order and name in self.order:
            self.log(f"[step {self.order.index(name) + 1}/{len(self.order)}] {STEP_LABEL.get(name, name)}")
        tty = sys.stdout.isatty()
        last_show = 0.0
        with self.log_path.open("a") as f:
            p = subprocess.Popen([str(c) for c in cmd], cwd=ROOT, env=e, stdout=f, stderr=subprocess.STDOUT, **kw)
            try:
                while True:
                    try:
                        p.wait(timeout=1)
                        break
                    except subprocess.TimeoutExpired:
                        pass
                    now = time.time()
                    if self.order and name in self.order and now - last_show >= (5 if tty else 60) and now - t >= 5:
                        last_show = now
                        frac = None
                        try:       # Blender/Cycles prints "Sample 12/64" when it can: use it for the exact percent
                            m = SAMPLE_RE.findall(self.log_path.read_text(errors="replace")[-4000:])
                            if m and name.startswith("bake"):
                                frac = int(m[-1][0]) / max(int(m[-1][1]), 1)
                        except OSError:
                            pass
                        line = self.prefix + progress_line(self.order, expect, self.times, name, now - t, frac)
                        if tty:
                            print("\r" + line[:109].ljust(109), end="", flush=True)
                            self._inline = True
                        else:
                            print(line, flush=True)
                    reason = self.cancelled()
                    if reason:
                        kill(p)
                        raise JobGone(reason)
                    if time.time() - t > timeout:
                        kill(p)
                        raise JobError(f"{name} took longer than {timeout / 3600:.1f} h")
            except BaseException:
                kill(p)
                raise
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
        style = self.intake.get("stylePreset") or self.intake.get("style") or "warm"
        self.order = ["plan", "rules", "scene", "sun", "unwrap", "bake_day"] + ([] if self.fast else ["bake_evening"]) + ["pack"]
        if not (ROOT / "blender/out/tex/tile_beige.png").exists():
            self.order.insert(0, "textures")
        if self.fast:
            self.expect["bake_day"] = 90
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

    def check_bundle(self, files, bundle=None):
        """What the web app would refuse (payload, per-file cap, path rules) or need (the contract's files)."""
        bundle = bundle or self.dir / "bundle"
        files, size, err = check_files(bundle, files)
        self.log(f"bundle: {len(files)} files to upload, {size / 1e6:.2f} MB (phone budget {PAYLOAD_MAX / 1e6:.0f} MB)")
        if self.skipped:
            self.log(f"bundle: not uploaded (not a packed output): {', '.join(self.skipped[:20])}")
        if err:
            raise JobError(err)

    def bundle_files(self, bundle=None):
        """The packed outputs to upload, as sorted (relative path, Path). Anything else in the folder is left out."""
        files, self.skipped = allowed_files(bundle or self.dir / "bundle")
        return files


def allowed_files(bundle):
    b = pathlib.Path(bundle)
    keep, skip = [], []
    for p in sorted(b.rglob("*")):
        if p.is_file():
            rel = p.relative_to(b).as_posix()
            if UPLOAD_ALLOW.match(rel):
                keep.append((rel, p))
            else:
                skip.append(rel)
    return keep, skip


def check_files(bundle, files):
    """(files, total bytes, error or None): payload budget, per-file cap, path rules, required files."""
    size = sum(p.stat().st_size for _, p in files)
    if size > PAYLOAD_MAX:
        big = sorted(files, key=lambda f: -f[1].stat().st_size)[:5]
        top = ", ".join(f"{r} {p.stat().st_size / 1e6:.1f} MB" for r, p in big)
        return files, size, (f"the finished walkthrough is {size / 1e6:.1f} MB, over the {PAYLOAD_MAX / 1e6:.0f} MB budget for phones, "
                             f"so nothing was uploaded. Biggest files: {top}. Build with --fast (smaller lightmaps), or split very "
                             f"large houses")
    for rel, p in files:                      # the web app refuses these; fail here with a clear message instead
        if p.stat().st_size > FILE_MAX:
            return files, size, f"bundle file {rel} is {p.stat().st_size / 1e6:.2f} MB, over the {FILE_MAX / 1e6:.1f} MB upload limit per file"
        parts = rel.split("/")
        if len(parts) > 4 or not all(SEGMENT.match(x) for x in parts):
            return files, size, f"bundle file name not allowed by the web app: {rel}"
    have = {r for r, _ in files}
    for need in NEED:
        if need not in have:
            return files, size, f"bundle lacks {need}"
    return files, size, None


def kill(p):
    """Stop a step and everything it started (Blender spawns helpers)."""
    if p.poll() is not None:
        return
    try:
        if os.name == "posix":
            os.killpg(p.pid, signal.SIGTERM)
        else:
            p.terminate()
        p.wait(timeout=10)
    except Exception:
        try:
            if os.name == "posix":
                os.killpg(p.pid, signal.SIGKILL)
            else:
                p.kill()
        except Exception:
            pass


# ------------------------------------------------------------------------------------------------ outbox
def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def job_key(job, fast, gpu):
    """Same job, same inputs, same quality -> the same finished bundle may be reused (after a requeue)."""
    s = json.dumps({"trace": job.get("trace"), "intake": job.get("intake"), "fast": bool(fast), "v": job.get("version"),
                    "slug": job.get("slug")}, sort_keys=True)
    return hashlib.sha256(s.encode()).hexdigest()


class Outbox:
    """worker/outbox/<job id>/{bundle/, manifest.json}: finished bundles not yet accepted by the web app."""

    def __init__(self, root):
        self.root = pathlib.Path(root)

    def dir(self, jid):
        return self.root / str(jid)

    def manifest(self, jid):
        p = self.dir(jid) / "manifest.json"
        try:
            return json.loads(p.read_text())
        except (OSError, ValueError):
            return None

    def save(self, jid, m):
        p = self.dir(jid) / "manifest.json"
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(m, indent=1))
        os.replace(tmp, p)                    # atomic: a crash never leaves half a manifest

    def put(self, job, key, bundle):
        """Move a finished bundle in; returns the manifest."""
        jid = job["id"]
        d = self.dir(jid)
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True)
        shutil.move(str(bundle), str(d / "bundle"))
        files, _ = allowed_files(d / "bundle")
        m = {"jobId": jid, "slug": job.get("slug"), "version": job.get("version"), "key": key,
             "files": {rel: {"size": p.stat().st_size, "sha256": sha256(p)} for rel, p in files},
             "uploaded": [], "created": time.time()}
        self.save(jid, m)
        return m

    def intact(self, jid, m):
        """Every file still there with the same size and hash."""
        b = self.dir(jid) / "bundle"
        for rel, f in (m.get("files") or {}).items():
            p = b / rel
            if not p.is_file() or p.stat().st_size != f["size"] or sha256(p) != f["sha256"]:
                return False
        return bool(m.get("files"))

    def files(self, jid, m):
        b = self.dir(jid) / "bundle"
        return [(rel, b / rel) for rel in sorted(m["files"])]

    def remove(self, jid):
        shutil.rmtree(self.dir(jid), ignore_errors=True)

    def pending(self):
        if not self.root.exists():
            return []
        out = []
        for d in sorted(self.root.iterdir()):
            m = self.manifest(d.name) if d.is_dir() else None
            if m:
                out.append((d.name, m))
            elif d.is_dir():
                shutil.rmtree(d, ignore_errors=True)      # half-moved bundle without a manifest: nothing to trust
        return out


def deliver(api, outbox, jid, m, log):
    """Upload what the web app does not have yet (manifest `uploaded` is the resume point), then `done`.
    True when the web app accepted the build. NetworkError / JobGone propagate (the bundle stays in the outbox)."""
    files = outbox.files(jid, m)
    total = len(files)
    t = time.time()
    for i, (rel, p) in enumerate(files, 1):
        if rel in m["uploaded"]:
            continue
        api.put_file(jid, rel, p)
        m["uploaded"].append(rel)
        outbox.save(jid, m)
        if i % 10 == 0 or i == total:
            log(f"uploaded {i}/{total} files")
    res = api.done(jid)
    if res.get("missing"):                    # 422: re-upload what the web app lacks, retry done once
        log(f"done: web app misses {res['missing']}; uploading them again")
        by = dict(files)
        for rel in res["missing"]:
            if rel not in by:
                raise JobError(f"web app wants {rel}, which the bundle does not have")
            api.put_file(jid, rel, by[rel])
        res = api.done(jid)
        if res.get("missing"):
            raise JobError(f"web app still misses {res['missing']} after a second upload")
    log(f"job {jid} accepted by the web app ({res.get('status', 'ok')}{', repeated done' if res.get('repeat') else ''}); "
        f"upload {time.time() - t:.1f}s")
    outbox.remove(jid)
    return True


def flush_outbox(api, outbox):
    """Before claiming: deliver bundles whose job is still running here (the web app was unreachable before). A bundle whose
    job is no longer running stays for reuse when that job is claimed again; after OUTBOX_DAYS it is dropped."""
    for jid, m in outbox.pending():
        age = (time.time() - m.get("created", 0)) / 86400
        try:
            hb = api.heartbeat(jid)
        except NetworkError as e:
            say(f"outbox: {jid} still waiting, web app not reachable ({e})")
            return False
        if hb == "ok":
            say(f"outbox: delivering finished build {jid} ({len(m['files'])} files, {len(m['uploaded'])} already uploaded)")
            try:
                deliver(api, outbox, jid, m, say)
            except (NetworkError, JobGone) as e:
                say(f"outbox: {jid} not delivered yet ({e}); kept in {outbox.dir(jid)}")
            except Exception as e:
                say(f"outbox: {jid} could not be delivered ({type(e).__name__}: {e}); kept in {outbox.dir(jid)}")
        elif hb == "gone" and m.get("uploaded") and set(m["uploaded"]) >= set(m["files"]):
            # everything was uploaded: maybe `done` went through and only its answer was lost; ask once
            try:
                res = api.done(jid)
                if res.get("ok"):
                    say(f"outbox: {jid} was already accepted ({res.get('status')}); removing the local copy")
                    outbox.remove(jid)
            except (JobGone, NetworkError, RuntimeError):
                pass
        elif age > OUTBOX_DAYS:
            say(f"outbox: dropping {jid}: its job did not come back in {OUTBOX_DAYS} days")
            outbox.remove(jid)
    return True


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
        why_ = lines[-1].replace(f"auto_trace: {image}: ", "").replace(str(image), "plan image")   # no local paths for the owner
        raise JobError(f"auto-trace could not read the plan: {why_}" if p.returncode == 2 else f"auto-trace failed: {why_}")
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
        say(f"job {jid} auto-trace done in {time.time() - t:.1f}s ({res.get('status')}): {c.get('walls')} walls, {c.get('doors')} doors, "
            f"{c.get('windows')} windows, {c.get('rooms')} rooms; scale {rep.get('scale', {}).get('source')}; "
            f"confidence {(rep.get('confidence') or {}).get('score')}{' (photo)' if rep.get('photo') else ''}")
        return True
    except KeyboardInterrupt:
        raise
    except JobGone as e:
        say(f"job {jid}: stopped, {e}")
        return False
    except Exception as e:
        msg = str(e) if isinstance(e, JobError) else f"{type(e).__name__}: {e}"
        say(f"job {jid} auto-trace failed: {msg}")
        if not isinstance(e, (JobError, NetworkError)):
            traceback.print_exc()
        try:
            api.fail(jid, msg[:1000])
        except Exception as e2:
            say(f"job {jid}: could not post fail: {e2}")
        return False


# ------------------------------------------------------------------------------------------------ modes
def keep_log(args, jid, kind, ok, work):
    """Copy the job's log to worker/logs/ (kept after the work folder is cleaned); keep the newest KEEP_LOGS."""
    logs = pathlib.Path(args.logdir)
    try:
        logs.mkdir(parents=True, exist_ok=True)
        src = work / "build.log"
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d-%H%M%S")
        dst = logs / f"{stamp}_{kind.lower()}_{jid}_{ok}.log"
        if src.exists():
            shutil.copyfile(src, dst)
        old = sorted(logs.glob("*.log"))
        for p in old[:-KEEP_LOGS]:
            p.unlink(missing_ok=True)
        return dst
    except OSError as e:
        say(f"could not keep the log: {e}")


def clean_work(work, ok, keep):
    """After a job: Blender output always goes (GBs) unless --keep; the whole folder goes after a success; after a failure
    the inputs and log stay for a look (folders older than 3 days are pruned at start)."""
    if keep:
        return
    if ok:
        shutil.rmtree(work, ignore_errors=True)
    else:
        for sub in ("out", "bundle"):
            shutil.rmtree(work / sub, ignore_errors=True)


def prune_workdir(workdir, days=3):
    w = pathlib.Path(workdir)
    if not w.exists():
        return
    now = time.time()
    for d in w.iterdir():
        try:
            if d.is_dir() and now - d.stat().st_mtime > days * 86400:
                shutil.rmtree(d, ignore_errors=True)
        except OSError:
            pass


def run_remote_job(api, job, args, outbox):
    jid = job["id"]
    kind = job.get("kind") or "BUILD"
    work = pathlib.Path(args.workdir) / str(jid)
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    hb = Heartbeat(api, jid)
    ok = False
    try:
        with hb:
            if kind == "TRACE":
                ok = run_trace_job(api, job, work)
            else:
                ok = run_build_job(api, job, args, outbox, work, hb)
    except KeyboardInterrupt:
        say(f"job {jid}: stopping (Ctrl-C); putting it back in the queue")
        try:
            put_back = api.release(jid, "The build machine was stopped")
            say(f"job {jid}: {'back in the queue' if put_back else 'the web app did not take it back; it requeues by itself after 3 h'}")
        except Exception as e:
            say(f"job {jid}: could not reach the web app ({e}); the job requeues by itself after 3 h")
        if outbox.manifest(jid):
            say(f"job {jid}: the finished build stays in {outbox.dir(jid)} and is reused when this job comes back")
        keep_log(args, jid, kind, "stopped", work)
        clean_work(work, False, args.keep)
        raise
    log = keep_log(args, jid, kind, "ok" if ok else "failed", work)
    if log:
        say(f"job {jid} log: {log}")
    clean_work(work, ok, args.keep)
    return ok


def run_build_job(api, job, args, outbox, work, hb):
    jid = job["id"]
    key = job_key(job, args.fast, args.gpu)
    m = outbox.manifest(jid)
    J = None

    def notify(status, msg):
        api.status(jid, status, msg)
        J.log(f"status {status}: {msg}")

    def gone():
        return hb.gone

    try:
        if m and m.get("key") == key and outbox.intact(jid, m):
            say(f"job {jid}: reusing the finished build in {outbox.dir(jid)} (same trace, intake and quality)")
            m["uploaded"] = []                  # a new claim: send everything again (PUT is idempotent)
            outbox.save(jid, m)
            J = Job(work, job.get("trace"), job.get("intake"), notify=notify, cancelled=gone)
            J.log_path.write_text("")
            notify("PACKING", "Uploading the finished build")
        else:
            if m:
                outbox.remove(jid)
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
                except (JobGone, NetworkError):
                    raise
                except Exception as e:                       # the image is reference only; the build uses the trace
                    say(f"job {jid}: plan image not downloaded ({e}); building from the trace")
            J = Job(work, job.get("trace"), job.get("intake"), image, fast=args.fast, gpu=args.gpu, notify=notify, cancelled=gone)
            J.build()
            m = outbox.put(job, key, work / "bundle")
            J.log(f"finished build kept in {outbox.dir(jid)} until the web app accepts it")
        if hb.gone:
            raise JobGone(hb.gone)
        deliver(api, outbox, jid, m, J.log)
        J.log(f"job {jid} done: " + json.dumps(J.times))
        return True
    except KeyboardInterrupt:
        raise
    except JobGone as e:
        (J.log if J else say)(f"job {jid}: stopped, {e}")
        return False
    except NetworkError as e:
        (J.log if J else say)(f"job {jid}: web app not reachable ({e})")
        if outbox.manifest(jid):
            (J.log if J else say)(f"job {jid}: the finished build stays in {outbox.dir(jid)}; it is uploaded as soon as the web app answers")
        return False
    except Exception as e:
        msg = str(e) if isinstance(e, JobError) else f"{type(e).__name__}: {e}"
        if J:
            J.log(traceback.format_exc())
        else:
            traceback.print_exc()
        try:
            api.fail(jid, f"{msg}\n--- log tail ---\n{J.tail() if J else ''}")
        except Exception as e2:
            say(f"job {jid}: could not post fail: {e2}")
        return False


def _on_signal(signum, frame):
    if STOP.is_set():
        print("\nsecond interrupt: exiting now", flush=True)
        os._exit(130)
    STOP.set()
    raise KeyboardInterrupt


def remote(args):
    token = os.environ.get("WORKER_TOKEN", "")
    if len(token) < 16:                       # the web app answers 401 to every call with a shorter token
        sys.exit("WORKER_TOKEN is not set or shorter than 16 characters (the web app refuses it)")
    api = Api(args.api, token)
    outbox = Outbox(args.outbox)
    STOP.clear()
    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGINT, _on_signal)
        if hasattr(signal, "SIGTERM"):
            signal.signal(signal.SIGTERM, _on_signal)
    prune_workdir(args.workdir)
    plan, done_jobs, seen = [], [], None
    if args.drain:
        try:
            plan = api.queue()
        except Exception:
            plan = []
        say(plan_text(plan, args.fast) if plan else "worker: checking the queue")
        say(f"worker: running every queued job on {args.api} ({'fast' if args.fast else 'best'} quality{', GPU' if args.gpu else ''}), then it stops by itself. Ctrl-C to stop now.")
    if args.loop:
        say(f"worker: polling {args.api} every {args.poll:.0f}s ({'fast' if args.fast else 'best'} quality{', GPU' if args.gpu else ''}). Ctrl-C to stop.")
    idle_note = 0.0
    try:
        while True:
            try:
                flush_outbox(api, outbox)
                job = api.claim()
            except NetworkError as e:
                say(f"web app not reachable: {e}")
                job = None
                if args.once or args.drain:
                    if args.drain and done_jobs:
                        say(summary_text(done_jobs))
                    return 1
            except Exception as e:
                say(f"claim failed: {e}")
                job = None
                if args.once or args.drain:
                    return 1
            if job:
                say(f"claimed {job.get('kind', 'BUILD')} job {job['id']} ({job.get('slug')} v{job.get('version')})")
                if args.drain:
                    left = [j for j in plan if j["id"] not in {d["id"] for d in done_jobs} and j["id"] != job["id"]]
                    say(f"job {len(done_jobs) + 1} of {max(len(plan), len(done_jobs) + 1)}; "
                        f"{len(left)} more waiting after this one, about {fmt_dur(sum(job_expect(j, args.fast, seen) for j in left))} more")
                    os.environ["WORKER_JOB_PREFIX"] = f"job {len(done_jobs) + 1}/{max(len(plan), len(done_jobs) + 1)} | "
                t_job = time.time()
                ok = run_remote_job(api, job, args, outbox)
                if args.drain:
                    sec = time.time() - t_job
                    kind_job = job.get("kind") or "BUILD"
                    done_jobs.append({"id": job["id"], "what": "auto-trace" if kind_job == "TRACE" else "build",
                                      "slug": str(job.get("slug")), "ok": bool(ok), "sec": sec})
                    if kind_job != "TRACE" and ok:
                        seen = sec
                if args.once:
                    return 0 if ok else 1
                continue
            if args.once:
                say("no job queued")
                return 0
            if args.drain:
                say("queue is empty: nothing more to do, worker stops")
                say(summary_text(done_jobs))
                return 0 if all(d["ok"] for d in done_jobs) else 1
            if time.time() - idle_note > 600:
                say("waiting for jobs")
                idle_note = time.time()
            time.sleep(args.poll)
    except KeyboardInterrupt:
        say("worker stopped")
        if args.drain and done_jobs:
            say(summary_text(done_jobs))
        return 130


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
    J = Job(work, trace, intake, image, fast=args.fast, gpu=args.gpu, notify=lambda s, m: say(f"status {s}: {m}"))
    files = J.build()
    out = pathlib.Path(args.out)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    for rel, p in files:                     # only the packed outputs, as the web app would get them
        (out / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(p, out / rel)
    say(f"bundle: {out} ({len(files)} files); work folder {work}; timings {json.dumps(J.times)}")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="walkthrough build worker")
    ap.add_argument("--api", default=os.environ.get("WALK_API"), help="web app base URL, e.g. https://app.example.com (env WALK_API)")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--once", action="store_true", help="claim at most one job, then exit")
    g.add_argument("--loop", action="store_true", help="keep polling for jobs")
    g.add_argument("--drain", action="store_true", help="run every queued job, then exit when the queue is empty")
    ap.add_argument("--local", help="build this plan_src.json without the web app")
    ap.add_argument("--out", help="--local: folder for the bundle")
    ap.add_argument("--intake", help="--local: intake.json (stylePreset, rooms types)")
    ap.add_argument("--image", help="--local: plan image (reference only)")
    ap.add_argument("--fast", action="store_true", help="day bake only, 16 samples, 1024 px lightmaps (quick drafts on a CPU)")
    ap.add_argument("--gpu", action="store_true", help="bake on the GPU (set CYCLES_DEVICE=CUDA|OPTIX|HIP|METAL)")
    ap.add_argument("--keep", action="store_true", help="keep the job folder (Blender output) after a job")
    ap.add_argument("--workdir", default=str(ROOT / "worker/jobs"), help="where job folders go")
    ap.add_argument("--outbox", default=str(ROOT / "worker/outbox"), help="finished bundles not yet accepted by the web app")
    ap.add_argument("--logdir", default=str(ROOT / "worker/logs"), help="one log per finished job")
    ap.add_argument("--poll", type=float, default=15.0, help="--loop: seconds between claims when idle")
    a = ap.parse_args(argv)
    if a.local:
        if not a.out:
            ap.error("--local needs --out")
        return local(a)
    if not a.api or not (a.once or a.loop or a.drain):
        ap.error("give --api URL (or env WALK_API) with --once, --loop or --drain, or --local trace.json --out DIR")
    return remote(a)


if __name__ == "__main__":
    sys.exit(main())
