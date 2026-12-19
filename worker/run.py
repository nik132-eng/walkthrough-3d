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
PLAN_EXT = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp", "application/pdf": ".pdf",
            "application/dxf": ".dxf", "image/vnd.dxf": ".dxf", "image/x-dxf": ".dxf"}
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


# ------------------------------------------------------------------------------------------------ progress and timing
# Typical seconds per step on a laptop CPU (built-in defaults; this machine's own times in worker/.timings.json take over
# as they come in). Used only for the progress bar and the time left.
STEP_EXPECT = {"textures": 10, "plan": 3, "rules": 1, "scene": 2, "sun": 2, "unwrap": 8,
               "bake_day": 400, "bake_evening": 430, "pack": 40}
FAST_EXPECT = {"bake_day": 90}        # --fast: 16 samples, 1024 px lightmaps
STEP_LABEL = {"textures": "making textures", "plan": "building the 3D plan", "rules": "checking the design rules",
              "scene": "building the 3D scene", "sun": "sun study", "unwrap": "unwrapping the lightmaps",
              "bake_day": "baking the day light", "bake_evening": "baking the evening light",
              "pack": "packing for phones"}
STEP_SHORT = {"textures": "textures", "plan": "3D plan", "rules": "rules", "scene": "3D scene", "sun": "sun",
              "unwrap": "unwrap", "bake_day": "day bake", "bake_evening": "evening bake", "pack": "packing"}
# blender/bake.py prints one marker line as each lightmap group starts and one before encoding:
#   "[walk-progress] bake day: group 2/3 walls"   "[walk-progress] bake day: encoding"
# An older bake.py prints none; the step then falls back to the time estimate.
BAKE_MARK = re.compile(r"^\[walk-progress\] bake (\w+): (?:group (\d+)/(\d+)\b[^\n]*|(encoding))$", re.M)
TIMINGS_FILE = os.environ.get("WORKER_TIMINGS") or str(ROOT / "worker/.timings.json")
TIMINGS_KEEP = 5                      # per step: the median of this machine's last 5 runs
REF_ROOMS = 6                         # house size the built-in defaults stand for
# how a step's time grows with the house (rooms ** exponent; default 0.5): the bakes render fixed-size lightmaps
SIZE_EXP = {"textures": 0.0, "rules": 0.3, "bake_day": 0.25, "bake_evening": 0.25}
CLEAR = "\r\x1b[2K"                   # carriage return + erase the whole line: nothing of a longer line is left over


def fmt_dur(sec):
    sec = int(max(sec, 0))
    return f"{sec // 3600}h{sec % 3600 // 60:02d}m" if sec >= 3600 else f"{sec // 60}m{sec % 60:02d}s"


def fmt_left(sec):
    """'about 6 min' style, rounded the way a person says it."""
    sec = max(int(sec), 0)
    if sec < 60:
        return "under a minute"
    if sec < 3600:
        return f"about {max(round(sec / 60), 1)} min"
    return f"about {sec // 3600} h {round(sec % 3600 / 60):02d} min"


def size_scale(step, rooms):
    return (max(int(rooms or REF_ROOMS), 1) / REF_ROOMS) ** SIZE_EXP.get(step, 0.5)


def family(step):
    return "bake" if step.startswith("bake") else step


def median(xs):
    xs = sorted(xs)
    n = len(xs)
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2


class Timings:
    """worker/.timings.json (gitignored): real seconds per step on this machine, the last TIMINGS_KEEP runs per quality
    (fast/best x cpu/gpu), each with the house size in rooms. expect() blends the median (normalised to REF_ROOMS) with
    the built-in default, which counts as one run, then scales to the house at hand. Never raises: a bad file = no history."""

    def __init__(self, path=None):
        self.path = pathlib.Path(path or TIMINGS_FILE)
        try:
            self.data = json.loads(self.path.read_text())
            if not isinstance(self.data, dict) or not isinstance(self.data.get("runs"), dict):
                raise ValueError("bad timings file")
        except (OSError, ValueError):
            self.data = {"version": 1, "runs": {}}

    @staticmethod
    def key(fast, gpu):
        return f"{'fast' if fast else 'best'}-{'gpu' if gpu else 'cpu'}"

    def history(self, key, step):
        rows = (self.data["runs"].get(key) or {}).get(step) or []
        return [r for r in rows if isinstance(r, dict) and isinstance(r.get("sec"), (int, float)) and r["sec"] > 0]

    def expect(self, key, defaults, rooms):
        out = {}
        for step, d in defaults.items():
            norm = [r["sec"] / size_scale(step, r.get("rooms")) for r in self.history(key, step)]
            base = (d + len(norm) * median(norm)) / (len(norm) + 1) if norm else d
            out[step] = round(base * size_scale(step, rooms), 1)
        return out

    def record(self, key, times, rooms):
        runs = self.data["runs"].setdefault(key, {})
        for step, sec in times.items():
            if step in STEP_EXPECT and isinstance(sec, (int, float)) and sec > 0:
                rows = self.history(key, step) + [{"sec": round(float(sec), 1), "rooms": int(rooms or REF_ROOMS),
                                                   "at": datetime.date.today().isoformat()}]
                runs[step] = rows[-TIMINGS_KEEP:]
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, indent=1))
            os.replace(tmp, self.path)
        except OSError:
            pass


def build_expect(fast, gpu, rooms, timings=None):
    """Seconds expected per step for a build of this size and quality on this machine."""
    defaults = dict(STEP_EXPECT, **(FAST_EXPECT if fast else {}))
    return (timings or Timings()).expect(Timings.key(fast, gpu), defaults, rooms)


class Progress:
    """Overall percent and an honest time left for one build. No clock and no I/O inside, so it is tested with real numbers.
      - a step not run yet: its expected time x how fast this run has been so far (a step of the same kind counts most:
        a slow day bake means a slow evening bake; small steps are damped, they say little about a bake);
      - the running step: its expectation, or elapsed / fraction once the step reports how far it is (bake groups);
        once it runs past that, it is taken to need 15 % more than it has run so far (elapsed x 1.15);
      - the percent never goes down, and stays at 99 or less until finish()."""

    def __init__(self, order, expect):
        self.order = list(order)
        self.expect = {n: max(float(expect.get(n, 30)), 1.0) for n in self.order}
        self.times = {}
        self.shown = 0
        self.done = False

    def finish_step(self, name, sec):
        self.times[name] = float(sec)

    def finish(self):
        self.done, self.shown = True, 100

    def ratio(self, name, running=None):
        seen = {n: s for n, s in self.times.items() if n in self.expect}
        if running and running[0] in self.expect and running[1] > self.expect[running[0]]:
            seen[running[0]] = running[1]          # a step already running long says something too
        same = [n for n in seen if family(n) == family(name)]
        if same:
            r = sum(seen[n] for n in same) / sum(self.expect[n] for n in same)
        else:
            k = 60.0
            r = (sum(seen.values()) + k) / (sum(self.expect[n] for n in seen) + k)
        return min(max(r, 0.2), 5.0)

    def estimate(self, name, elapsed, frac=None):
        """{pct, left (seconds), over (running longer than expected), step, steps}."""
        n = len(self.order)
        if self.done:
            return {"pct": 100, "left": 0.0, "over": False, "step": n, "steps": n}
        i = self.order.index(name) if name in self.order else 0
        base = self.expect.get(name, 30.0) * self.ratio(name)
        cur = base
        if frac is not None and 0.02 < frac and elapsed > 1:
            w = min(frac / 0.3, 1.0)               # the first finished group says less than the third
            cur = w * elapsed / min(frac, 1.0) + (1 - w) * base
        over = elapsed > base * 1.05
        cur = max(cur, elapsed * 1.15)
        rest = sum(self.expect[m] * self.ratio(m, (name, elapsed)) for m in self.order[i + 1:])
        past = sum(self.times.get(m, 0.0) for m in self.order[:i])
        total = past + cur + rest
        pct = int(100 * (past + elapsed) / total) if total > 0 else 0
        self.shown = max(self.shown, min(pct, 99))
        return {"pct": self.shown, "left": max(total - past - elapsed, 0.0), "over": over, "step": i + 1, "steps": n}


def term_width(default=100):
    try:
        return max(shutil.get_terminal_size((default, 24)).columns, 20)
    except (OSError, ValueError):
        return default


def progress_text(est, name, elapsed, width=200, prefix=""):
    """The status line for est (Progress.estimate) in at most width - 1 columns, so it never wraps: the most detailed
    version that fits (shorter label, shorter bar, no 'so far' as the width shrinks), a hard cut only as a last resort."""
    pct = est["pct"]
    eta = ("done" if pct >= 100 else f"taking longer than usual, {fmt_left(est['left'])} left" if est["over"]
           else f"{fmt_left(est['left'])} left")
    step = f"step {est['step']}/{est['steps']}"
    lines = []
    for bar_n in (20, 10, 0):
        bar = f"[{'#' * (pct * bar_n // 100)}{'.' * (bar_n - pct * bar_n // 100)}] " if bar_n else ""
        for label in (STEP_LABEL.get(name, name), STEP_SHORT.get(name, name)):
            lines.append(f"{prefix}{bar}{pct:3d}%  {step} {label}: {fmt_dur(elapsed)} so far, {eta}")
            lines.append(f"{prefix}{bar}{pct:3d}%  {step} {label}, {eta}")
    lines.append(f"{pct}% {step}, {eta}")
    room = max(width - 1, 10)
    return next((x for x in lines if len(x) <= room), lines[-1][:room])


def redraw(line):
    """What one in-place update writes: clear the whole line first, so a shorter line leaves nothing behind."""
    return CLEAR + line


def progress_line(order, expect, times, name, elapsed, frac=None, width=200):
    """One status line from scratch, for callers without a Progress object (and the tests)."""
    p = Progress(order, expect)
    for n, s in times.items():
        if n in p.expect:
            p.finish_step(n, s)
    return progress_text(p.estimate(name, elapsed, frac), name, elapsed, width)


def bake_fraction(text, seen, now):
    """How far a bake step is (0..1) from blender/bake.py's markers in its log, or None until two groups have started
    (one start says nothing about speed). seen: {marker: first time seen}, kept by the caller between polls. Groups count
    as equal; encoding (denoise + PNG) as 0.2 of a group."""
    marks = BAKE_MARK.findall(text)
    for m in marks:
        seen.setdefault("encoding" if m[3] else f"group {int(m[1]):03d}/{int(m[2])}", now)
    starts = sorted((int(k[6:9]), t) for k, t in seen.items() if k.startswith("group "))
    if len(starts) < 2:
        return None
    total = max(int(k.split("/")[1]) for k in seen if k.startswith("group "))
    avg = max((starts[-1][1] - starts[0][1]) / (starts[-1][0] - starts[0][0]), 1e-6)
    unit = total + 0.2
    if "encoding" in seen:
        return (total + 0.2 * min((now - seen["encoding"]) / (0.2 * avg), 0.95)) / unit
    return (starts[-1][0] - 1 + min((now - starts[-1][1]) / avg, 0.95)) / unit


TRACE_EXPECT = 20          # seconds: auto-trace on the plan image
UPLOAD_EXPECT = 150        # seconds: sending a ~7 MB bundle


def job_expect(job, fast, seen=None, gpu=False, timings=None):
    """Rough seconds for one queued job: this machine's step times (worker/.timings.json) for a house of that many rooms,
    plus the upload. A BUILD this run already finished (seen) tells how fast this machine is today."""
    if (job.get("kind") or "BUILD") == "TRACE":
        return TRACE_EXPECT
    if seen:
        return seen
    rooms = len((job.get("trace") or {}).get("rooms") or []) or REF_ROOMS
    ex = build_expect(fast, gpu, rooms, timings)
    return sum(v for k, v in ex.items() if k != "textures" and not (fast and k == "bake_evening")) + UPLOAD_EXPECT


def plan_text(jobs, fast, gpu=False):
    """The list shown before a --drain run starts: number, kind, project, rough time, and the total."""
    if not jobs:
        return "nothing is waiting"
    rows, total = [], 0
    for n, j in enumerate(jobs, 1):
        e = job_expect(j, fast, gpu=gpu)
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

    def heartbeat(self, jid, progress=None):
        """"ok" (job still running here), "deleted" (its project was deleted: the job no longer exists), "gone" (the web
        app no longer runs it), "unsupported" (older web app). progress: {percent, step, steps, label, etaSec, over} for
        the project page (an older web app ignores it)."""
        body = {"progress": progress} if progress else {}
        code, raw, _ = self.req("POST", f"/api/worker/jobs/{q(jid)}/heartbeat", body, tries=2, timeout=20)
        if code == 409:
            try:
                b = json.loads(raw)
            except ValueError:
                b = {}
            return "deleted" if isinstance(b, dict) and (b.get("reason") == "deleted" or b.get("error") == "No such job") else "gone"
        return "ok" if code == 200 else "unsupported" if code in (404, 405) else f"HTTP {code}"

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

    def trace_image(self, jid, path, max_bytes=4_300_000):
        """Stage the PNG the draft's pixels belong to (a straightened photo, a PDF page, a drawn DXF); the trace POST then
        shows it in the editor. False when the web app is older than this route (404): the draft still goes up."""
        data, ctype = path.read_bytes(), "image/png"
        if len(data) > max_bytes:                        # a large straightened photo: JPEG keeps every pixel where it is
            data, ctype = jpeg_under(path, max_bytes), "image/jpeg"
        code, raw, _ = self.req("PUT", f"/api/worker/jobs/{q(jid)}/trace-image", data, ctype, tries=4, timeout=120)
        if code == 409:
            raise JobGone(why(raw, code))
        if code == 404:
            return False
        if code >= 300:
            raise RuntimeError(f"trace image -> HTTP {code}: {why(raw, code)}")
        return True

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
        self.api, self.jid, self.gone, self.deleted, self._stop = api, jid, None, False, threading.Event()
        self._kick = threading.Event()
        self.progress = lambda: None           # -> the running build's progress snapshot (set by run_build_job)
        self._last = 0.0
        self._t = threading.Thread(target=self._run, daemon=True, name=f"heartbeat-{jid}")

    def __enter__(self):
        self._t.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._kick.set()

    def kick(self):
        """Send one now (a new step started), at most one per 10 s."""
        if time.time() - self._last >= 10:
            self._kick.set()

    def _run(self):
        while True:
            self._kick.wait(HEARTBEAT)
            self._kick.clear()
            if self._stop.is_set():
                return
            self._last = time.time()
            try:
                r = self.api.heartbeat(self.jid, self.progress())
            except NetworkError:
                continue                       # a blip: keep building; uploads retry on their own
            except Exception:
                continue
            if r in ("gone", "deleted"):
                self.deleted = r == "deleted"
                self.gone = ("the project was deleted on the site" if self.deleted else
                             "the web app no longer runs this job (an admin failed or requeued it)")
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
        self.timings = Timings()
        self.rooms = len((trace or {}).get("rooms") or []) if isinstance(trace, dict) else 0
        self.expect = build_expect(fast, gpu, self.rooms or REF_ROOMS, self.timings)
        self.progress = None                              # Progress of the running build
        self.snapshot = None                              # newest {percent, step, steps, label, etaSec, over} for the web app
        self.on_progress = None                           # called when a step starts (the heartbeat sends it at once)
        self._inline = False

    def log(self, text):
        self.dir.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("a") as f:
            f.write(text if text.endswith("\n") else text + "\n")
        if self._inline:
            print(CLEAR, end="", flush=True)              # wipe the progress line before a normal line
            self._inline = False
        print(text.rstrip("\n"), flush=True)

    def show(self, name, elapsed, frac=None, tty=False):
        """Update the progress (Progress), the web app's snapshot and the terminal line."""
        if not self.progress:
            return
        est = self.progress.estimate(name, elapsed, frac)
        self.snapshot = {"percent": est["pct"], "step": est["step"], "steps": est["steps"], "label": STEP_LABEL.get(name, name),
                         "etaSec": int(est["left"]), "over": est["over"]}
        if tty:
            print(redraw(progress_text(est, name, elapsed, term_width(), self.prefix)), end="", flush=True)
            self._inline = True
        elif tty is not None:
            print(progress_text(est, name, elapsed, 200, self.prefix), flush=True)

    def tail(self, n=LOG_TAIL):
        t = self.log_path.read_text(errors="replace") if self.log_path.exists() else ""
        return t[-n:]

    def run(self, name, cmd, env=None, ok=(0,), timeout=STAGE_TIMEOUT):
        """Run one step in its own process group (so Ctrl-C reaches us, and we stop the whole step cleanly)."""
        t = time.time()
        self.log(f"$ {' '.join(str(c) for c in cmd)}")
        e = dict(os.environ, **(env or {}))
        kw = {"start_new_session": True} if os.name == "posix" else {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)}
        tracked = bool(self.progress and name in self.progress.order)
        if tracked:
            self.log(f"[step {self.order.index(name) + 1}/{len(self.order)}] {STEP_LABEL.get(name, name)}")
            self.show(name, 0.0, tty=None)
            if self.on_progress:
                self.on_progress()                # the web app hears about the new step now, not a minute later
        tty = sys.stdout.isatty()
        last_print = time.time()
        log_start = self.log_path.stat().st_size if self.log_path.exists() else 0
        marks = {}                                # bake markers -> first time seen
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
                    if tracked:
                        frac = bake_fraction(read_from(self.log_path, log_start), marks, now) if name.startswith("bake") else None
                        due = now - t >= 2 and (tty or now - last_print >= 60)
                        if due:
                            last_print = now
                        self.show(name, now - t, frac, tty=(True if tty else False) if due else None)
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
        if tracked:
            self.progress.finish_step(name, self.times[name])
        self.log(f"[{name}] exit {p.returncode} in {dt:.1f}s")
        if p.returncode not in ok:
            why = ""
            for line in reversed(self.tail(4000).splitlines()):       # the step's own plain-English reason, e.g. "error: no walls: trace the walls before building"
                if line.lower().startswith("error:"):
                    why = ": " + line[6:].strip()[:300]
                    break
            raise JobError(f"{name} failed (exit {p.returncode}){why}")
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
        textures = not (ROOT / "blender/out/tex/tile_beige.png").exists()
        # the order the steps really run in (the percent adds up the steps before the running one)
        self.order = (["plan", "rules"] + (["textures"] if textures else []) + ["scene", "sun", "unwrap", "bake_day"]
                      + ([] if self.fast else ["bake_evening"]) + ["pack"])
        self.progress = Progress(self.order, self.expect)
        self.log("expected: " + ", ".join(f"{n} {fmt_dur(self.expect.get(n, 30))}" for n in self.order)
                 + f" (this machine's last runs in {self.timings.path.name}, house of {self.rooms or REF_ROOMS} rooms)")
        self.notify("BUILDING", "Building the 3D plan")
        self.run("plan", [PY, "tools/build_plan.py", "--src", d / "plan_src.json", "--out", d / "plan.json", "--style", style])
        plan = json.loads((d / "plan.json").read_text())
        if not plan.get("rooms"):
            raise JobError("the plan has no rooms")
        rc = self.run("rules", [PY, "tools/check_rules.py", "--job", d / "plan.json"], ok=(0, 1))
        if rc:
            self.log("design rules: some checks fail (reported, not fatal); see above")
        env = {"WALK_PLAN": str(d / "plan.json"), "WALK_OUT": str(d / "out"), "WALK_INTAKE": str(d / "intake.json")}
        if textures:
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
        self.timings.record(Timings.key(self.fast, self.gpu), self.times, self.rooms or REF_ROOMS)   # the next estimate learns from this run
        self.log("timings: " + json.dumps(self.times))
        # not 100 % yet: the job is done only when the web app has the files (100 % is printed after `done`)
        self.uploading(0, len(files))
        self.log(f"built in {fmt_dur(self.times['total_build'])}; uploading next")
        return files

    def uploading(self, i, total):
        n = len(self.order) or 1
        self.snapshot = {"percent": 99, "step": n, "steps": n, "label": f"uploading the finished walkthrough ({i}/{total} files)",
                         "etaSec": int(UPLOAD_EXPECT * (1 - i / max(total, 1))), "over": False}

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


def read_from(path, start, cap=65536):
    """The step's own part of the log (from byte `start`), at most the last `cap` bytes of it."""
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            end = f.tell()
            f.seek(max(start, end - cap))
            return f.read().decode(errors="replace")
    except OSError:
        return ""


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


def deliver(api, outbox, jid, m, log, progress=None):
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
        if progress:
            progress(i, total)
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
        if hb == "deleted":
            say(f"outbox: dropping {jid}: its project was deleted on the site")
            outbox.remove(jid)
        elif hb == "ok":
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
def jpeg_under(path, max_bytes):
    """JPEG bytes of an image at its full size (the draft's pixel frame), the best quality under max_bytes. Pillow is a
    plan-tools dependency: run in WALK_PY like auto_trace."""
    code = ("import io, sys; from PIL import Image; im = Image.open(sys.argv[1]).convert('RGB'); m = int(sys.argv[2])\n"
            "for q in (90, 82, 74, 66, 58, 50, 40):\n"
            "    b = io.BytesIO(); im.save(b, 'JPEG', quality=q, optimize=True)\n"
            "    if b.tell() <= m or q == 40: sys.stdout.buffer.write(b.getvalue()); break\n")
    p = subprocess.run([PY, "-c", code, str(path), str(max_bytes)], capture_output=True, timeout=120)
    if p.returncode != 0 or not p.stdout:
        raise RuntimeError("could not compress the working image")
    return p.stdout


def auto_trace(image, work):
    """Draft plan_src.json and report for a plan image: tools/auto_trace.py with OCR, in its own process (WALK_PY has
    OpenCV and rapidocr; the Python running this script may be a bare 3.11). JobError with a short reason on failure."""
    draft, report = work / "draft.json", work / "report.json"
    try:
        p = subprocess.run([PY, "tools/auto_trace.py", str(image), "--out", str(draft), "--report", str(report),
                            "--work-image", str(work / "work.png")],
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
        image = work / f"plan{PLAN_EXT.get(ctype.split(';')[0].strip(), '.img')}"
        image.write_bytes(raw)
        doc, rep = auto_trace(image, work)
        # the draft's pixels are those of the working image (a straightened photo, a PDF page, a drawn DXF): the editor
        # must show that image under it, not the upload
        if (rep.get("photo") or rep.get("input")) and (work / "work.png").is_file():
            if not api.trace_image(jid, work / "work.png"):
                if rep.get("photo"):
                    rep.setdefault("warnings", []).insert(0, "Traced from a photo: the draft is drawn on a straightened copy, so in the "
                                                             "editor it will not sit exactly on your photo. Check sizes, not positions on the image.")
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
    if hb.deleted:
        # the project is gone from the site: nothing of it is worth keeping here (inputs, Blender output, bundle)
        log = keep_log(args, jid, kind, "deleted", work)
        shutil.rmtree(work, ignore_errors=True)
        outbox.remove(jid)
        say(f"job {jid}: its project was deleted on the site; stopped and cleaned up (log: {log})")
        return False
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
                    image = work / f"plan{PLAN_EXT.get(ctype.split(';')[0].strip(), '.img')}"
                    image.write_bytes(raw)
                except (JobGone, NetworkError):
                    raise
                except Exception as e:                       # the image is reference only; the build uses the trace
                    say(f"job {jid}: plan image not downloaded ({e}); building from the trace")
            J = Job(work, job.get("trace"), job.get("intake"), image, fast=args.fast, gpu=args.gpu, notify=notify, cancelled=gone)
            hb.progress = lambda: J.snapshot
            J.on_progress = hb.kick
            J.build()
            m = outbox.put(job, key, work / "bundle")
            J.log(f"finished build kept in {outbox.dir(jid)} until the web app accepts it")
        hb.progress = lambda: J.snapshot
        if hb.gone:
            raise JobGone(hb.gone)
        deliver(api, outbox, jid, m, J.log, progress=J.uploading)
        J.log(f"{J.prefix}[{'#' * 20}] 100%  done: the walkthrough is on the site"
              + (f" (built in {fmt_dur(J.times['total_build'])})" if J.times.get("total_build") else ""))
        J.log(f"job {jid} done: " + json.dumps(J.times))
        return True
    except KeyboardInterrupt:
        raise
    except JobGone as e:
        if "No such job" in str(e):           # a status/upload answer saw it before the heartbeat did
            hb.deleted, hb.gone = True, "the project was deleted on the site"
        (J.log if J else say)(f"job {jid}: stopped, {hb.gone if hb.deleted else e}")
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
        say(plan_text(plan, args.fast, args.gpu) if plan else "worker: checking the queue")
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
                        f"{len(left)} more waiting after this one, about {fmt_dur(sum(job_expect(j, args.fast, seen, args.gpu) for j in left))} more")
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
