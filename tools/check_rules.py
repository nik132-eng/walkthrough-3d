"""Deterministic design rules for data/plan.json. One command, a short summary, exit 1 on any failure.
usage: check_rules.py [plan.json]   (default data/plan.json; waivers in data/rule_waivers.json)

Rules: path width, door swing clear, windows not blocked, furniture inside its room,
front clearance of beds and sofas, no seat under a stair, a light in every room, payload size,
trace overlay (data/plan_src.json within 3 px of the plan's ink on at least 95% of the wall outline)."""
import json
import math
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

PATH_WIDTH = 0.68          # m, same gate as check_paths.py
FRONT_CLEAR = 0.6          # m free in front of a bed or sofa
PAYLOAD_MAX = 30e6         # bytes, budget from the README
SEATS = {"chair", "sofa", "armchair", "bench", "bed", "pouf"}
FRONT = {"bed", "sofa"}
STEP = 0.05
STEP_OVER = 0.5            # m, low pieces (coffee table, pouf, bench) in front of a seat or bed are fine
TOL = 0.05                 # m, ignore intrusions smaller than this
OPEN = {"plant"}           # open foliage does not block a window
BLOCK_FRAC = 0.25          # a piece blocks a window when it hides more than this share of the glass height


def solid(f):
    """Furniture that can block a person or a door: solid, starts below 2 m, has some height."""
    return f.get("solid") and f.get("z0", 0) < 2.0 and f.get("z0", 0) + f.get("h", 0) > 0.05


def rect(f):
    return [f["x"] - f["w"] / 2, f["y"] - f["d"] / 2, f["x"] + f["w"] / 2, f["y"] + f["d"] / 2]


def overlap(a, b, grow=0.0):
    return a[0] < b[2] + grow and b[0] < a[2] + grow and a[1] < b[3] + grow and b[1] < a[3] + grow


def inside(r, rects, tol=0.06):
    """True when rect r lies in the union of rects (sampled every 5 cm; tolerance for wall thickness)."""
    nx, ny = max(1, round((r[2] - r[0]) / STEP)), max(1, round((r[3] - r[1]) / STEP))
    for i in range(nx + 1):
        for j in range(ny + 1):
            x, y = r[0] + (r[2] - r[0]) * i / nx, r[1] + (r[3] - r[1]) * j / ny
            if not any(q[0] - tol <= x <= q[2] + tol and q[1] - tol <= y <= q[3] + tol for q in rects):
                return False
    return True


def swing_hits(door, r):
    """True when rect r overlaps the quarter-disc a door leaf sweeps between closed and open."""
    dr = door["rect"]
    hx, hy = door["hinge"]
    horiz = (dr[2] - dr[0]) > (dr[3] - dr[1])
    cx, cy = ((-1, 0) if abs(hx - dr[2]) < abs(hx - dr[0]) else (1, 0)) if horiz else ((0, -1) if abs(hy - dr[3]) < abs(hy - dr[1]) else (0, 1))
    ox, oy = door["leaf_end"][0] - hx, door["leaf_end"][1] - hy
    n = math.hypot(ox, oy)
    ox, oy = ox / n, oy / n
    rad = door["width"]
    x = r[0]
    while x <= r[2] + 1e-9:
        y = r[1]
        while y <= r[3] + 1e-9:
            px, py = x - hx, y - hy
            dist = math.hypot(px, py)
            if 0 < dist <= rad:
                # inside the sector: on the open side of the closed leaf and on the closed side of the open leaf
                a = cx * py - cy * px, ox * py - oy * px          # cross with closed dir, with open dir
                s_closed = cx * oy - cy * ox                      # sign of open relative to closed
                if a[0] * s_closed >= 0 and a[1] * s_closed <= 0:
                    return True
            y += STEP
        x += STEP
    return False


def front_strip(f):
    x0, y0, x1, y1 = rect(f)
    d = FRONT_CLEAR
    return {"e": [x1, y0, x1 + d, y1], "w": [x0 - d, y0, x0, y1], "s": [x0, y1, x1, y1 + d], "n": [x0, y0 - d, x1, y0]}[f["face"]]


def payload_bytes(root):
    return sum(p.stat().st_size for p in (root / "viewer/public/house").rglob("*") if p.is_file())


def run(plan, root=ROOT, repo=True):
    """Return a list of failure strings, each naming the item and where it is. repo=False (a SaaS job's plan): skip the
    rules about this repo's own files (viewer/public/house payload, data/plan_src.json trace and overlay)."""
    out = []
    furn = plan["furniture"]
    solids = [f for f in furn if solid(f)]
    where = lambda f: f"{f['id']} at ({f['x']:.2f}, {f['y']:.2f})"

    import check_paths                       # same flood fill as the existing gate, run on this plan
    check_paths.plan = plan
    res, ok = check_paths.check(PATH_WIDTH)
    if not ok:
        out.append(f"path: entrance blocked at {PATH_WIDTH} m")
    out += [f"path: room {r} unreachable at {PATH_WIDTH} m" for r, v in res.items() if not v]

    for door in plan["doors"]:
        for f in solids:
            if swing_hits(door, rect(f)):
                out.append(f"door swing: {where(f)} is in the swing of {door['id']}")

    for w in plan["windows"]:
        r = w["rect"]
        horiz = (r[2] - r[0]) > (r[3] - r[1])                    # grow 0.25 m into the room only, not along the wall
        zone = [r[0], r[1] - 0.25, r[2], r[3] + 0.25] if horiz else [r[0] - 0.25, r[1], r[2] + 0.25, r[3]]
        for f in solids:
            covers = min(f["z0"] + f["h"], w["head"]) - max(f["z0"], w["sill"])     # metres of glass hidden
            if f["type"] not in OPEN and covers > BLOCK_FRAC * (w["head"] - w["sill"]) and overlap(rect(f), zone):
                out.append(f"window: {where(f)} blocks {w['id']}")

    rooms = {r["id"]: r["rects"] for r in plan["rooms"]}
    for f in solids:
        if f["room"] in rooms and not inside(rect(f), rooms[f["room"]]):
            out.append(f"room: {where(f)} sticks out of {f['room']}")

    walls = [w["rect"] for w in plan["walls"] if w["z0"] <= 1.0 and w["z1"] >= 0.5]
    for f in furn:
        if f["type"] in FRONT and solid(f):
            s = front_strip(f)
            hit = [g["id"] for g in solids if g is not f and g["h"] > STEP_OVER and overlap(s, rect(g), -TOL)]
            hit += ["a wall"] if any(overlap(s, w, -TOL) for w in walls) else []
            if hit:
                out.append(f"front clearance: {where(f)} has {FRONT_CLEAR} m blocked by {', '.join(hit)}")

    for st in plan["stairs"]:
        for run_ in st["runs"]:
            r = list(run_["rect"])
            if run_["id"] == "upper":
                r[1] = st["headroom_block_from_y"]
            for f in solids:
                if f["type"] in SEATS and overlap(rect(f), r):
                    out.append(f"headroom: {where(f)} is under stair run {run_['id']}")

    lit = {light["room"] for light in plan["lights"]}
    out += [f"lights: room {r} has no light" for r in rooms if r not in lit]
    if not repo:
        return out

    ktx = [p for p in (root / "viewer/public/house").rglob("*.ktx2") if p.stat().st_size < 1024]
    if ktx:
        out.append(f"payload: {len(ktx)} .ktx2 files under 1 KB (Git LFS pointers?), e.g. {ktx[0].name}")
    size = payload_bytes(root)
    if size > PAYLOAD_MAX:
        out.append(f"payload: {size / 1e6:.1f} MB over the {PAYLOAD_MAX / 1e6:.0f} MB budget")
    out += trace_rules(root)
    return out


def trace_rules(root=ROOT):
    """M3: data/plan_src.json matches tools/plan_src.py, and the trace sits on the plan's ink (check_overlay.py)."""
    src = root / "data/plan_src.json"
    if not src.exists():
        return ["trace: data/plan_src.json missing (run tools/plan_src_to_json.py)"]
    import check_overlay
    import plan_src_to_json
    out = []
    if src.read_text() != plan_src_to_json.text():
        out.append("trace: data/plan_src.json is stale (run tools/plan_src_to_json.py)")
    score = check_overlay.measure(json.loads(src.read_text()))[0] * 100
    if score < check_overlay.MIN:
        out.append(f"overlay: {score:.1f}% of the traced wall outline within 3 px of plan ink, under {check_overlay.MIN:.0f}%")
    return out


def main(argv):
    job = "--job" in argv                    # a SaaS job's plan.json: no repo payload/trace rules, no house waivers
    argv = [a for a in argv if a != "--job"]
    path = pathlib.Path(argv[1]) if len(argv) > 1 else ROOT / "data/plan.json"
    plan = json.loads(path.read_text())
    wf = ROOT / "data/rule_waivers.json"
    waived = json.loads(wf.read_text()) if wf.exists() and not job else {}      # {"failure text": "why the owner accepts it"}
    fails = run(plan, repo=not job)
    if job:
        for m in fails:
            print("FAIL   " + m)
        print(f"check_rules --job: {len(fails)} failing")
        return 1 if fails else 0
    bad = [m for m in fails if m not in waived]
    for m in fails:
        print(("WAIVED " if m in waived else "FAIL   ") + m + (f"  [{waived[m]}]" if m in waived else ""))
    stale = [m for m in waived if m not in fails]
    for m in stale:
        print("STALE waiver (no longer fails, remove it): " + m)
    print(f"check_rules: {len(bad)} failing, {len(fails) - len(bad)} waived, payload {payload_bytes(ROOT) / 1e6:.1f} MB")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
