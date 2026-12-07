"""Self-check for the plan_src.json route (M3): converter, schema, build_plan.py --src/--base and diff_plan.py on the
real house. usage: test_plan_src_json.py"""
import copy
import json
import pathlib
import random
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import diff_plan  # noqa: E402
import plan_src  # noqa: E402
import plan_src_json as P  # noqa: E402
import plan_src_to_json  # noqa: E402

PY = sys.executable
tmp = pathlib.Path(tempfile.mkdtemp(prefix="plan_src_test_"))
ok = lambda m: print("ok  ", m)

# 1. converter is deterministic, fits the schema, and data/plan_src.json is up to date
t1, t2 = plan_src_to_json.text(), plan_src_to_json.text()
assert t1 == t2
doc = json.loads(t1)
assert P.validate(doc) == [], P.validate(doc)
assert (ROOT / "data/plan_src.json").read_text() == t1, "data/plan_src.json is stale: run tools/plan_src_to_json.py"
ok("converter deterministic, schema-valid, data/plan_src.json current")

# 2. the namespace has plan_src.py's names and values (tuples where it has tuples)
S = P.namespace(doc)
for k in [k for k in dir(plan_src) if k.isupper() and k != "PX_PER_FT"]:   # PX_PER_FT is derived (float rounding)
    a, b = getattr(plan_src, k), getattr(S, k)
    assert json.dumps(a) == json.dumps(b), k            # same numbers and nesting
for k in ("WALLS", "DOORS", "ROOMS", "HEADERS", "WINDOWS"):
    assert getattr(plan_src, k) == getattr(S, k), k     # same tuple shapes
ok("namespace == plan_src.py for every constant")

# 3. the JSON route writes byte-identical plan.json
out = tmp / "plan.json"
subprocess.run([PY, str(ROOT / "tools/build_plan.py"), "--src", str(ROOT / "data/plan_src.json"), "--out", str(out), "--no-overlay"],
               check=True, capture_output=True)
assert out.read_bytes() == (ROOT / "data/plan.json").read_bytes(), "JSON route differs from data/plan.json"
ok("build_plan.py --src data/plan_src.json == data/plan.json (byte for byte)")

ref = json.loads((ROOT / "data/plan.json").read_text())
bad, lines = diff_plan.diff(json.loads(out.read_text()), ref)
assert bad == 0 and "worst   0.0 cm" in lines[0], lines
ok("diff_plan: identical plan passes with 0.0 cm")

# 4. diff_plan catches a 6 cm wall shift and a missing door, and passes a 4 cm shift
p = copy.deepcopy(ref)
p["walls"][0]["rect"][2] += 0.04
assert diff_plan.diff(p, ref)[0] == 0
p["walls"][0]["rect"][2] += 0.02
p["doors"].pop()
bad, lines = diff_plan.diff(p, ref)
assert bad == 2 and any("out_n_a vs out_n_a: 6.0 cm" in s for s in lines) and any("only in ref: d_t" in s for s in lines), lines
ok("diff_plan: 4 cm passes, 6 cm wall and a missing door fail")

# 5. an editor-style trace (own scale and origin, each drawn line off by up to 1.6 px, trace keys only) merged into the base
#    reproduces the plan within 5 cm
rnd = random.Random(7)
k, o = 0.8, (40.0, 25.0)              # the editor saw the image at 80 % and put its origin elsewhere
jit = {}                              # one error per drawn line: clicks snap to the same detected line, so edges rooms
J = lambda axis, v: jit.setdefault((axis, v), rnd.uniform(-1.6, 1.6))   # and walls share stay shared (furnish.py needs that)
f = lambda x, y: [round(o[0] + (x - doc["origin"][0]) * k + J(0, x), 2), round(o[1] + (y - doc["origin"][1]) * k + J(1, y), 2)]
trace = {"format": "plan_src/1", "px_per_m": doc["px_per_m"] * k, "origin": list(o)}
for key in P.TRACE_KEYS:
    trace[key] = copy.deepcopy(doc[key])
    for it in trace[key]:
        for r in (it["rects"] if key == "rooms" else [it["rect"]]):
            r[0:2], r[2:4] = f(*r[0:2]), f(*r[2:4])
        if key == "doors":
            it["hinge"], it["leaf_end"] = f(*it["hinge"]), f(*it["leaf_end"])
        if key == "rooms":
            it["label"] = f(*it["label"])
assert P.validate(trace) == [], P.validate(trace)
(tmp / "trace.json").write_text(json.dumps(trace))
out2 = tmp / "plan_trace.json"
subprocess.run([PY, str(ROOT / "tools/build_plan.py"), "--src", str(tmp / "trace.json"), "--base", str(ROOT / "data/plan_src.json"),
                "--out", str(out2), "--no-overlay"], check=True, capture_output=True)
new = json.loads(out2.read_text())
bad, lines = diff_plan.diff(new, ref, gated=("walls", "doors", "windows", "headers", "rooms"))
assert bad == 0, "\n".join(lines)
assert len(new["furniture"]) == len(ref["furniture"]) and new["stairs"] == ref["stairs"] and new["basement"]["walls"] == ref["basement"]["walls"]
ok("trace at 80 % scale, moved origin, lines off by up to 1.6 px, merged with --base: within 5 cm; stairs and basement unchanged")

# 6. the schema refuses broken documents
broken = [
    ("missing walls", {kk: v for kk, v in trace.items() if kk != "walls"}),
    ("bad id", dict(trace, walls=[{"id": "1 bad", "rect": [0, 0, 1, 1]}])),
    ("NaN", dict(trace, walls=[{"id": "w", "rect": [0, 0, float("nan"), 1]}])),
    ("swapped rect", dict(trace, walls=[{"id": "w", "rect": [5, 0, 1, 1]}])),
    ("duplicate ids", dict(trace, walls=[{"id": "w", "rect": [0, 0, 1, 1]}, {"id": "w", "rect": [0, 0, 2, 1]}])),
    ("unknown key", dict(trace, evil=1)),
    ("door state", dict(trace, doors=[dict(trace["doors"][0], state="ajar")])),
    ("bad format", dict(trace, format="plan_src/9")),
    ("room type", dict(trace, rooms=[dict(trace["rooms"][0], type="garage")])),
]
for name, d in broken:
    assert P.validate(d), name
ok(f"schema refuses {len(broken)} broken documents")
typed = dict(trace, rooms=[dict(trace["rooms"][0], type="kitchen")] + trace["rooms"][1:])
assert P.validate(typed) == [], P.validate(typed)
assert P.namespace(typed).ROOM_TYPES[trace["rooms"][0]["id"]] == "kitchen"
assert [P.room_type({"name": n}) for n in ("Master Bed Room", "HALL", "W.C.", "Puja", "Sit-out")] == ["bedroom", "living", "other", "pooja", "other"]
assert P.room_type({"name": "Toilet"}) == "toilet" and P.room_type({"name": "Front Porch"}) == "verandah"
ok("optional room type accepted, inferred from the name when missing")

# 7. overlay check: the current trace scores 95.9% (build_plan.py's number); walls moved 8 px off the ink fail
import check_overlay  # noqa: E402
sc = check_overlay.measure(doc)[0] * 100
assert abs(sc - 95.93) < 0.01, sc
off = copy.deepcopy(doc)
for w in off["walls"]:
    w["rect"] = [w["rect"][0] + 8, w["rect"][1] + 8, w["rect"][2] + 8, w["rect"][3] + 8]
sc_off = check_overlay.measure(off)[0] * 100
assert sc_off < 95, sc_off
ok(f"check_overlay: current trace {sc:.2f}%, walls 8 px off {sc_off:.1f}% (fails the 95% gate)")

# 8. snap lines: plan/floor-plan.lines.json is what scan_lines.py gives today, and its lines sit under the trace
import scan_lines  # noqa: E402
lines = scan_lines.scan(ROOT / "plan/floor-plan.png")
stored = json.loads((ROOT / "plan/floor-plan.lines.json").read_text())
assert stored["h"] == lines["h"] and stored["v"] == lines["v"], "plan/floor-plan.lines.json is stale: run tools/scan_lines.py"
share, _ = scan_lines.score(doc, lines)
assert share >= 0.7, share
ok(f"scan_lines: {len(lines['h'])} + {len(lines['v'])} lines, {share * 100:.1f}% of traced wall faces on a line (the rest are joins)")
print("test_plan_src_json: ALL PASS")
