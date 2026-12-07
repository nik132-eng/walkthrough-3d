"""The worker against a stub of the web app's worker API (SaaS contract), no web app needed.
usage: python worker/test_fake_api.py           HTTP sequence with a stand-in build (seconds)
       python worker/test_fake_api.py --real    the same with the real pipeline on tools/fixtures/synth_house.json (~1.5 min)

Checks: 401 without the token; 204 -> "no job queued"; claim -> image -> status BUILDING/LIGHTING/PACKING in order ->
PUT of every bundle file under its relative path -> done; uploaded bytes equal the bundle; a trace with no rooms ->
fail with the reason and the log tail; status/upload for an unknown job -> 409 (the stub enforces the contract)."""
import json
import pathlib
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "worker"))
import run as W  # noqa: E402

TOKEN = "test-token-0123456789"
REAL = "--real" in sys.argv


class Stub:
    def __init__(self):
        self.queue, self.jobs, self.events, self.files = [], {}, [], {}

    def add(self, jid, trace, intake=None, image=b"\x89PNG\r\n\x1a\nfake", miss_once=False):
        job = {"id": jid, "houseId": "h_" + jid, "slug": "test-" + jid, "version": 1, "trace": trace,
               "intake": intake or {"stylePreset": "cool"}, "hasImage": image is not None}
        self.queue.append(job)
        job["hasImage"] = True                         # job3 says it has one but the web app answers 404
        self.jobs[jid] = {"job": job, "status": "QUEUED", "image": image, "error": None, "miss_once": miss_once, "done": 0}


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
        if not running:
            STUB.events.append((action, jid, 409))
            return self.reply(409, {"error": "job not running"})
        if action == "image" and method == "GET":
            if j["image"] is None:
                STUB.events.append(("image", jid, 404))
                return self.reply(404, {"error": "No image"})
            STUB.events.append(("image", jid, 200))
            return self.reply(200, j["image"], "image/png")
        if action == "status" and method == "POST":
            st = json.loads(data)["status"]
            if st not in ("BUILDING", "LIGHTING", "PACKING"):
                return self.reply(400, {"error": "bad status"})
            j["status"] = st
            STUB.events.append(("status", jid, st))
            return self.reply(200, {"ok": True})
        if action == "files" and method == "PUT":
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


def fake_build(self):
    """Stand-in for Job.build: the same notifications and a small bundle, no Blender."""
    self.prepare()
    for st in ("BUILDING", "LIGHTING", "PACKING"):
        self.notify(st, f"fake {st.lower()}")
    b = self.dir / "bundle"
    (b / "lm").mkdir(parents=True, exist_ok=True)
    (b / "tex").mkdir(parents=True, exist_ok=True)
    for rel, data in (("assets.json", b'{"glb":"house.glb"}'), ("house.glb", b"glTF" + bytes(range(256))), ("plan.json", b"{}"),
                      ("materials.json", b"{}"), ("lightmaps.json", b"{}"), ("lm/fc_day.ktx2", b"\xabKTX 20" * 50),
                      ("tex/tile_beige.ktx2", b"x" * (5_000_000 if self.trace.get("oversize") else 1000))):
        (b / rel).write_bytes(data)
    files = self.bundle_files()
    self.check_bundle(files)
    return files


results = []


def check(name, ok, detail=""):
    results.append(ok)
    print(("ok   " if ok else "FAIL ") + name + (f"  {detail}" if detail and not ok else ""))


def main():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    api = f"http://127.0.0.1:{srv.server_address[1]}"
    work = tempfile.mkdtemp(prefix="worker-test-")
    import os
    os.environ["WORKER_TOKEN"] = TOKEN
    if not REAL:
        W.Job.build = fake_build

    # 1. auth
    code, _, _ = W.Api(api, "wrong").req("POST", "/api/worker/jobs/claim", {})
    check("wrong token -> 401", code == 401, code)
    # 2. nothing queued
    rc = W.main(["--api", api, "--once", "--fast", "--workdir", work])
    check("empty queue -> 204, exit 0", rc == 0 and STUB.events[-1] == ("claim", None, 204), STUB.events[-1:])
    # 3. a good job
    trace = json.loads((ROOT / "tools/fixtures/synth_house.json").read_text())
    STUB.add("job1", trace, {"stylePreset": "cool", "rooms": [{"id": "kitchen", "type": "kitchen"}, {"id": "bedroom", "type": "other"}]})
    n0 = len(STUB.events)
    rc = W.main(["--api", api, "--once", "--fast", "--workdir", work])
    ev = STUB.events[n0:]
    kinds = [e[0] for e in ev]
    statuses = [e[2] for e in ev if e[0] == "status"]
    check("job1: exit 0 and READY", rc == 0 and STUB.jobs["job1"]["status"] == "READY", (rc, STUB.jobs["job1"]["status"]))
    check("job1: claim, image, statuses, files, done in that order",
          kinds[:2] == ["claim", "image"] and kinds[-1] == "done" and set(kinds[2:-1]) == {"status", "file"}
          and kinds.index("file") > max(i for i, k in enumerate(kinds) if k == "status"), kinds)
    check("job1: statuses BUILDING -> LIGHTING -> PACKING", statuses == ["BUILDING", "LIGHTING", "PACKING"], statuses)
    bundle = pathlib.Path(work) / "job1" / "bundle"
    local = {p.relative_to(bundle).as_posix(): p.read_bytes() for p in bundle.rglob("*") if p.is_file()}
    up = {rel: d for (jid, rel), (d, _) in STUB.files.items() if jid == "job1"}
    check("job1: every bundle file uploaded byte for byte under its path", local == up and len(up) >= 7,
          sorted(set(local) ^ set(up)))
    need = {"assets.json", "house.glb", "plan.json", "materials.json", "lightmaps.json"}
    check("job1: bundle has the contract's files", need <= set(up) and any(k.startswith("lm/") for k in up) and any(k.startswith("tex/") for k in up), sorted(up))
    ct = {rel: c for (jid, rel), (_, c) in STUB.files.items() if jid == "job1"}
    check("job1: content types", ct.get("house.glb") == "model/gltf-binary" and ct.get("assets.json") == "application/json", ct)
    intake = json.loads((pathlib.Path(work) / "job1" / "intake.json").read_text())
    src = json.loads((pathlib.Path(work) / "job1" / "plan_src.json").read_text())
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
    # 7. a short token is refused by the worker itself
    os.environ["WORKER_TOKEN"] = "short"
    try:
        W.main(["--api", api, "--once"])
        check("token under 16 characters refused", False)
    except SystemExit as e:
        check("token under 16 characters refused", "16" in str(e), e)
    os.environ["WORKER_TOKEN"] = TOKEN
    # 8. contract: a finished job is not running any more
    code, _, _ = W.Api(api, TOKEN).req("POST", "/api/worker/jobs/job1/status", {"status": "BUILDING"})
    check("status on a READY job -> 409", code == 409, code)
    srv.shutdown()
    print(f"test_fake_api: {'ALL PASS' if all(results) else 'FAILED'} ({sum(results)}/{len(results)})" + (" [real pipeline]" if REAL else ""))
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
