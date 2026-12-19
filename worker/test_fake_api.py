"""The worker against a stub of the web app's worker API (SaaS contract), no web app needed.
usage: python worker/test_fake_api.py           HTTP sequence with a stand-in build (seconds)
       python worker/test_fake_api.py --real    the same with the real pipeline on tools/fixtures/synth_house.json (~1.5 min)

Checks: 401 without the token; 204 -> "no job queued"; claim -> image -> status BUILDING/LIGHTING/PACKING in order ->
PUT of every packed output under its relative path (never the .blend or raw lightmaps) -> done; uploaded bytes equal the
bundle; a trace with no rooms -> fail with the reason and the log tail; status/upload for an unknown job -> 409.
Resilience: 503/429 retried with backoff; web app down during upload -> bundle kept in the outbox (job not failed) and
delivered on the next run; resume skips files already uploaded; a requeued job reuses its outbox bundle; a lost `done`
answer is recognised; heartbeat 409 (failed by an admin) stops the bake; Ctrl-C releases the job to the queue; the 30 MB
budget; doctor's API/token checks.
TRACE jobs (auto-trace, real tools/auto_trace.py on plan/floor-plan.png): claim -> image -> trace POST with a valid draft,
no status/files/done; an unreadable image, a missing image and a refused POST (409) -> fail with a short reason; a DXF is
drawn at its own scale and the drawn image staged (PUT trace-image) before the draft, also against an older web app."""
import json
import os
import pathlib
import signal
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = pathlib.Path(__file__).resolve().parent.parent
os.environ.setdefault("WORKER_BACKOFF", "0.01")          # retries in milliseconds, not seconds
os.environ.setdefault("WORKER_HEARTBEAT", "0.3")
os.environ["WORKER_TIMINGS"] = os.path.join(tempfile.mkdtemp(prefix="worker-timings-"), ".timings.json")   # never the real one
sys.path.insert(0, str(ROOT / "worker"))
sys.path.insert(0, str(ROOT / "tools"))
import run as W  # noqa: E402
import doctor as D  # noqa: E402

TOKEN = "test-token-0123456789"
REAL = "--real" in sys.argv


class Stub:
    def __init__(self):
        self.queue, self.jobs, self.events, self.files = [], {}, [], {}
        self.down = set()          # job ids whose file uploads answer 503 (web app "down")
        self.flaky = {}            # job id -> number of 503/429 answers still to give on uploads
        self.hb = {}               # job id -> heartbeats seen
        self.kill_after_hb = {}    # job id -> fail it "by an admin" at this heartbeat
        self.delete_after_hb = {}  # job id -> its project is deleted at this heartbeat (the job row vanishes)
        self.hb_bodies = {}        # job id -> heartbeat bodies (progress)

    def add(self, jid, trace, intake=None, image=b"\x89PNG\r\n\x1a\nfake", miss_once=False, kind="BUILD", refuse_trace=False,
            image_type="image/png", old_app=False):
        job = {"id": jid, "kind": kind, "houseId": "h_" + jid, "slug": "test-" + jid, "version": 1, "trace": trace,
               "intake": intake or {"stylePreset": "cool"}, "hasImage": image is not None}
        self.queue.append(job)
        job["hasImage"] = True                         # job3 says it has one but the web app answers 404
        self.jobs[jid] = {"job": job, "status": "QUEUED", "image": image, "error": None, "miss_once": miss_once, "done": 0,
                          "refuse_trace": refuse_trace, "draft": None, "report": None,
                          "image_type": image_type, "old_app": old_app, "work_image": None}


STUB = Stub()


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, code, obj=None, ctype="application/json"):
        body = b"" if obj is None else obj if isinstance(obj, bytes) else json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""

    def route(self, method):
        data = self.body()
        if self.headers.get("Authorization") != f"Bearer {TOKEN}":
            STUB.events.append((method, self.path, 401))
            return self.reply(401, {"error": "unauthorized"})
        parts = self.path.split("?")[0].strip("/").split("/")          # api worker jobs <id> <action> [path...]
        if parts[:3] == ["api", "worker", "ping"] and method == "GET":
            return self.reply(200, {"ok": True, "queued": len(STUB.queue)})
        if parts[:3] != ["api", "worker", "jobs"]:
            return self.reply(404, {"error": "not found"})
        if parts[3:] == ["claim"] and method == "POST":
            if not STUB.queue:
                STUB.events.append(("claim", None, 204))
                return self.reply(204)
            job = STUB.queue.pop(0)
            STUB.jobs[job["id"]]["status"] = "BUILDING"
            STUB.events.append(("claim", job["id"], 200))
            return self.reply(200, {"job": job})
        jid, action = parts[3], parts[4] if len(parts) > 4 else ""
        j = STUB.jobs.get(jid)
        running = j and j["status"] in ("BUILDING", "LIGHTING", "PACKING")
        if action == "heartbeat" and method == "POST" and running and STUB.hb.get(jid, 0) + 1 >= STUB.delete_after_hb.get(jid, 10 ** 9):
            del STUB.jobs[jid]                                         # the real app: project deleted -> job row gone
            STUB.events.append(("heartbeat", jid, "deleted"))
            return self.reply(409, {"error": "No such job", "reason": "deleted"})
        if action == "heartbeat" and method == "POST" and running:
            STUB.hb[jid] = STUB.hb.get(jid, 0) + 1
            STUB.hb_bodies.setdefault(jid, []).append(json.loads(data or b"{}"))
            if STUB.hb[jid] >= STUB.kill_after_hb.get(jid, 10 ** 9):
                j["status"], j["error"] = "FAILED", "failed by an admin"
                running = False
            else:
                STUB.events.append(("heartbeat", jid, 200))
                return self.reply(200, {"ok": True})
        if action == "done" and method == "POST" and j and j["status"] == "READY":
            STUB.events.append(("done", jid, 409))                   # the real app: "Job is READY, not running"
            return self.reply(409, {"error": "Job is READY, not running"})
        if not running:
            STUB.events.append((action, jid, 409))
            return self.reply(409, {"error": "job not running"})
        if action == "image" and method == "GET":
            if j["image"] is None:
                STUB.events.append(("image", jid, 404))
                return self.reply(404, {"error": "No image"})
            STUB.events.append(("image", jid, 200))
            return self.reply(200, j["image"], j["image_type"])
        if action == "release" and method == "POST":
            j["status"] = "QUEUED"
            STUB.queue.append(j["job"])
            STUB.events.append(("release", jid, 200))
            return self.reply(200, {"ok": True, "status": "QUEUED"})
        kind = j["job"]["kind"]
        if action in ("status", "files", "done") and kind != "BUILD" or action == "trace" and kind != "TRACE":
            STUB.events.append((action, jid, 409))                     # contract: a TRACE job never builds, a BUILD never traces
            return self.reply(409, {"error": f"Not a {'BUILD' if action != 'trace' else 'TRACE'} job"})
        if action == "trace-image" and method == "PUT" and kind == "TRACE":
            if j["old_app"]:                                           # a web app older than this route
                return self.reply(404, {"error": "not found"})
            j["work_image"] = (data, self.headers.get("Content-Type"))
            STUB.events.append(("trace-image", jid, 200))
            return self.reply(200, {"ok": True})
        if action == "trace" and method == "POST":
            body = json.loads(data)
            if j["refuse_trace"]:
                STUB.events.append(("trace", jid, 409))
                return self.reply(409, {"error": "The trace or plan image changed while auto-tracing; press Auto-trace again"})
            j["draft"], j["report"], j["status"] = body["trace"], body["report"], "READY"
            STUB.events.append(("trace", jid, 200))
            return self.reply(200, {"ok": True, "status": "READY"})
        if action == "status" and method == "POST":
            st = json.loads(data)["status"]
            if st not in ("BUILDING", "LIGHTING", "PACKING"):
                return self.reply(400, {"error": "bad status"})
            j["status"] = st
            STUB.events.append(("status", jid, st))
            return self.reply(200, {"ok": True})
        if action == "files" and method == "PUT":
            if jid in STUB.down:
                STUB.events.append(("file-503", jid, None))
                return self.reply(503, {"error": "down"})
            if STUB.flaky.get(jid):
                STUB.flaky[jid] -= 1
                code = 429 if STUB.flaky[jid] % 2 else 503
                STUB.events.append((f"file-{code}", jid, None))
                return self.reply(code, {"error": "busy"})
            rel = "/".join(W.urllib.parse.unquote(p) for p in parts[5:])
            if not rel or len(parts[5:]) > 4 or not all(W.SEGMENT.match(x) for x in rel.split("/")):
                return self.reply(400, {"error": "bad path"})
            if len(data) > W.FILE_MAX:
                return self.reply(413, {"error": "too big"})
            STUB.files[(jid, rel)] = (data, self.headers.get("Content-Type"))
            STUB.events.append(("file", jid, rel))
            return self.reply(200, {"ok": True})
        if action == "done" and method == "POST":
            j["done"] += 1
            if j["miss_once"] and j["done"] == 1:         # contract: 422 {"missing": [...]}, the job stays running
                STUB.files.pop((jid, "house.glb"), None)
                STUB.events.append(("done", jid, 422))
                return self.reply(422, {"error": "Missing files", "missing": ["house.glb"]})
            j["status"] = "READY"
            STUB.events.append(("done", jid, 200))
            return self.reply(200, {"ok": True, "status": "READY"})
        if action == "fail" and method == "POST":
            j["status"], j["error"] = "FAILED", json.loads(data)["error"][:2000]
            STUB.events.append(("fail", jid, 200))
            return self.reply(200, {"ok": True})
        return self.reply(404, {"error": "not found"})

    def do_GET(self):
        self.route("GET")

    def do_POST(self):
        self.route("POST")

    def do_PUT(self):
        self.route("PUT")


BUILDS = {}          # job folder name -> number of (fake) builds
EXPECTED = {}        # job folder name -> {rel: bytes} of the packed outputs
INTAKE, SRC = {}, {}
OUTBOX = LOGS = ""


def fake_build(self):
    """Stand-in for Job.build: the same notifications and a small bundle (plus non-output junk), no Blender."""
    BUILDS[self.dir.name] = BUILDS.get(self.dir.name, 0) + 1
    self.prepare()
    for st in ("BUILDING", "LIGHTING", "PACKING"):
        self.notify(st, f"fake {st.lower()}")
        if self.trace.get("sleep") and st == "LIGHTING":      # a long step (stands in for the Blender bake)
            self.order = ["bake_day"]
            self.progress = W.Progress(self.order, {"bake_day": 30})
            self.on_progress = getattr(self, "on_progress", None)
            self.run("bake_day", [sys.executable, "-c", "import time; print('[walk-progress] bake day: group 1/2 fc', flush=True); time.sleep(60)"])
    b = self.dir / "bundle"
    (b / "lm").mkdir(parents=True, exist_ok=True)
    (b / "tex").mkdir(parents=True, exist_ok=True)
    (b / "house.blend").write_bytes(b"BLENDER")                 # must never leave the machine
    (b / "lm" / "fc_day.png").write_bytes(b"raw lightmap")
    if self.trace.get("huge"):                                  # 8 x 4 MB: each file fine, the house over 30 MB
        for i in range(8):
            (b / "tex" / f"big{i}.ktx2").write_bytes(b"k" * 4_000_000)
    for rel, data in (("assets.json", b'{"glb":"house.glb"}'), ("house.glb", b"glTF" + bytes(range(256))), ("plan.json", b"{}"),
                      ("materials.json", b"{}"), ("lightmaps.json", b"{}"), ("lm/fc_day.ktx2", b"\xabKTX 20" * 50),
                      ("tex/tile_beige.ktx2", b"x" * (5_000_000 if self.trace.get("oversize") else 1000))):
        (b / rel).write_bytes(data)
    files = self.bundle_files()
    EXPECTED[self.dir.name] = {rel: p.read_bytes() for rel, p in files}
    self.check_bundle(files)
    return files


results = []


def check(name, ok, detail=""):
    results.append(ok)
    print(("ok   " if ok else "FAIL ") + name + (f"  {detail}" if detail and not ok else ""), flush=True)


def main():
    global OUTBOX, LOGS
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    api = f"http://127.0.0.1:{srv.server_address[1]}"
    work = tempfile.mkdtemp(prefix="worker-test-")
    OUTBOX, LOGS = work + "-outbox", work + "-logs"
    os.environ["WORKER_TOKEN"] = TOKEN
    if not REAL:
        W.Job.build = fake_build
    real_prepare = W.Job.prepare

    def spy_prepare(self):                   # the work folder goes after a success; remember what the job wrote
        real_prepare(self)
        INTAKE[self.dir.name] = (self.dir / "intake.json").read_text()
        SRC[self.dir.name] = (self.dir / "plan_src.json").read_text()
    W.Job.prepare = spy_prepare
    _main = W.main
    W.main = lambda argv: _main(argv + ["--outbox", OUTBOX, "--logdir", LOGS])

    # 1. auth
    code, _, _ = W.Api(api, "wrong").req("POST", "/api/worker/jobs/claim", {})
    check("wrong token -> 401", code == 401, code)
    # 2. nothing queued
    rc = W.main(["--api", api, "--once", "--fast", "--workdir", work])
    check("empty queue -> 204, exit 0", rc == 0 and STUB.events[-1] == ("claim", None, 204), STUB.events[-1:])
    rc = W.main(["--api", api, "--drain", "--fast", "--workdir", work])
    check("--drain on an empty queue: exit 0 (stops by itself)", rc == 0 and STUB.events[-1] == ("claim", None, 204), STUB.events[-1:])
    order = ["plan", "scene", "bake_day", "bake_evening", "pack"]
    ex = {"plan": 10, "scene": 10, "bake_day": 400, "bake_evening": 400, "pack": 80}
    l0 = W.progress_line(order, ex, {}, "plan", 0)
    l1 = W.progress_line(order, ex, {"plan": 10, "scene": 10}, "bake_day", 200)
    l2 = W.progress_line(order, ex, {"plan": 10, "scene": 10, "bake_day": 400, "bake_evening": 400}, "pack", 40)
    l3 = W.progress_line(order, ex, {"plan": 10, "scene": 10}, "bake_day", 900)
    pct = lambda l: int(l.split("]")[1].split("%")[0])
    check("progress: 0% at the start, rises through the bake, ~96% in the last step",
          pct(l0) == 0 and 2 <= pct(l1) < 60 and pct(l0) < pct(l1) < pct(l2) < 100, (l0, l1, l2))
    check("progress: names the step, n/N and the time left; says so when a step runs long",
          "step 3/5" in l1 and "left" in l1 and "longer than usual" in l3 and W.fmt_dur(3725) == "1h02m", (l1, l3))
    progress_checks()
    jobs3 = [{"id": "a", "kind": "TRACE", "slug": "alkesh-home", "version": 1}, {"id": "b", "kind": "BUILD", "slug": "new-qqyw", "version": 2}]
    pt = W.plan_text(jobs3, False)
    check("--drain plan: lists every waiting job, its kind, project and a time, and the total",
          "2 job(s) waiting" in pt and "auto-trace" in pt and "alkesh-home" in pt and "build" in pt and "new-qqyw" in pt and "about" in pt, pt)
    check("--drain plan: empty queue says so", W.plan_text([], False) == "nothing is waiting")
    st = W.summary_text([{"what": "build", "slug": "x", "ok": True, "sec": 900.0}, {"what": "auto-trace", "slug": "y", "ok": False, "sec": 8.0}])
    check("--drain summary: result and real time per job, totals", "1 of 2 job(s) done" in st and "FAILED" in st and "15m00s" in st, st)
    import tempfile as _tf
    _jd = pathlib.Path(_tf.mkdtemp())
    _J = W.Job(_jd, {"rooms": [1]}, {}, None, fast=True, gpu=False)
    _J.dir.mkdir(parents=True, exist_ok=True); _J.log_path.write_text("")
    try:
        _J.run("plan", [sys.executable, "-c", "import sys;print('error: no walls: trace the walls before building');sys.exit(2)"])
        _msg = ""
    except W.JobError as _e:
        _msg = str(_e)
    check("a failing step reports its own 'error:' line, not only the exit code", _msg == "plan failed (exit 2): no walls: trace the walls before building", _msg)
    # 3. a good job
    trace = json.loads((ROOT / "tools/fixtures/synth_house.json").read_text())
    STUB.add("job1", trace, {"stylePreset": "cool", "rooms": [{"id": "kitchen", "type": "kitchen"}, {"id": "bedroom", "type": "other"}]})
    n0 = len(STUB.events)
    rc = W.main(["--api", api, "--once", "--fast", "--workdir", work])
    ev = [e for e in STUB.events[n0:] if e[0] != "heartbeat"]
    kinds = [e[0] for e in ev]
    statuses = [e[2] for e in ev if e[0] == "status"]
    check("job1: exit 0 and READY", rc == 0 and STUB.jobs["job1"]["status"] == "READY", (rc, STUB.jobs["job1"]["status"]))
    check("job1: claim, image, statuses, files, done in that order",
          kinds[:2] == ["claim", "image"] and kinds[-1] == "done" and set(kinds[2:-1]) == {"status", "file"}
          and kinds.index("file") > max(i for i, k in enumerate(kinds) if k == "status"), kinds)
    check("job1: statuses BUILDING -> LIGHTING -> PACKING", statuses == ["BUILDING", "LIGHTING", "PACKING"], statuses)
    local = EXPECTED.get("job1", {})
    up = {rel: d for (jid, rel), (d, _) in STUB.files.items() if jid == "job1"}
    check("job1: every packed output uploaded byte for byte under its path", local == up and len(up) >= 7,
          sorted(set(local) ^ set(up)))
    if not REAL:
        check("job1: no .blend or raw PNG lightmap uploaded (only packed outputs)",
              "house.blend" not in up and "lm/fc_day.png" not in up, sorted(up))
    check("job1: work folder cleaned, outbox empty, a log kept",
          not (pathlib.Path(work) / "job1").exists() and not (pathlib.Path(OUTBOX) / "job1").exists()
          and any(pathlib.Path(LOGS).glob("*_build_job1_ok.log")), sorted(os.listdir(work)))
    need = {"assets.json", "house.glb", "plan.json", "materials.json", "lightmaps.json"}
    check("job1: bundle has the contract's files", need <= set(up) and any(k.startswith("lm/") for k in up) and any(k.startswith("tex/") for k in up), sorted(up))
    ct = {rel: c for (jid, rel), (_, c) in STUB.files.items() if jid == "job1"}
    check("job1: content types", ct.get("house.glb") == "model/gltf-binary" and ct.get("assets.json") == "application/json", ct)
    intake = json.loads(INTAKE["job1"])
    src = json.loads(SRC["job1"])
    ty = {r["id"]: r.get("type") for r in src["rooms"]}
    check("job1: job intake signed off for the Blender gate; room type: trace first, then intake, else none (inferred later)",
          bool(intake.get("signedOff")) and ty == {"living": None, "bedroom": "bedroom", "kitchen": "kitchen"}, ty)
    if REAL:
        plan = json.loads(up["plan.json"])
        check("job1 (real): plan has rooms, furniture, lights, views, cool style first",
              len(plan["rooms"]) == 3 and plan["furniture"] and plan["lights"] and len(plan["views"]) == 3 and plan["style"]["variants"][0]["id"] == "cool")
    # 4. a broken job
    bad = dict(trace, rooms=[])
    STUB.add("job2", bad)
    n0 = len(STUB.events)
    rc = W.main(["--api", api, "--once", "--fast", "--workdir", work])
    ev = STUB.events[n0:]
    err = STUB.jobs["job2"]["error"] or ""
    check("job2 (no rooms): exit 1, FAILED with the reason", rc == 1 and STUB.jobs["job2"]["status"] == "FAILED" and "no rooms" in err, (rc, err[:200]))
    check("job2: fail carries the log tail", "--- log tail ---" in err, err[:300])
    check("job2: no files, no done", not any(e[0] in ("file", "done") for e in ev), ev)
    check("job2: inputs and log kept for a look after a failure", (pathlib.Path(work) / "job2" / "build.log").exists()
          and any(pathlib.Path(LOGS).glob("*_build_job2_failed.log")))
    # 5. no plan image (404), done answers 422 missing once: re-upload and retry, then READY
    STUB.add("job3", trace, image=None, miss_once=True)
    n0 = len(STUB.events)
    rc = W.main(["--api", api, "--once", "--fast", "--workdir", work])
    ev = STUB.events[n0:]
    check("job3: image 404 is not fatal", ("image", "job3", 404) in ev and rc == 0, ev[:3])
    dones = [e for e in ev if e[0] == "done"]
    after = ev[ev.index(("done", "job3", 422)) + 1:] if ("done", "job3", 422) in ev else []
    check("job3: 422 missing -> house.glb uploaded again -> done again -> READY",
          dones == [("done", "job3", 422), ("done", "job3", 200)] and ("file", "job3", "house.glb") in after
          and ("job3", "house.glb") in STUB.files and STUB.jobs["job3"]["status"] == "READY", dones)
    # 6. a bundle file over the 4.4 MB cap fails before any upload, with a clear message
    if not REAL:
        STUB.add("job4", dict(trace, oversize=True))
        n0 = len(STUB.events)
        rc = W.main(["--api", api, "--once", "--fast", "--workdir", work])
        ev = STUB.events[n0:]
        err = STUB.jobs["job4"]["error"] or ""
        check("job4: oversize file -> FAILED before uploads", rc == 1 and "upload limit per file" in err and not any(e[0] == "file" for e in ev), err[:200])
    # 7. auto-trace (kind TRACE): the real tools/auto_trace.py on the house-1 ground floor, no Blender
    import plan_src_json as PJ
    STUB.add("trace1", None, image=(ROOT / "plan/floor-plan.png").read_bytes(), kind="TRACE")
    n0, t0 = len(STUB.events), time.time()
    rc = W.main(["--api", api, "--once", "--workdir", work])
    dt = time.time() - t0
    ev = [e for e in STUB.events[n0:] if e[0] != "heartbeat"]
    j = STUB.jobs["trace1"]
    check("trace1: exit 0, READY, claim -> image -> trace only", rc == 0 and j["status"] == "READY"
          and [e[0] for e in ev] == ["claim", "image", "trace"], (rc, j["status"], ev))
    d = j["draft"] or {}
    check("trace1: a valid plan_src draft (walls, doors, windows, rooms, scale) without $schema or a local image path",
          not PJ.validate(d) and len(d.get("walls", [])) >= 10 and d.get("doors") and d.get("windows") and d.get("rooms")
          and (d.get("editor") or {}).get("scale") and "$schema" not in d and "image" not in d,
          (PJ.validate(d)[:3], {k: len(v) for k, v in d.items() if isinstance(v, list)}))
    rep_ = j["report"] or {}
    check("trace1: report with counts and the scale source", rep_.get("counts", {}).get("walls") == len(d.get("walls", []))
          and rep_.get("scale", {}).get("source") in ("room sizes", "dimension line", "wall thickness"), rep_.get("scale"))
    cf = rep_.get("confidence") or {}
    check("trace1: report carries the confidence (score 0..1, needs_manual, reasons) for the project page",
          isinstance(cf.get("score"), (int, float)) and 0 <= cf["score"] <= 1 and isinstance(cf.get("needs_manual"), bool)
          and isinstance(cf.get("reasons"), list) and "photo" not in rep_, cf)
    check("trace1: well under a minute (no Blender)", dt < 60, f"{dt:.1f}s")
    STUB.add("trace2", None, image=b"\x89PNG\r\n\x1a\nnot really a png", kind="TRACE")
    rc = W.main(["--api", api, "--once", "--workdir", work])
    err = STUB.jobs["trace2"]["error"] or ""
    check("trace2 (unreadable image): exit 1, FAILED with a short reason, no local path", rc == 1 and STUB.jobs["trace2"]["status"] == "FAILED"
          and "could not read the plan" in err and work not in err and len(err) <= 1000, err[:300])
    STUB.add("trace3", None, image=None, kind="TRACE")
    rc = W.main(["--api", api, "--once", "--workdir", work])
    err = STUB.jobs["trace3"]["error"] or ""
    check("trace3 (no image, 404): FAILED 'no plan image'", rc == 1 and "no plan image" in err, err[:200])
    STUB.add("trace4", None, image=(ROOT / "plan/floor-plan.png").read_bytes(), kind="TRACE", refuse_trace=True)
    n0 = len(STUB.events)
    rc = W.main(["--api", api, "--once", "--workdir", work])
    err = STUB.jobs["trace4"]["error"] or ""
    check("trace4 (web app refuses the draft, 409): FAILED with its reason", rc == 1 and "changed while auto-tracing" in err
          and ("trace", "trace4", 409) in STUB.events[n0:], err[:300])
    # a DXF (synthetic, written like a CAD export): drawn at its exact scale, the drawn image staged for the editor
    import test_plan_input as TPI
    import gen_layouts
    dxf = pathlib.Path(work) / "gen.dxf"
    TPI.write_dxf(gen_layouts.make(3, "rect")[0], dxf)
    STUB.add("trace5", None, image=dxf.read_bytes(), kind="TRACE", image_type="application/dxf")
    n0 = len(STUB.events)
    rc = W.main(["--api", api, "--once", "--workdir", work])
    ev = [e[0] for e in STUB.events[n0:] if e[0] != "heartbeat"]
    j = STUB.jobs["trace5"]
    wi = j["work_image"] or (b"", None)
    check("trace5 (DXF): claim -> image -> trace-image (PNG) -> trace, scale from the DXF", rc == 0 and j["status"] == "READY"
          and ev == ["claim", "image", "trace-image", "trace"] and wi[0][:8] == b"\x89PNG\r\n\x1a\n" and wi[1] == "image/png"
          and (j["report"] or {}).get("scale", {}).get("source") == "dxf", (rc, j["status"], ev, (j["report"] or {}).get("scale")))
    STUB.add("trace6", None, image=dxf.read_bytes(), kind="TRACE", image_type="application/dxf", old_app=True)
    rc = W.main(["--api", api, "--once", "--workdir", work])
    check("trace6 (DXF, web app without the trace-image route): the draft still goes up", rc == 0 and STUB.jobs["trace6"]["status"] == "READY",
          (rc, STUB.jobs["trace6"]["status"], STUB.jobs["trace6"]["error"]))
    code, _, _ = W.Api(api, TOKEN).req("POST", "/api/worker/jobs/job1/trace", {"trace": {}, "report": {}})
    check("trace POST on a BUILD job -> 409", code == 409, code)

    if not REAL:
        extra(api, work, trace)

    clean_checks()

    # 8. a short token is refused by the worker itself
    os.environ["WORKER_TOKEN"] = "short"
    try:
        W.main(["--api", api, "--once"])
        check("token under 16 characters refused", False)
    except SystemExit as e:
        check("token under 16 characters refused", "16" in str(e), e)
    os.environ["WORKER_TOKEN"] = TOKEN
    # 9. contract: a finished job is not running any more
    code, _, _ = W.Api(api, TOKEN).req("POST", "/api/worker/jobs/job1/status", {"status": "BUILDING"})
    check("status on a READY job -> 409", code == 409, code)
    srv.shutdown()
    import shutil
    for d in (work, OUTBOX, LOGS):
        shutil.rmtree(d, ignore_errors=True)
    print(f"test_fake_api: {'ALL PASS' if all(results) else 'FAILED'} ({sum(results)}/{len(results)})" + (" [real pipeline]" if REAL else ""))
    return 0 if all(results) else 1


def old_progress_line(order, expect, times, name, elapsed):
    """worker/run.py's percent before 2026-12-09 (kept here only to show the owner's bug is reproduced, then gone)."""
    exps = {n: expect.get(n, 30) for n in order}
    total = sum(exps.values()) or 1
    done = sum(times.get(n, exps[n]) for n in order[:order.index(name)])
    got = done + min(elapsed / exps[name], 0.97) * exps[name]
    return int(100 * got / total)


class Term:
    """A tiny terminal: width columns, \\r, ESC[2K (erase line), wraps at the right edge. rows = what is on screen."""

    def __init__(self, width):
        self.w, self.rows, self.r, self.c = width, [[]], 0, 0

    def write(self, s):
        i = 0
        while i < len(s):
            if s.startswith("\x1b[2K", i):
                self.rows[self.r] = []
                i += 4
                continue
            ch = s[i]
            i += 1
            if ch == "\r":
                self.c = 0
            elif ch == "\n":
                self.r, self.c = self.r + 1, 0
            else:
                if self.c >= self.w:                      # the terminal wraps a line that is too long
                    self.r, self.c = self.r + 1, 0
                while len(self.rows) <= self.r:
                    self.rows.append([])
                row = self.rows[self.r]
                row.extend(" " * (self.c + 1 - len(row)))
                row[self.c] = ch
                self.c += 1
            while len(self.rows) <= self.r:
                self.rows.append([])

    def screen(self):
        return ["".join(r).rstrip() for r in self.rows]


def progress_checks():
    """Progress and timing with the owner's real numbers (2026-12-08 Mac, best quality): bake_evening took 568 s where
    the worker expected 450 s (day bake 409 s x 1.1); the old line went 99, 100, 101 ... 121 % and 'about 0m00s left'."""
    order = ["plan", "rules", "scene", "sun", "unwrap", "bake_day", "bake_evening", "pack"]
    actual = {"plan": 4, "rules": 2, "scene": 3, "sun": 3, "unwrap": 11, "bake_day": 409, "bake_evening": 568, "pack": 52}
    old_ex = dict(W.STEP_EXPECT, bake_evening=450)
    old = []
    for i, n in enumerate(order):
        for e in range(actual[n]):
            old.append(old_progress_line(order, old_ex, {m: actual[m] for m in order[:i]}, n, e))
    check("progress (owner's bug reproduced with the old formula): over 100 % before the end", max(old) > 100, max(old))

    tmp = pathlib.Path(tempfile.mkdtemp(prefix="timings-"))
    tm = W.Timings(tmp / ".timings.json")
    ex = W.build_expect(False, False, 6, tm)

    def simulate(p, fracs=None):
        """Every second of the run: (percent, seconds left estimate, true seconds left, over, line)."""
        rows, t = [], 0
        total = sum(actual.values())
        for n in order:
            marks = {}
            for e in range(actual[n]):
                frac = fracs(n, e, marks) if fracs else None
                est = p.estimate(n, e, frac)
                rows.append((est["pct"], est["left"], total - t - e, est["over"], W.progress_text(est, n, e, 100)))
            p.finish_step(n, actual[n])
            t += actual[n]
        return rows

    p = W.Progress(order, ex)
    rows = simulate(p)
    pcts = [r[0] for r in rows]
    check("progress (owner's numbers): percent never goes down", all(a <= b for a, b in zip(pcts, pcts[1:])), pcts[::60])
    check("progress (owner's numbers): never 100 % while working, 100 % only after finish()",
          max(pcts) <= 99 and p.estimate("pack", 0)["pct"] <= 99 and (p.finish() or p.estimate("pack", 0)["pct"]) == 100, max(pcts))
    over = [r for r in rows if r[3]]
    check("progress: the evening bake running past its estimate says 'taking longer than usual' and keeps time left above 0",
          over and all("taking longer than usual" in r[4] for r in over) and all(r[1] > 0 for r in rows)
          and all("0m00s left" not in r[4] for r in rows), [r[4] for r in over[:1]])
    mid = rows[sum(actual[n] for n in order[:6]) + 60]          # 1 min into the evening bake
    check("progress: time left is honest (1 min into the evening bake: estimate within 30 % of the truth)",
          abs(mid[1] - mid[2]) <= 0.3 * mid[2], (round(mid[1]), mid[2]))
    # in-run speed ratio: early steps twice as slow -> the bake is expected twice as slow; a slow day bake -> slow evening
    q = W.Progress(order, ex)
    for n in order[:5]:
        q.finish_step(n, ex[n] * 2 * 30)                       # far slower than expected, but small steps are damped
    q2 = W.Progress(order, ex)
    q2.finish_step("bake_day", 800)
    check("progress: steps not run yet scale with this run's speed (same kind of step counts fully, small steps damped)",
          q.ratio("bake_day") > 1.5 and abs(q2.ratio("bake_evening") - 2.0) < 1e-6, (q.ratio("bake_day"), q2.ratio("bake_evening")))

    # bake markers: blender/bake.py prints "[walk-progress] bake <mode>: group i/n <name>" and "...: encoding"
    def fr(n, e, marks):
        if not n.startswith("bake"):
            return None
        mode = n.split("_")[1]
        per = (actual[n] - 10) / 3                             # 3 groups, then 10 s of encoding
        lines = [f"[walk-progress] bake {mode}: group {g}/3 {['fc', 'walls', 'furn'][g - 1]}" for g in range(1, 4) if e >= (g - 1) * per]
        if e >= 3 * per:
            lines.append(f"[walk-progress] bake {mode}: encoding")
        return W.bake_fraction("Cycles noise\n" + "\n".join(lines) + "\nbaked fc day 1024px in 3s  mean 0.1\n", marks, float(e))
    pm = W.Progress(order, ex)
    rows_m = simulate(pm, fr)
    pm_ = [r[0] for r in rows_m]
    check("progress with bake markers: parsed (fraction after the 2nd group), monotonic, <= 99",
          W.bake_fraction("[walk-progress] bake day: group 1/3 fc\n[walk-progress] bake day: group 2/3 walls\n", {"group 001/3": 0.0}, 100.0) is not None
          and W.bake_fraction("nothing here", {}, 5.0) is None and all(a <= b for a, b in zip(pm_, pm_[1:])) and max(pm_) <= 99, max(pm_))
    late = rows_m[sum(actual[n] for n in order[:6]) + 400]     # 400 s into the 568 s evening bake, 2 groups seen
    check("progress with bake markers: the evening bake's real speed shows in the time left (within 25 %)",
          abs(late[1] - late[2]) <= 0.25 * late[2], (round(late[1]), late[2]))

    # calibration: worker/.timings.json keeps this machine's last 5 runs per step and quality
    tm.record(W.Timings.key(False, False), actual, 6)
    tm2 = W.Timings(tmp / ".timings.json")
    ex2 = tm2.expect(W.Timings.key(False, False), dict(W.STEP_EXPECT), 6)
    check("timings: one real run blends with the default (evening bake (430 + 568) / 2)", ex2["bake_evening"] == 499.0, ex2["bake_evening"])
    for s in (600, 610, 620, 630, 640, 650):
        tm2.record(W.Timings.key(False, False), {"bake_evening": s}, 6)
    hist = W.Timings(tmp / ".timings.json").history("best-cpu", "bake_evening")
    ex3 = W.Timings(tmp / ".timings.json").expect("best-cpu", dict(W.STEP_EXPECT), 6)
    check("timings: last 5 runs kept, their median used ((430 + 5 x 630) / 6)", [h["sec"] for h in hist] == [610, 620, 630, 640, 650]
          and ex3["bake_evening"] == round((430 + 5 * 630) / 6, 1), (hist, ex3["bake_evening"]))
    big = W.Timings(tmp / ".timings.json").expect("best-cpu", dict(W.STEP_EXPECT), 24)
    check("timings: scaled by house size (rooms): scene x2 for 4x the rooms, bakes x1.41", abs(big["scene"] / ex3["scene"] - 2) < 0.01
          and abs(big["bake_evening"] / ex3["bake_evening"] - 4 ** 0.25) < 0.01, (big["scene"], ex3["scene"]))
    check("timings: fast and best kept apart", W.Timings(tmp / ".timings.json").expect("fast-cpu", {"bake_day": 90}, 6)["bake_day"] == 90)
    (tmp / "bad.json").write_text("{not json")
    check("timings: a broken file means no history, never a crash", W.Timings(tmp / "bad.json").expect("best-cpu", {"pack": 40}, 6)["pack"] == 40)

    # the terminal: fits the width, never wraps, no leftovers of a longer line
    est = {"pct": 42, "left": 371, "over": True, "step": 6, "steps": 8}
    fits = all(len(W.progress_text(est, "bake_evening", 568, w, "job 1/3 | ")) <= w - 1 for w in range(20, 201))
    check("terminal: the line fits every width from 20 to 200 columns (width - 1, never wraps)", fits)
    term = Term(80)
    lines = [W.progress_text(dict(est, over=False, left=4000), "bake_evening", 3, 80, "job 1/3 | "),
             W.progress_text(dict(est, pct=43, left=30, over=False), "pack", 7, 80), W.progress_text(dict(est, pct=99, left=5, over=False), "plan", 1, 80)]
    for ln in lines:
        term.write(W.redraw(ln))
    check("terminal: redraws clear the whole line; the last one stands alone, nothing left over",
          term.screen() == [lines[-1]] and all(W.redraw(x).startswith("\r\x1b[2K") for x in lines), term.screen())
    t_old = Term(80)
    long_old = "[####################]  99%  step 8/8 packing for phones: 0m52s so far, about 0m07s left and a bit more text"
    for ln in (long_old, "[###] 9% short"):
        t_old.write("\r" + ln[:109].ljust(109))
    check("terminal (old redraw reproduced): an 80-column terminal wrapped it and kept leftovers", len(t_old.screen()) > 1)
    import shutil
    shutil.rmtree(tmp, ignore_errors=True)


def clean_checks():
    """worker/clean.py (worker/start.sh --clean) on a stand-in worker folder: lists sizes, --dry-run deletes nothing,
    'N' deletes nothing, --yes deletes only its own targets; worker/.env, the scripts and a symlinked folder's target stay."""
    import contextlib
    import io
    import subprocess
    import clean as C
    root = pathlib.Path(tempfile.mkdtemp(prefix="clean-"))
    wk, outside = root / "worker", root / "outside"
    for d in ("jobs/j1/out", "outbox/j2/bundle", "logs"):
        (wk / d).mkdir(parents=True)
    outside.mkdir()
    (wk / "jobs/j1/out/scene.blend").write_bytes(b"b" * 300_000)
    (wk / "outbox/j2/bundle/house.glb").write_bytes(b"g" * 2000)
    (wk / "logs/a.log").write_text("log")
    (wk / ".timings.json").write_text("{}")
    (wk / ".env").write_text("WORKER_TOKEN=secret-not-to-delete")
    (wk / "run.py").write_text("# script")
    (outside / "keep.txt").write_text("outside worker/")
    (wk / "jobs/link").symlink_to(outside, target_is_directory=True)
    old = C.WORKER
    C.WORKER = wk
    try:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = C.main(["--dry-run"])
        out = buf.getvalue()
        check("clean --dry-run: lists jobs, outbox, logs, timings with sizes and a total; deletes nothing",
              rc == 0 and "worker/jobs/" in out and "293.0 kB" in out and "worker/outbox/" in out and "worker/.timings.json" in out
              and "in all" in out and "Dry run" in out and (wk / "jobs/j1/out/scene.blend").exists(), out)
        import builtins
        real_input = builtins.input
        builtins.input = lambda _p="": "n"
        with contextlib.redirect_stdout(io.StringIO()):
            rc = C.main([])
        builtins.input = real_input
        check("clean: answering N deletes nothing", rc == 1 and (wk / "logs/a.log").exists())
        with contextlib.redirect_stdout(io.StringIO()) as buf2:
            rc = C.main(["--yes"])
        check("clean --yes: its targets go; worker/.env, scripts and a symlinked folder's target outside worker/ stay",
              rc == 0 and not any((wk / n).exists() for n in ("jobs", "outbox", "logs", ".timings.json"))
              and (wk / ".env").read_text().startswith("WORKER_TOKEN") and (wk / "run.py").exists()
              and (outside / "keep.txt").exists() and "freed" in buf2.getvalue(), sorted(os.listdir(wk)))
        try:
            C.remove(wk / ".env")
            refused = False
        except RuntimeError:
            refused = True
        check("clean: refuses to delete worker/.env or anything not on its list", refused and (wk / ".env").exists())
    finally:
        C.WORKER = old
    r = subprocess.run(["bash", str(ROOT / "worker/start.sh"), "--clean", "--dry-run"], capture_output=True, text=True, timeout=60, cwd=ROOT)
    check("start.sh --clean --dry-run runs worker/clean.py (lists, deletes nothing)", r.returncode == 0
          and ("Dry run" in r.stdout or "Nothing to clean" in r.stdout), (r.returncode, r.stdout[-300:], r.stderr[-300:]))
    import shutil
    shutil.rmtree(root, ignore_errors=True)


def extra(api, work, trace):
    """Resilience: retries, outbox, resume, reuse after requeue, heartbeat stop, Ctrl-C, payload budget, doctor."""
    once = ["--api", api, "--once", "--fast", "--workdir", work]
    outbox = pathlib.Path(OUTBOX)
    # 10. flaky web app: 503 and 429 on uploads are retried with backoff
    STUB.add("job5", trace)
    STUB.flaky["job5"] = 4
    rc = W.main(once)
    check("job5: 503/429 on uploads retried, then READY", rc == 0 and STUB.jobs["job5"]["status"] == "READY"
          and sum(1 for e in STUB.events if e[0].startswith("file-") and e[1] == "job5") == 4, (rc, STUB.jobs["job5"]["status"]))
    # 11. web app down during upload: nothing lost, nothing failed; the bundle waits in the outbox, delivered later
    STUB.add("job6", trace)
    STUB.down.add("job6")
    rc = W.main(once)
    mp = outbox / "job6" / "manifest.json"
    m = json.loads(mp.read_text()) if mp.exists() else {}
    check("job6: uploads keep failing -> not FAILED, bundle and manifest kept in the outbox", rc == 1
          and STUB.jobs["job6"]["status"] == "PACKING" and STUB.jobs["job6"]["error"] is None and len(m.get("files", {})) >= 7
          and "house.blend" not in m.get("files", {}), (rc, STUB.jobs["job6"]["status"], m.get("files")))
    STUB.down.discard("job6")
    n0, b0 = len(STUB.events), BUILDS.get("job6")
    rc = W.main(once)                                    # nothing queued: the run delivers the outbox first
    ev = STUB.events[n0:]
    check("job6: next run delivers the outbox (no rebuild) -> READY, outbox empty",
          rc == 0 and STUB.jobs["job6"]["status"] == "READY" and BUILDS.get("job6") == b0 and not (outbox / "job6").exists()
          and ("done", "job6", 200) in ev, [e for e in ev if e[1] == "job6"][:5])
    up6 = {rel: d for (jid, rel), (d, _) in STUB.files.items() if jid == "job6"}
    check("job6: delivered bytes equal the build", up6 == EXPECTED["job6"], sorted(set(up6) ^ set(EXPECTED["job6"])))
    # 12. resume: files already uploaded under this claim are not sent again
    STUB.add("job7", trace)
    calls = {"n": 0}
    real_put = W.Api.put_file

    def put_then_die(self, jid, rel, path):              # the 3rd upload dies with the network
        calls["n"] += 1
        if jid == "job7" and calls["n"] == 3:
            raise W.NetworkError("cable pulled")
        return real_put(self, jid, rel, path)
    W.Api.put_file = put_then_die
    W.main(once)
    W.Api.put_file = real_put
    n0 = len(STUB.events)
    rc = W.main(once)
    sent = [e[2] for e in STUB.events[n0:] if e[0] == "file" and e[1] == "job7"]
    check("job7: resume uploads only what was not sent before", rc == 0 and STUB.jobs["job7"]["status"] == "READY"
          and len(sent) == len(EXPECTED["job7"]) - 2, (rc, len(sent), len(EXPECTED["job7"])))
    # 13. requeued while the web app was unreachable: the same job claimed again reuses the finished bundle
    STUB.add("job8", trace)
    STUB.down.add("job8")
    W.main(once)
    STUB.down.discard("job8")
    STUB.jobs["job8"]["status"] = "QUEUED"               # the web app's 3 h requeue
    STUB.queue.append(STUB.jobs["job8"]["job"])
    b0 = BUILDS["job8"]
    rc = W.main(once)                                    # flush sees 409 (keeps it), claim gets job8 again
    check("job8: requeued job reuses the outbox bundle (no second build) -> READY",
          rc == 0 and BUILDS["job8"] == b0 and STUB.jobs["job8"]["status"] == "READY" and not (outbox / "job8").exists(),
          (rc, BUILDS["job8"], b0, STUB.jobs["job8"]["status"]))
    # 14. done went through but its answer was lost: the repeated done (409 "is READY") counts as success
    STUB.add("job9", trace)
    real_done = W.Api.done
    lost = {"n": 0}

    def done_lost(self, jid):
        r = real_done(self, jid)
        if jid == "job9" and not lost["n"]:
            lost["n"] = 1
            raise W.NetworkError("answer lost")
        return r
    W.Api.done = done_lost
    W.main(once)
    W.Api.done = real_done
    rc = W.main(once)
    check("job9: lost done answer -> repeated done (409 READY) = success, outbox empty",
          rc == 0 and ("done", "job9", 409) in STUB.events and not (outbox / "job9").exists(), rc)
    # 15. heartbeat: an admin fails the job while it bakes -> the step is killed, nothing uploaded, no fail posted
    STUB.add("job10", dict(trace, sleep=True))
    STUB.kill_after_hb["job10"] = 3
    t0, n0 = time.time(), len(STUB.events)
    rc = W.main(once)
    ev = STUB.events[n0:]
    check("job10: heartbeats sent; job failed elsewhere -> bake stopped within seconds, no files, no fail",
          rc == 1 and time.time() - t0 < 20 and STUB.jobs["job10"]["error"] == "failed by an admin"
          and ("heartbeat", "job10", 200) in ev and not any(e[0] in ("file", "fail", "done") for e in ev), (rc, round(time.time() - t0, 1), ev[-4:]))
    bodies = [b.get("progress") for b in STUB.hb_bodies.get("job10", []) if b.get("progress")]
    check("job10: heartbeats carry the progress (percent < 100, step n/N, label, seconds left)",
          bodies and all(0 <= x["percent"] < 100 and x["step"] == 1 and x["steps"] == 1 and x["label"] == "baking the day light"
                         and x["etaSec"] > 0 for x in bodies), bodies[:2])
    # 15b. the project is deleted on the site while it bakes: heartbeat says so -> step stopped, everything local removed
    STUB.add("job13", dict(trace, sleep=True))
    STUB.delete_after_hb["job13"] = 2
    pathlib.Path(OUTBOX, "job13").mkdir(parents=True, exist_ok=True)        # a stale outbox entry of that job
    W.Outbox(OUTBOX).save("job13", {"jobId": "job13", "files": {}, "uploaded": [], "created": time.time()})
    t0, n0 = time.time(), len(STUB.events)
    rc = W.main(once)
    ev = STUB.events[n0:]
    check("job13: project deleted mid-bake -> step stopped within seconds, no fail/files, work folder and outbox removed",
          rc == 1 and time.time() - t0 < 20 and ("heartbeat", "job13", "deleted") in ev and not any(e[0] in ("file", "fail", "done") for e in ev)
          and not (pathlib.Path(work) / "job13").exists() and not (outbox / "job13").exists()
          and any(pathlib.Path(LOGS).glob("*_build_job13_deleted.log")), (rc, ev[-3:], sorted(os.listdir(work))))
    # 16. Ctrl-C during the bake: the step stops, the job goes back to the queue (release), exit 130
    STUB.add("job11", dict(trace, sleep=True))
    threading.Timer(1.5, lambda: os.kill(os.getpid(), signal.SIGINT)).start()
    t0, n0 = time.time(), len(STUB.events)
    rc = W.main(once)
    ev = STUB.events[n0:]
    check("job11: Ctrl-C -> bake killed, job released to the queue, exit 130",
          rc == 130 and time.time() - t0 < 20 and ("release", "job11", 200) in ev and STUB.jobs["job11"]["status"] == "QUEUED"
          and not any(e[0] in ("file", "fail") for e in ev), (rc, ev[-3:]))
    STUB.queue = [j for j in STUB.queue if j["id"] != "job11"]
    signal.signal(signal.SIGINT, signal.default_int_handler)
    # 17. payload budget: each file under the per-file cap, the house over 30 MB -> FAILED, nothing uploaded
    STUB.add("job12", dict(trace, huge=True))
    n0 = len(STUB.events)
    rc = W.main(once)
    err = STUB.jobs["job12"]["error"] or ""
    check("job12: over the 30 MB budget -> FAILED with a clear reason, no uploads", rc == 1 and "over the 30 MB budget" in err
          and "Biggest files" in err and not any(e[0] == "file" for e in STUB.events[n0:]), err[:200])
    # 18. doctor: settings, reachability and token against the stub
    res = {c["name"]: c for c in D.check_api(api, TOKEN)}
    check("doctor: API reachable and token accepted", res["web app reachable"]["status"] == "ok" and res["worker token accepted"]["status"] == "ok", res)
    res = {c["name"]: c for c in D.check_api(api, "wrong-token-0123456789")}
    check("doctor: wrong token -> FAIL with a fix", res["worker token accepted"]["status"] == "fail" and "WORKER_TOKEN" in res["worker token accepted"]["fix"], res)
    res = {c["name"]: c for c in D.check_api("http://127.0.0.1:9", TOKEN)}
    check("doctor: unreachable API -> FAIL", res["web app reachable"]["status"] == "fail", res)
    res = {c["name"]: c for c in D.check_settings("http://example.com", "short")}
    check("doctor: short token and plain-http remote URL -> FAIL", res["WORKER_TOKEN"]["status"] == "fail" and res["web app address"]["status"] == "fail", res)
    res = {c["name"]: c for c in D.check_settings("http://localhost:3100", TOKEN)}
    check("doctor: localhost over http and a good token -> ok", res["WORKER_TOKEN"]["status"] == "ok" and res["web app address"]["status"] == "ok", res)


if __name__ == "__main__":
    sys.exit(main())
