"""Compare the walls, doors and windows of two plan.json files (metres), matched by position, not by id.
usage: diff_plan.py NEW.json [REF.json] [--tol 0.05] [--all]
  REF defaults to data/plan.json. Exit 1 when a wall, door or window has no partner within --tol (metres, largest
  coordinate difference of its rect, heights included), or when the counts differ. Headers, rooms and door hinges are
  reported too; --all makes them count for the exit code as well.

Used for M3's acceptance: a re-trace from the editor (plan_src.json -> build_plan.py --src) must reproduce the
current plan within 5 cm."""
import json
import pathlib
import sys

import numpy as np
from scipy.optimize import linear_sum_assignment

ROOT = pathlib.Path(__file__).resolve().parent.parent


def feats(kind, it, slab):
    """Numbers compared for one item: its rect, then the heights that matter for that kind."""
    if kind == "rooms":
        r = it["rects"]
        return [min(q[0] for q in r), min(q[1] for q in r), max(q[2] for q in r), max(q[3] for q in r), it.get("ceiling", 0)]
    f = list(it["rect"])
    if kind == "walls":
        f += [it.get("z0", 0.0), it.get("z1", slab)]
    elif kind == "windows":
        f += [it["sill"], it["head"]]
    elif kind == "doors":
        f += [it["head"]]
    elif kind == "headers":
        f += [it["z0"], it["z1"]]
    return f


def match(kind, new, ref, slab):
    """Pairs (i_new, j_ref, worst difference) of the assignment that minimises the summed worst differences."""
    if not new or not ref:
        return []
    A = np.array([feats(kind, x, slab) for x in new])
    B = np.array([feats(kind, x, slab) for x in ref])
    cost = np.abs(A[:, None, :] - B[None, :, :]).max(axis=2)
    if kind == "doors":                       # an open door must stay open
        st = np.array([[a["state"] != b["state"] for b in ref] for a in new])
        cost = cost + st * 100.0
    ii, jj = linear_sum_assignment(cost)
    return [(int(i), int(j), float(cost[i, j])) for i, j in zip(ii, jj)]


def diff(new, ref, tol=0.05, gated=("walls", "doors", "windows")):
    lines, bad = [], 0
    slab = ref.get("meta", {}).get("slab", 3.0)
    for kind in ("walls", "doors", "windows", "headers", "rooms"):
        a, b = new.get(kind, []), ref.get(kind, [])
        pairs = match(kind, a, b, slab)
        worst = max((p[2] for p in pairs), default=0.0)
        over = [p for p in pairs if p[2] > tol]
        miss_new = sorted(set(range(len(a))) - {p[0] for p in pairs})
        miss_ref = sorted(set(range(len(b))) - {p[1] for p in pairs})
        fail = bool(over or miss_new or miss_ref)
        gate = kind in gated
        bad += fail and gate
        tag = ("FAIL" if gate else "info") if fail else "ok  "
        lines.append(f"{tag} {kind:8s} {len(a):3d} new / {len(b):3d} ref, matched {len(pairs) - len(over):3d} within {tol * 100:.0f} cm, "
                     f"worst {worst * 100:5.1f} cm")
        for i, j, c in over:
            lines.append(f"       {a[i]['id']} vs {b[j]['id']}: {c * 100:.1f} cm")
        lines += [f"       only in new: {a[i]['id']}" for i in miss_new] + [f"       only in ref: {b[j]['id']}" for j in miss_ref]
        if kind == "doors" and pairs:
            h = max(max(abs(a[i]["hinge"][k] - b[j]["hinge"][k]) for k in (0, 1)) for i, j, _ in pairs)
            le = max(max(abs(a[i]["leaf_end"][k] - b[j]["leaf_end"][k]) for k in (0, 1)) for i, j, _ in pairs)
            lines.append(f"info doors   hinge worst {h * 100:.1f} cm, open leaf end worst {le * 100:.1f} cm (swing drawn by hand; not gated)")
    return bad, lines


def main(argv):
    args = [a for a in argv[1:] if not a.startswith("--")]
    tol = float(argv[argv.index("--tol") + 1]) if "--tol" in argv else 0.05
    if "--tol" in argv:
        args.remove(argv[argv.index("--tol") + 1])
    if not args:
        print(__doc__)
        return 2
    new = json.loads(pathlib.Path(args[0]).read_text())
    ref = json.loads(pathlib.Path(args[1] if len(args) > 1 else ROOT / "data/plan.json").read_text())
    gated = ("walls", "doors", "windows", "headers", "rooms") if "--all" in argv else ("walls", "doors", "windows")
    bad, lines = diff(new, ref, tol, gated)
    print("\n".join(lines))
    print(f"diff_plan: {'PASS' if not bad else 'FAIL'} ({', '.join(gated)} within {tol * 100:.0f} cm)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
