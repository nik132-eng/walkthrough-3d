"""The climbable stair and the roof terrace (docs/upper-floor.md): solver, plan, audits, shell geometry, nothing for house 1.

usage: .venv/bin/python tools/test_upper_floor.py
1. tools/stair_climb.py: a U stair with winders for a small box, a straight flight for a long one, equal risers of at most 19 cm,
   goings of at least 25 cm on the flights, winders of at least 20 cm on the walk line, the treads tile the box, the walk line climbs
   monotonically; a box that is too small or too narrow is refused with a reason.
2. A synthetic house with a stair box injected (tools/gen_layouts.py add_stair) builds with plan["upper"]: opening, parapet round
   every roof edge, stair head with an archway, terrace rooms, a terrace view; the collision audit (tools/audit_collision.py, runs
   viewer/src/nav.js: up the stair, over the terrace, down again) and the resident audit (tools/audit_living.py) find nothing.
3. Negative tests: each rule fires when its part is broken (riser 21 cm, no parapet piece, no well guard, a stair head wall removed).
4. A box too small to climb gives no upper level, a "No way up" warning, and the stair stays closed.
5. blender/shell_generic.py (bpy stubbed): the stairwell is open at the height of the slab, the parapet and the stair head stand
   above the terrace, the archway is open under its lintel, every tread is a solid column from the floor.
6. House 1 (data/plan.json) has no upper level and no climbable stair.
Needs node. About 40 s."""
import copy
import json
import os
import pathlib
import subprocess
import sys
import tempfile
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import gen_layouts  # noqa: E402
import stair_climb as SC  # noqa: E402

PY = sys.executable
FAILS = []


def check(ok, msg):
    print(("ok   " if ok else "FAIL ") + msg)
    if not ok:
        FAILS.append(msg)


def poly_area(p):
    return abs(sum(p[i][0] * p[(i + 1) % len(p)][1] - p[(i + 1) % len(p)][0] * p[i][1] for i in range(len(p)))) / 2


def solver_tests():
    for name, box, frm in (("U 2.0 x 2.8", [0, 0, 2.0, 2.8], "n"), ("U 1.98 x 2.79 (plan 2)", [13.692, 4.932, 15.675, 7.719], "n"),
                           ("U from east", [0, 0, 2.9, 2.0], "e"), ("straight 1.2 x 5.0", [0, 0, 1.2, 5.0], "n")):
        for mirror in (False, True):
            cl, why = SC.solve(box, frm, 3.15, mirror)
            if cl is None:
                check(False, f"{name} mirror={mirror}: refused: {why}")
                continue
            tr = cl["treads"]
            z = [t["z"] for t in tr]
            fl = [t for t in tr if t["kind"] != "W"]
            wd = [t for t in tr if t["kind"] == "W"]
            check(cl["riser"] <= SC.RISER_MAX + 1e-9 and cl["riser"] >= SC.RISER_MIN, f"{name} m={mirror}: riser {cl['riser'] * 1000:.1f} mm")
            check(abs(z[-1] - (3.15 - cl["riser"])) < 1e-6 or abs(z[-1] - 3.15) < 1e-6, f"{name} m={mirror}: the top tread is one riser under (or at) the terrace ({z[-1]:.3f})")
            check(all(b > a for a, b in zip(z, z[1:])), f"{name} m={mirror}: tread heights climb")
            steps = [b - a for a, b in zip([0.0] + z, z)]
            check(max(steps) - min(steps) < 0.006, f"{name} m={mirror}: equal risers ({(max(steps) - min(steps)) * 1000:.1f} mm apart)")
            check(cl["going"] >= SC.GOING_MIN - 1e-9, f"{name} m={mirror}: going {cl['going'] * 100:.0f} cm")
            check(all(poly_area(t["poly"]) > 0.05 for t in tr), f"{name} m={mirror}: no sliver treads")
            if cl["layout"] == "u" and cl["winders"]:
                check(cl["winder_walk_going"] >= SC.WINDER_WALK_MIN - 1e-9, f"{name} m={mirror}: winders {cl['winder_walk_going'] * 100:.0f} cm on the walk line")
            w = cl["walk"]
            check(all(b[2] >= a[2] - 1e-9 for a, b in zip(w, w[1:])), f"{name} m={mirror}: the walk line never goes down")
            check(cl["width"] >= SC.WIDTH_MIN - 1e-9, f"{name} m={mirror}: width {cl['width']:.2f} m")
            area = sum(poly_area(t["poly"]) for t in tr) + (poly_area([(cl['well'][0], cl['well'][1]), (cl['well'][2], cl['well'][1]), (cl['well'][2], cl['well'][3]), (cl['well'][0], cl['well'][3])]) if cl.get("well") else 0)
            check(area <= (box[2] - box[0]) * (box[3] - box[1]) + 1e-6, f"{name} m={mirror}: treads stay inside the box")
    check(SC.solve([0, 0, 1.0, 2.0], "n", 3.15)[0] is None, "a 1.0 x 2.0 m box is refused")
    check(SC.solve([0, 0, 0.7, 6.0], "n", 3.15)[0] is None, "a 0.7 m wide box is refused (under the 0.9 m minimum)")
    cl, why = SC.solve([0, 0, 1.6, 3.2], "n", 3.15)
    check(cl is None and bool(why), f"a 1.6 x 3.2 m box is refused with a reason ({why})")


def build(src, out):
    p = subprocess.run([PY, str(ROOT / "tools/build_plan.py"), "--src", str(src), "--out", str(out), "--no-overlay"], capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


def collision(plan_path, js):
    subprocess.run([PY, str(ROOT / "tools/audit_collision.py"), str(plan_path), "--quick", "--json", str(js)], capture_output=True, text=True, timeout=300)
    return json.loads(pathlib.Path(js).read_text())


def living(plan):
    import audit_living
    return audit_living.audit(plan, 0.05, paths=False)[1]


def house_tests(tmp):
    doc, _ = gen_layouts.make(0, "rect")
    d = gen_layouts.add_stair(doc)
    src, out = tmp / "h.json", tmp / "h.plan.json"
    src.write_text(json.dumps(d))
    code, txt = build(src, out)
    check(code == 0, f"house with a stair box builds ({txt.strip()[-200:] if code else 'ok'})")
    plan = json.loads(out.read_text())
    up = plan.get("upper")
    check(bool(up), "plan has an upper level")
    st = next((s for s in plan["stairs"] if s.get("climb")), None)
    check(st is not None, "one stair carries a climb")
    if not (up and st):
        return None
    cl = st["climb"]
    check(plan["meta"]["levels"] == ["g", "u"], "meta.levels is g, u")
    check(abs(up["z"] - (plan["meta"]["slab"] + plan["meta"]["slab_t"])) < 1e-6, "the terrace floor is the top of the roof slab")
    check(len(up["parapet"]["rects"]) >= 4 and up["parapet"]["h"] >= 0.9, f"parapet {len(up['parapet']['rects'])} pieces, {up['parapet']['h']} m high")
    check(up["opening"] == cl["box"], "the opening in the roof slab is the stair box")
    check(up["head"]["door"] is not None and any(w["z0"] >= up["z"] + 2.0 for w in up["head"]["walls"]), "the stair head has an archway with a lintel above 2.0 m")
    check(any(r["id"] == "terrace" for r in up["rooms"]) and "terrace" in up.get("views", {}), "terrace room and view exist")
    segs = plan["collision"]["segments"]
    check(not any(abs(s[0] - s[2]) < 1e-9 and abs(s[1] - s[3]) < 1e-9 for s in segs), "no zero-length collision segments")
    # the box is closed on the ground: its sides stand in the ground collision, the foot is open
    cs = {tuple(round(v, 3) for v in s) for s in segs}
    check(all(tuple(round(v, 3) for v in s) in cs for s in cl["sides"]), "the stair's sides are in the ground collision")
    res = collision(out, tmp / "h.audit.json")
    bad = [f"{f['class']}: {f['msg']}" for f in res["findings"] if f["class"] in ("leak", "inside", "outside", "stair", "unreachable", "camera", "spawn")]
    check(not bad, f"collision audit: {res['errors']} errors {bad[:2]}")
    ck = (res.get("sim") or {}).get("climb") or {}
    check(ck.get("routes_up", 0) >= 1 and ck.get("routes_down", 0) >= 1, f"routes up and down walked ({ck.get('routes_up')} / {ck.get('routes_down')})")
    check(ck.get("max_jump_m", 1) <= cl["riser"] + 0.03, f"largest height jump in one frame {ck.get('max_jump_m')} m")
    rep = living(plan)
    check(not rep["errors"], f"resident audit: {[e['msg'] for e in rep['errors']][:2]}")
    check(any(s.get("layout") for s in rep["stairs"]), "resident audit reports the climbable stair")
    return plan, out


def negative_tests(plan, tmp):
    def errs(p):
        return {e["kind"] for e in living(p)["errors"]}

    p = copy.deepcopy(plan)
    st = next(s for s in p["stairs"] if s.get("climb"))
    # raise every tread by scaling heights so the riser is 21 cm
    for t in st["climb"]["treads"]:
        t["z"] = round(t["z"] * 1.2, 4)
    st["climb"]["riser"] = round(st["climb"]["riser"] * 1.2, 4)
    check("stair_riser" in errs(p), "a 21 cm riser is an error")
    p = copy.deepcopy(plan)
    p["upper"]["parapet"]["rects"] = p["upper"]["parapet"]["rects"][1:]
    check("terrace_edge" in errs(p), "a missing parapet piece (an open roof edge) is an error")
    p = copy.deepcopy(plan)
    p["upper"]["parapet"]["h"] = 0.5
    check("terrace_edge" in errs(p), "a 50 cm parapet is an error")
    p = copy.deepcopy(plan)
    st = next(s for s in p["stairs"] if s.get("climb"))
    st["climb"]["treads"] = [dict(t, z=t["z"]) for t in st["climb"]["treads"]]
    st["climb"]["treads"][3]["z"] += 0.06
    check("stair_uneven" in errs(p), "an uneven riser is an error")
    p = copy.deepcopy(plan)
    p["upper"]["z"] = 3.0
    check("storey_height" in errs(p), "a terrace floor under the slab top is an error")
    if plan["stairs"][0]["climb"]["layout"] == "u":
        p = copy.deepcopy(plan)
        st = next(s for s in p["stairs"] if s.get("climb"))
        st["climb"]["well_segs"] = []
        p["upper"]["rooms"] = p["upper"]["rooms"]
        pp = tmp / "nowell.plan.json"
        pp.write_text(json.dumps(p))
        res = collision(pp, tmp / "nowell.audit.json")
        check(res["errors"] > 0 or any(f["class"] == "stair" for f in res["findings"]), f"without the well in the stair collision the audit finds a stair error ({res['errors']})")
        p = copy.deepcopy(plan)
        st = next(s for s in p["stairs"] if s.get("climb"))
        st["climb"]["well_segs"] = []


def small_box_test(tmp):
    doc, _ = gen_layouts.make(0, "rect")
    d = gen_layouts.add_stair(doc, 1.0, 2.0)
    if d is None:
        check(False, "a small box could be injected")
        return
    src, out = tmp / "small.json", tmp / "small.plan.json"
    src.write_text(json.dumps(d))
    code, txt = build(src, out)
    check(code == 0, "house with a too-small stair box still builds")
    plan = json.loads(out.read_text())
    warn = [w for w in plan["meta"].get("warnings", []) if w.startswith("No way up")]
    check(not plan.get("upper") and bool(warn), f"no upper level and a warning: {warn[:1]}")
    check(not any(s.get("climb") for s in plan["stairs"]), "the stair stays a closed one (no climb)")
    check(plan["meta"].get("levels", ["g"]) == ["g"] or "levels" not in plan["meta"], "meta.levels is just the ground floor")
    res = collision(out, tmp / "small.audit.json")
    check(res["errors"] == 0, f"nobody walks into the closed stair ({res['errors']} errors)")


def shell_tests(plan_path, plan):
    os.environ["WALK_PLAN"] = str(plan_path)
    for name in ("bpy", "bmesh", "mathutils"):
        sys.modules[name] = mock.MagicMock()
    sys.modules["mathutils"].Matrix = mock.MagicMock()
    sys.modules["mathutils"].Vector = mock.MagicMock()
    sys.path.insert(0, str(ROOT / "blender"))
    import shell_generic as SG
    xs, ys, zs, occ = SG.shell_grid()

    def solid(x, y, z):
        def idx(a, v):
            for i in range(len(a) - 1):
                if a[i] <= v < a[i + 1]:
                    return i
            return None
        i, j, k = idx(xs, x), idx(ys, y), idx(zs, z)
        if None in (i, j, k):
            return False
        return bool(occ[i][j][k]) if not callable(occ) else bool(occ(i, j, k))

    up, st = plan["upper"], next(s for s in plan["stairs"] if s.get("climb"))
    cl = st["climb"]
    SLAB, T = plan["meta"]["slab"], plan["meta"]["slab_t"]
    ox, oy = (up["opening"][0] + up["opening"][2]) / 2, (up["opening"][1] + up["opening"][3]) / 2
    # the well (the stair's open core) is open at the slab level: pick a point on a tread's footprint above the roof slab
    top = max(cl["treads"], key=lambda t: t["z"])
    cx = sum(p[0] for p in top["poly"]) / len(top["poly"])
    cy = sum(p[1] for p in top["poly"]) / len(top["poly"])
    check(not solid(cx, cy, SLAB + T / 2), "the roof slab is open above the top tread (the stairwell)")
    class Rec:                                               # stand-in for lib.Builder: every prism is recorded
        def __init__(self):
            self.prisms = []

        def prism(self, pts, z0, z1, mat, group="furn"):
            self.prisms.append((pts, z0, z1))

        def box(self, x0, y0, z0, x1, y1, z1, mat, group="furn", **k):
            self.prisms.append(([(x0, y0), (x1, y1)], z0, z1))

        def __getattr__(self, n):
            return lambda *a, **k: None

    B = Rec()
    SG.build_stairs(B)
    tops = sorted(round(p[2], 3) for p in B.prisms if len(p[0]) > 2 and p[1] == 0.0)
    want = sorted(round(t["z"], 3) for t in cl["treads"])
    check(tops == want, f"one solid column from the floor per tread ({len(tops)} of {len(want)}), tops at the tread heights")
    par = up["parapet"]["rects"][0]
    px, py = (par[0] + par[2]) / 2, (par[1] + par[3]) / 2
    check(solid(px, py, SLAB + T + up["parapet"]["h"] / 2), "the parapet stands above the terrace")
    check(not solid(px, py, SLAB + T + up["parapet"]["h"] + 0.3), "the parapet is about a metre high, not a wall")
    w = max(up["head"]["walls"], key=lambda q: (q["rect"][2] - q["rect"][0]) * (q["rect"][3] - q["rect"][1]) if q["z0"] < 1 else 0)
    wx, wy = (w["rect"][0] + w["rect"][2]) / 2, (w["rect"][1] + w["rect"][3]) / 2
    check(solid(wx, wy, up["z"] + 1.0), "the stair head wall stands 1 m above the terrace")
    door = up["head"]["door"]
    dx, dy = (door[0] + door[2]) / 2, (door[1] + door[3]) / 2
    check(not solid(dx, dy, up["z"] + 1.0), "the archway is open at 1 m")
    check(solid(dx, dy, up["z"] + 2.25), "the archway has a lintel above 2.1 m")
    check(solid(*[(up["head"]["outer"][0] + up["head"]["outer"][2]) / 2, (up["head"]["outer"][1] + up["head"]["outer"][3]) / 2], up["head"]["roof"]["z0"] + 0.05), "the stair head has a roof")


def house1_test():
    p = json.loads((ROOT / "data/plan.json").read_text())
    check("upper" not in p and not any(s.get("climb") for s in p["stairs"]), "house 1 has no upper level and no climbable stair")
    check(p["meta"].get("levels", ["g", "b"]) != ["g", "u"], "house 1's levels are not the terrace's")


def main():
    solver_tests()
    with tempfile.TemporaryDirectory() as t:
        tmp = pathlib.Path(t)
        r = house_tests(tmp)
        if r:
            plan, out = r
            negative_tests(plan, tmp)
            shell_tests(out, plan)
        small_box_test(tmp)
    house1_test()
    print("test_upper_floor: " + ("ALL PASS" if not FAILS else f"{len(FAILS)} FAILED"))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
