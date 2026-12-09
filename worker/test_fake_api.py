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
no status/files/done; an unreadable image, a missing image and a refused POST (409) -> fail with a short reason."""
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

    def add(self, jid, trace, intake=None, image=b"\x89PNG\r\n\x1a\nfake", miss_once=False, kind="BUILD", refuse_trace=False):
        job = {"id": jid, "kind": kind, "houseId": "h_" + jid, "slug": "test-" + jid, "version": 1, "trace": trace,
               "intake": intake or {"stylePreset": "cool"}, "hasImage": image is not None}
        self.queue.append(job)
        job["hasImage"] = True                         # job3 says it has one but the web app answers 404
        self.jobs[jid] = {"job": job, "status": "QUEUED", "image": image, "error": None, "miss_once": miss_once, "done": 0,
                          "refuse_trace": refuse_trace, "draft": None, "report": None}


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
        if action == "heartbeat" and method == "POST" and running:
            STUB.hb[jid] = STUB.hb.get(jid, 0) + 1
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
            return self.reply(200, j["image"], "image/png")
        if action == "release" and method == "POST":
            j["status"] = "QUEUED"
            STUB.queue.append(j["job"])
            STUB.events.append(("release", jid, 200))
            return self.reply(200, {"ok": True, "status": "QUEUED"})
        kind = j["job"]["kind"]
        if action in ("status", "files", "done") and kind != "BUILD" or action == "trace" and kind != "TRACE":
            STUB.events.append((action, jid, 409))                     # contract: a TRACE job never builds, a BUILD never traces
            return self.reply(409, {"error": f"Not a {'BUILD' if action != 'trace' else 'TRACE'} job"})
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
            self.run("bake", [sys.executable, "-c", "import time; time.sleep(60)"])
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
    jobs3 = [{"id": "a", "kind": "TRACE", "slug": "alkesh-home", "version": 1}, {"id": "b", "kind": "BUILD", "slug": "new-qqyw", "version": 2}]
    pt = W.plan_text(jobs3, False)
    check("--drain plan: lists every waiting job, its kind, project and a time, and the total",
          "2 job(s) waiting" in pt and "auto-trace" in pt and "alkesh-home" in pt and "build" in pt and "new-qqyw" in pt and "about" in pt, pt)
    check("--drain plan: empty queue says so", W.plan_text([], False) == "nothing is waiting")
    st = W.summary_text([{"what": "build", "slug": "x", "ok": True, "sec": 900.0}, {"what": "auto-trace", "slug": "y", "ok": False, "sec": 8.0}])
    check("--drain summary: result and real time per job, totals", "1 of 2 job(s) done" in st and "FAILED" in st and "15m00s" in st, st)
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
    code, _, _ = W.Api(api, TOKEN).req("POST", "/api/worker/jobs/job1/trace", {"trace": {}, "report": {}})
    check("trace POST on a BUILD job -> 409", code == 409, code)

    if not REAL:
        extra(api, work, trace)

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
