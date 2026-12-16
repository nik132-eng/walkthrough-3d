"""Robustness of the SaaS route (a new house's trace -> build_plan.py --src -> plan.json -> viewer collision).

1. Valid traces from tools/gen_layouts.py (fixed seeds, every kind: rect, L, T, diagonal corner, one room, many rooms, tiny
   rooms; doors at corners, windows next to doors, thin and thick walls, sloppy joints) build without a crash and pass
   tools/audit_collision.py --quick with zero errors (no leaks, no standing inside things, every room reachable).
2. Odd but buildable traces (walls traced as single lines, an odd scale) build with a warning in meta.warnings.
3. Invalid traces (NaN, duplicate ids, a wall of no length, rooms on top of each other, a 1 m or 300 m house, too many
   walls, nothing traced) stop with exit code 2 and a one-line "error: ..." within seconds, and write no plan.json.

usage: .venv/bin/python tools/test_generic_robust.py [--seeds N] [--keep DIR]
Needs node (tools/audit_collision.mjs runs viewer/src/nav.js). Takes about two minutes.
"""
import argparse
import copy
import json
import pathlib
import subprocess
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import gen_layouts  # noqa: E402
from audit_collision import ERRORS  # noqa: E402

PY = sys.executable
FAILS = []


def check(ok, msg):
    print(("ok   " if ok else "FAIL ") + msg)
    if not ok:
        FAILS.append(msg)


def build(src, out, timeout=240):
    t = time.time()
    try:
        p = subprocess.run([PY, str(ROOT / "tools/build_plan.py"), "--src", str(src), "--out", str(out)],
                           capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None, "", f"timed out after {timeout} s", time.time() - t
    return p.returncode, p.stdout, p.stderr, time.time() - t


def audit(plan, js):
    p = subprocess.run([PY, str(ROOT / "tools/audit_collision.py"), str(plan), "--quick", "--json", str(js)],
                       capture_output=True, text=True, timeout=300)
    if not js.exists():
        return None, p.stdout + p.stderr
    return json.loads(js.read_text()), p.stdout


def valid_houses(tmp, per_kind):
    for kind in gen_layouts.KINDS:
        for seed in range(per_kind):
            doc, info = gen_layouts.make(100 + seed, kind)
            src, out, js = tmp / f"{kind}{seed}.json", tmp / f"{kind}{seed}.plan.json", tmp / f"{kind}{seed}.audit.json"
            src.write_text(json.dumps(doc))
            code, so, se, dt = build(src, out)
            if code != 0:
                check(False, f"{kind} seed {seed}: build failed ({code}): {se.strip()[-300:]}")
                continue
            res, txt = audit(out, js)
            if res is None:
                check(False, f"{kind} seed {seed}: audit crashed: {txt[-300:]}")
                continue
            msg = (f"{kind:5} seed {seed}: {info['rooms']} rooms, walls {info['interior_wall_m']}/{info['exterior_wall_m']} m, "
                   f"{info['px_per_m']:g} px/m, build {dt:.1f} s: {res['errors']} errors, {res['warnings']} warnings")
            if res["errors"]:
                msg += " " + "; ".join(f"{f['class']} at {f['at']}: {f['msg']}" for f in res["findings"] if f["class"] in ERRORS)[:400]
            check(res["errors"] == 0, msg)
            import audit_living                                   # the resident audit: every room, door and piece usable, one storey height
            _, lrep, _ = audit_living.audit(json.loads(out.read_text()), 0.05, paths=False)
            check(not lrep["errors"], f"{kind:5} seed {seed}: resident audit " +
                  ("ok" if not lrep["errors"] else "; ".join(e["msg"] for e in lrep["errors"][:3])[:300]))


def climb_houses(tmp, per_kind):
    """4. The same houses with a stair box injected (gen_layouts.add_stair, a U of 2.0 x 2.9 m): the stair climbs to the roof terrace
    (docs/upper-floor.md). Where an upper level is built, both audits find nothing wrong (a walker goes up, along the terrace and
    down again; furniture leaves the foot free). Where the box cannot be built (the stair head would not fit on the roof) the build
    says so in meta.warnings and the stair stays a blocked one. Both outcomes must happen over the set."""
    import audit_living
    built = refused = 0
    for kind in gen_layouts.KINDS:
        for seed in range(per_kind):
            doc, info = gen_layouts.make(100 + seed, kind)
            d = gen_layouts.add_stair(doc)
            if d is None:
                continue
            name = f"{kind}{seed}c"
            src, out, js = tmp / f"{name}.json", tmp / f"{name}.plan.json", tmp / f"{name}.audit.json"
            src.write_text(json.dumps(d))
            code, so, se, dt = build(src, out)
            if code != 0:
                check(False, f"{kind} seed {seed} with a stair: build failed ({code}): {se.strip()[-300:]}")
                continue
            plan = json.loads(out.read_text())
            res, txt = audit(out, js)
            if res is None:
                check(False, f"{kind} seed {seed} with a stair: audit crashed: {txt[-300:]}")
                continue
            warn = [w for w in plan["meta"].get("warnings", []) if w.startswith("No way up")]
            if plan.get("upper"):
                built += 1
                _, lrep, _ = audit_living.audit(plan, 0.05, paths=False)
                bad = [f"{f['class']}: {f['msg']}" for f in res["findings"] if f["class"] in ERRORS] + [e["msg"] for e in lrep["errors"]]
                check(not bad and not warn, f"{kind:5} seed {seed} + stair: up to the terrace, {res['errors']} collision errors, "
                      f"{len(lrep['errors'])} resident errors {'; '.join(bad)[:300]}")
            else:
                refused += 1
                check(bool(warn) and res["errors"] == 0, f"{kind:5} seed {seed} + stair: no way up said so ({warn[:1]}), {res['errors']} collision errors")
    check(built >= 2, f"{built} houses got a climbable stair, {refused} said why not")


def single_lines(doc):
    """Every wall traced as a line along its long side (thickness 0)."""
    d = copy.deepcopy(doc)
    for w in d["walls"]:
        r = w["rect"]
        if r[2] - r[0] < r[3] - r[1]:
            c = (r[0] + r[2]) / 2
            w["rect"] = [c, r[1], c, r[3]]
        else:
            c = (r[1] + r[3]) / 2
            w["rect"] = [r[0], c, r[2], c]
    return d


def odd_houses(tmp):
    doc, _ = gen_layouts.make(7, "rect")
    cases = {"single-line walls": (single_lines(doc), "single lines"),
             "drawing at 3x scale (a 3-4 m house)": (dict(copy.deepcopy(doc), px_per_m=doc["px_per_m"] * 3), "check the scale"),
             "drawing at 1/8 scale (an 80 m house)": (scaled(doc, 8), "check the scale")}
    for name, (d, want) in cases.items():
        src, out = tmp / "odd.json", tmp / "odd.plan.json"
        out.unlink(missing_ok=True)
        src.write_text(json.dumps(d))
        code, so, se, dt = build(src, out)
        if code != 0:
            check(False, f"{name}: should build with a warning, got exit {code}: {se.strip()[-300:]}")
            continue
        warns = json.loads(out.read_text())["meta"].get("warnings", [])
        res, txt = audit(out, tmp / "odd.audit.json") if "scale" not in name else ({"errors": 0}, "")   # wrong scale: build only
        errs = res["errors"] if res else "crash"
        check(any(want in w for w in warns) and (errs == 0 or "scale" in name), f"{name}: builds in {dt:.1f} s, audit errors {errs}, warns {warns[:2]}")
        (tmp / "odd.audit.json").unlink(missing_ok=True)


def scaled(doc, f):
    d = copy.deepcopy(doc)
    for key in ("walls", "headers", "windows", "doors"):
        for it in d.get(key, []):
            it["rect"] = [v * f for v in it["rect"]]
            for k in ("hinge", "leaf_end"):
                if k in it:
                    it[k] = [v * f for v in it[k]]
    for r in d["rooms"]:
        r["rects"] = [[v * f for v in q] for q in r["rects"]]
        r["label"] = [v * f for v in r["label"]]
    return d


def invalid_houses(tmp):
    doc, _ = gen_layouts.make(3, "rect")
    W = doc["walls"]
    cases = {}

    def case(name, d, want):
        cases[name] = (d, want)

    d = copy.deepcopy(doc); d["walls"][0]["rect"][0] = float("nan"); case("NaN coordinate", d, "expected number")
    d = copy.deepcopy(doc); d["walls"][1]["id"] = d["walls"][0]["id"]; case("duplicate wall ids", d, "duplicate ids")
    d = copy.deepcopy(doc); r = d["walls"][0]["rect"]; d["walls"][0]["rect"] = [r[0], r[1], r[0], r[1]]
    case("zero-length wall", d, "has no length")
    d = copy.deepcopy(doc); big = max(d["rooms"], key=lambda r: (r["rects"][0][2] - r["rects"][0][0]) * (r["rects"][0][3] - r["rects"][0][1]))
    d["rooms"].append(dict(copy.deepcopy(big), id="dup_room", name="Copy")); case("two rooms on one floor", d, "overlap")
    d = copy.deepcopy(doc); d["px_per_m"] = doc["px_per_m"] * 20; case("1 m house (scale x20)", d, "check the scale")
    case("300 m house (coordinates x30)", scaled(doc, 30), "check the scale")
    d = copy.deepcopy(doc); d["walls"] = [dict(W[0], id=f"w{i}") for i in range(2001)]; case("2001 walls", d, "more than")
    d = copy.deepcopy(doc); d["walls"] = []; d["rooms"] = []; case("nothing traced", d, "no walls")
    d = copy.deepcopy(doc); d["rooms"][0]["rects"] = [[1e9, 0, 1e9 + 5, 5]]; case("coordinate out of range", d, "above")
    for name, (d, want) in cases.items():
        src, out = tmp / "bad.json", tmp / "bad.plan.json"
        out.unlink(missing_ok=True)
        src.write_text(json.dumps(d))           # json.dumps writes NaN as the bare word NaN, as a careless exporter would
        code, so, se, dt = build(src, out, timeout=60)
        err = se.strip().splitlines()[-1] if se.strip() else ""
        check(code == 2 and err.startswith("error:") and want in err and not out.exists() and dt < 30,
              f"{name}: exit {code} in {dt:.1f} s, no plan.json written: {err[:160]}")


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--seeds", type=int, default=2, help="houses per kind")
    ap.add_argument("--keep", help="keep the generated traces, plans and audits in this folder")
    a = ap.parse_args(argv)
    with tempfile.TemporaryDirectory() as t:
        tmp = pathlib.Path(a.keep or t)
        tmp.mkdir(parents=True, exist_ok=True)
        t0 = time.time()
        invalid_houses(tmp)
        odd_houses(tmp)
        valid_houses(tmp, a.seeds)
        climb_houses(tmp, a.seeds)
        print(f"{time.time() - t0:.0f} s")
    print("test_generic_robust: " + ("ALL PASS" if not FAILS else f"{len(FAILS)} FAILED"))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
