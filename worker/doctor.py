"""Checks this machine before the worker starts, and says in plain words how to fix what is missing.

  python3 worker/doctor.py [--api URL] [--skip-blender] [--json]        (worker/start.sh runs it first)

Reads WALK_API (or --api) and WORKER_TOKEN from the environment (worker/start.sh loads worker/.env). Exit 0 when nothing
is marked FAIL. Python 3.10+ stdlib only; never prints the token.
"""
import argparse
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "worker"))
import run as W  # noqa: E402  (same interpreter defaults as the worker)

VENV_FIX = ("python3 -m venv .venv && .venv/bin/pip install pillow numpy scipy opencv-python-headless pypdfium2 ezdxf "
            "&& .venv/bin/pip install --no-deps rapidocr-onnxruntime==1.2.3 && .venv/bin/pip install onnxruntime pyclipper shapely pyyaml six")
BPY_FIX = "uv venv --python 3.11 .venv-bpy && uv pip install --python .venv-bpy/bin/python bpy==5.0.1 numpy   (Blender 5.0 as a Python module; needs Python 3.11)"


def item(name, status, detail="", fix=""):
    return {"name": name, "status": status, "detail": detail, "fix": fix}


def run(cmd, timeout=60):
    try:
        p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout + p.stderr).strip()
    except FileNotFoundError:
        return 127, "not found"
    except subprocess.TimeoutExpired:
        return 124, f"no answer in {timeout} s"


def check_python():
    v = sys.version_info
    ok = v >= (3, 10)
    return [item("Python", "ok" if ok else "fail", f"{v.major}.{v.minor}.{v.micro}",
                 "" if ok else "Install Python 3.11 (python.org or your package manager) and run start.sh again")]


def check_tools_python():
    out = []
    rc, txt = run([W.PY, "-c", "import numpy, scipy, PIL, cv2; print(cv2.__version__)"])
    out.append(item("plan tools (numpy, scipy, pillow, opencv)", "ok" if rc == 0 else "fail",
                    f"{W.PY}: opencv {txt.splitlines()[-1] if rc == 0 and txt else txt[-200:]}",
                    "" if rc == 0 else f"From the repo folder: {VENV_FIX}"))
    rc, txt = run([W.PY, "-c", "import rapidocr_onnxruntime"], timeout=120)
    out.append(item("auto-trace OCR (rapidocr)", "ok" if rc == 0 else "warn",
                    "" if rc == 0 else "missing: auto-trace then names rooms 'Room N' and guesses the scale from the walls",
                    "" if rc == 0 else ".venv/bin/pip install --no-deps rapidocr-onnxruntime==1.2.3 && .venv/bin/pip install onnxruntime pyclipper shapely pyyaml six"))
    rc, txt = run([W.PY, "-c", "import pypdfium2, ezdxf"], timeout=60)
    out.append(item("PDF and DXF plans (pypdfium2, ezdxf)", "ok" if rc == 0 else "warn",
                    "" if rc == 0 else "missing: auto-trace refuses PDF and DXF uploads (PNG, JPEG and WebP still work)",
                    "" if rc == 0 else ".venv/bin/pip install pypdfium2 ezdxf"))
    return out


def check_node():
    rc, txt = run([W.NODE, "--version"])
    m = re.match(r"v(\d+)", txt or "")
    if rc != 0 or not m:
        return [item("Node.js", "fail", txt[-200:], "Install Node.js 20 or newer (nodejs.org), then run start.sh again")]
    out = [item("Node.js", "ok" if int(m.group(1)) >= 20 else "fail", txt,
                "" if int(m.group(1)) >= 20 else "Node.js 20 or newer is needed (nodejs.org)")]
    have = (ROOT / "tools/node_modules/@gltf-transform").exists()
    out.append(item("packing tools (tools/node_modules)", "ok" if have else "fail", "", "" if have else "cd tools && npm ci"))
    return out


def check_blender(skip):
    if skip:
        return [item("Blender (bpy)", "warn", "not checked (--skip-blender); builds fail without it", BPY_FIX)]
    rc, txt = run([W.BPY, "-c", "import bpy; print(bpy.app.version_string)"], timeout=240)
    return [item("Blender (bpy)", "ok" if rc == 0 else "fail",
                 f"{W.BPY}: Blender {txt.splitlines()[-1]}" if rc == 0 and txt else f"{W.BPY}: {txt[-200:]}",
                 "" if rc == 0 else f"From the repo folder: {BPY_FIX}")]


def check_lfs():
    rc, txt = run(["git", "lfs", "version"])
    if rc != 0:
        return [item("git LFS", "warn", "not installed (the worker itself needs no LFS files; house 1 and the viewer do)",
                     "Install git-lfs (git-lfs.com), then: git lfs install && git lfs pull")]
    return [item("git LFS", "ok", txt.splitlines()[0])]


def check_disk(workdir):
    p = pathlib.Path(workdir)
    while not p.exists():
        p = p.parent
    free = shutil.disk_usage(p).free / 1e9
    st = "ok" if free >= 10 else "warn" if free >= 3 else "fail"
    return [item("free disk space", st, f"{free:.0f} GB free", "" if st == "ok" else "A build needs a few GB (Blender output); free some space")]


def check_settings(api, token):
    out = []
    if not token:
        out.append(item("WORKER_TOKEN", "fail", "not set",
                        "Put WORKER_TOKEN=... in worker/.env: the same value as WORKER_TOKEN in the web app's settings (Vercel env vars)"))
    elif len(token) < 16:
        out.append(item("WORKER_TOKEN", "fail", f"only {len(token)} characters",
                        "WORKER_TOKEN must be 16+ characters and equal to the web app's WORKER_TOKEN (set both)"))
    else:
        out.append(item("WORKER_TOKEN", "ok", f"set ({len(token)} characters)"))
    if not api:
        out.append(item("web app address", "fail", "not set", "Put WALK_API=https://your-site.vercel.app in worker/.env"))
        return out
    u = urllib.parse.urlparse(api)
    local = u.hostname in ("localhost", "127.0.0.1", "::1")
    if u.scheme not in ("http", "https") or not u.hostname:
        out.append(item("web app address", "fail", api, "WALK_API must look like https://your-site.vercel.app"))
    elif u.scheme == "http" and not local:
        out.append(item("web app address", "fail", f"{api} (plain http would send the token unencrypted)", "Use the https:// address of the site"))
    else:
        out.append(item("web app address", "ok", api))
    return out


def check_api(api, token):
    """Reachable (any answer below 500 from /login) and the token accepted by GET /api/worker/ping."""
    base = api.rstrip("/")
    try:
        with urllib.request.urlopen(urllib.request.Request(base + "/login", headers={"User-Agent": "walkthrough-worker-doctor"}), timeout=15) as r:
            code = r.status
    except urllib.error.HTTPError as e:
        code = e.code
    except Exception as e:
        return [item("web app reachable", "fail", f"{type(e).__name__}: {str(e)[:150]}",
                     "Check WALK_API and this machine's internet connection; open the address in a browser"),
                item("worker token accepted", "fail", "not checked (web app not reachable)", "Fix the address first")]
    out = [item("web app reachable", "ok" if code < 500 else "fail", f"HTTP {code}",
                "" if code < 500 else "The site answers with an error; check its deployment logs")]
    try:
        with urllib.request.urlopen(urllib.request.Request(base + "/api/worker/ping", headers={"Authorization": f"Bearer {token}", "User-Agent": "walkthrough-worker-doctor"}), timeout=15) as r:
            body = json.loads(r.read() or b"{}")
            out.append(item("worker token accepted", "ok", f"{body.get('queued', '?')} job(s) waiting"))
    except urllib.error.HTTPError as e:
        if e.code == 401:
            out.append(item("worker token accepted", "fail", "the web app refused the token (401)",
                            "WORKER_TOKEN in worker/.env must equal WORKER_TOKEN in the web app's settings; after changing it on Vercel, redeploy"))
        elif e.code == 404:
            out.append(item("worker token accepted", "fail", "the web app has no /api/worker/ping (older version)",
                            "Deploy the latest web app (it must match this worker), then run start.sh again"))
        else:
            out.append(item("worker token accepted", "fail", f"HTTP {e.code}", "Check the web app's deployment logs"))
    except Exception as e:
        out.append(item("worker token accepted", "fail", f"{type(e).__name__}: {str(e)[:150]}", "Check the connection and try again"))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="check this machine before running the build worker")
    ap.add_argument("--api", default=os.environ.get("WALK_API"))
    ap.add_argument("--skip-blender", action="store_true", help="do not import bpy (slow on first run)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--workdir", default=str(ROOT / "worker/jobs"))
    a = ap.parse_args(argv)
    token = os.environ.get("WORKER_TOKEN", "")
    items = check_python() + check_tools_python() + check_node() + check_blender(a.skip_blender) + check_lfs() + check_disk(a.workdir)
    settings = check_settings(a.api, token)
    items += settings
    if all(s["status"] == "ok" for s in settings):
        items += check_api(a.api, token)
    fails = [i for i in items if i["status"] == "fail"]
    if a.json:
        print(json.dumps(items, indent=1))
    else:
        print("Worker check")
        for i in items:
            print(f"  {i['status'].upper():5} {i['name']}" + (f": {i['detail']}" if i["detail"] else ""))
            if i["status"] != "ok" and i["fix"]:
                print(f"        Fix: {i['fix']}")
        print("All set." if not fails else f"{len(fails)} problem(s) to fix (marked FAIL).")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
