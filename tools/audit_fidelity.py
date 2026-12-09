"""How much of the drawing an auto-trace captured: recall and precision per element class against a hand-made truth.
usage: audit_fidelity.py DRAFT.json [--truth data/plan_src.json] [--extra tools/fixtures/floor-plan.truth.json]
                         [--k 1.0] [--json OUT.json] [--min CLASS=RECALL ...] [--quiet]
       audit_fidelity.py DRAFT.json --checklist tools/fixtures/plan2.checklist.json   (counts only, no hand trace)

DRAFT is a plan_src.json written by tools/auto_trace.py (any version: keys it lacks count as found nothing). The truth is
the hand trace of the same drawing (data/plan_src.json: walls, doors, windows, rooms, columns, stair runs) plus
tools/fixtures/floor-plan.truth.json (what the hand trace does not hold: drawn furniture symbols, free tags, box
projections, dimension strings, compass, stair flights with their walking direction, room label positions).
--k: the draft image's size / the truth image's size (a 60 % copy: 0.6). Distances are metres at the truth scale.

Classes and gates (an item matches at most one truth item; Hungarian assignment on the gate's distance):
  walls, doors, windows    rect corners within 0.15 m (the same rule as auto_trace.compare)
  door_tags, window_tags   a matched opening carries the truth's tag (D2, W1, V1; a generic 'D'/'W' does not count)
  sills                    a window whose drawing writes a sill level (W4 S.L.40") has that sill within 5 cm
  rooms                    bounding box corners within 0.30 m;  room_names: matched room with the same name (letters only)
  labels                   a room label point within 0.6 m of where the drawing writes the room's name, same name
  columns                  centre within 0.15 m
  stairs                   one per drawn flight: overlap >= 40 % of the smaller rect;  stair_dir: matched with the same
                           walking direction (the edge the flight starts from, going up)
  projections              box windows / sunshades drawn outside the walls: overlap >= 50 % of the smaller rect
  furniture (each type)    same type, centre within 0.35 m (or overlap >= 50 % of the smaller rect)
  tags                     every drawn tag (D1, W2, V1, B1, CB1) read with its text within 0.35 m
  dims                     dimension strings read (value within 1 %, centre within 0.5 m)
  compass                  north arrow found, direction within 10 degrees
Exit 1 when a --min recall is not met."""
import argparse
import json
import math
import pathlib
import re
import sys

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
TRUTH = ROOT / "data/plan_src.json"
EXTRA = ROOT / "tools/fixtures/floor-plan.truth.json"
FURNITURE = ("bed", "bedside", "wardrobe", "sofa", "coffee_table", "tv_unit", "mandir", "rug", "dining_table", "chair",
             "counter", "hob", "sink", "squat_pan", "wc", "basin")
GATE = {"walls": 0.15, "doors": 0.15, "windows": 0.15, "rooms": 0.30, "columns": 0.15, "furniture": 0.35, "tags": 0.35,
        "dims": 0.5, "labels": 0.6}
SIDES = {"n", "e", "s", "w"}


def centre(r):
    return ((r[0] + r[2]) / 2, (r[1] + r[3]) / 2)


def bbox(rs):
    return [min(q[0] for q in rs), min(q[1] for q in rs), max(q[2] for q in rs), max(q[3] for q in rs)]


def overlap_frac(a, b):
    """Intersection area / the smaller rect's area."""
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    sm = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))
    return w * h / max(1e-9, sm)


def letters(s):
    return re.sub(r"[^a-z]", "", (s or "").lower())


def assign(cost, gate):
    """[(i, j, cost)] pairs with cost <= gate, maximising the number of pairs then minimising the cost."""
    if not cost.size:
        return []
    from scipy.optimize import linear_sum_assignment
    big = gate * 1000 + 1
    c = np.where(cost <= gate, cost, big)
    ii, jj = linear_sum_assignment(c)
    return [(int(i), int(j), float(cost[i, j])) for i, j in zip(ii, jj) if cost[i, j] <= gate]


class Audit:
    def __init__(self, doc, truth, extra, k=1.0):
        self.doc, self.truth, self.extra, self.k = doc, truth, extra, k
        self.ppm = truth["px_per_m"]          # truth pixels per metre
        self.rows = {}

    # draft pixels -> truth pixels
    def p(self, v):
        return [float(x) / self.k for x in v]

    def dist(self, a, b):
        return math.hypot(a[0] - b[0], a[1] - b[1]) / self.ppm

    def add(self, cls, n_truth, n_found, pairs, truth_ids, found_ids, note=""):
        mt = {j for _, j, _ in pairs}
        mf = {i for i, _, _ in pairs}
        self.rows[cls] = {
            "truth": n_truth, "found": n_found, "matched": len(pairs),
            "recall": round(len(pairs) / n_truth, 3) if n_truth else None,
            "precision": round(len(pairs) / n_found, 3) if n_found else None,
            "missed": [truth_ids[j] for j in range(n_truth) if j not in mt],
            "extra": [found_ids[i] for i in range(n_found) if i not in mf],
        }
        if note:
            self.rows[cls]["note"] = note
        return self.rows[cls]

    def where(self, r):
        c = centre(r)
        return f"({(c[0] - self.truth['origin'][0]) / self.ppm:.2f}, {(c[1] - self.truth['origin'][1]) / self.ppm:.2f}) m"

    # ---------------------------------------------------------------- geometry classes
    def rects(self, kind, gate):
        A = [self.p(x["rect"]) for x in self.doc.get(kind, [])]
        B = [x["rect"] for x in self.truth.get(kind, [])]
        cost = np.abs(np.array(A)[:, None, :] - np.array(B)[None, :, :]).max(axis=2) / self.ppm if A and B else np.zeros((0, 0))
        pairs = assign(cost, gate)
        self.add(kind, len(B), len(A), pairs,
                 [f"{x['id']} {self.where(x['rect'])}" for x in self.truth.get(kind, [])],
                 [f"{x['id']} {self.where(self.p(x['rect']))}" for x in self.doc.get(kind, [])])
        return pairs

    def run(self):
        d, t, e = self.doc, self.truth, self.extra
        for kind in ("walls", "doors", "windows"):
            pairs = self.rects(kind, GATE[kind])
            if kind == "walls":
                continue
            # tags on matched openings
            good = [(i, j, c) for i, j, c in pairs if d[kind][i].get("tag", "").upper() == t[kind][j]["tag"].upper()]
            tagged = [x for x in d[kind] if re.match(r"^[A-Z]+\d+$", x.get("tag", ""))]
            self.add(kind[:-1] + "_tags", len(t[kind]), len(tagged), good,
                     [f"{x['tag']} on {x['id']}" for x in t[kind]], [f"{x['tag']} on {x['id']}" for x in tagged])
            if kind == "windows":
                want = {s["tag"]: s["in"] * 0.0254 for s in e.get("sills", [])}
                tj = [j for j, x in enumerate(t["windows"]) if x["tag"] in want]
                ok = [(i, j, c) for i, j, c in pairs if j in tj and abs(d["windows"][i]["sill"] - want[t["windows"][j]["tag"]]) <= 0.05]
                self.add("sills", len(tj), len(tj), [(k_, k_, 0) for k_ in range(len(ok))],
                         [f"{t['windows'][j]['tag']} sill {want[t['windows'][j]['tag']]:.2f} m" for j in tj], [])
        # rooms by bounding box, then names and label positions
        A = [self.p(bbox(r["rects"])) for r in d.get("rooms", [])]
        B = [bbox(r["rects"]) for r in t["rooms"]]
        cost = np.abs(np.array(A)[:, None, :] - np.array(B)[None, :, :]).max(axis=2) / self.ppm if A and B else np.zeros((0, 0))
        pairs = assign(cost, GATE["rooms"])
        self.add("rooms", len(B), len(A), pairs, [f"{r['id']} {self.where(bbox(r['rects']))}" for r in t["rooms"]],
                 [f"{r['id']} {self.where(self.p(bbox(r['rects'])))}" for r in d.get("rooms", [])])
        named = [(i, j, c) for i, j, c in pairs if letters(d["rooms"][i]["name"]) == letters(t["rooms"][j]["name"])]
        self.add("room_names", len(B), len(A), named, [r["name"] for r in t["rooms"]], [r["name"] for r in d.get("rooms", [])])
        tn = {r["id"]: r["name"] for r in t["rooms"]}
        L = e.get("labels", [])
        cost = np.array([[self.dist(self.p(r["label"]), lb["c"]) if letters(r["name"]) == letters(tn[lb["room"]]) else 99
                          for lb in L] for r in d.get("rooms", [])]) if d.get("rooms") and L else np.zeros((0, 0))
        self.add("labels", len(L), len(d.get("rooms", [])), assign(cost, GATE["labels"]),
                 [f"{lb['text']} at {lb['c']}" for lb in L], [f"{r['name']} at {[round(v) for v in r['label']]}" for r in d.get("rooms", [])])
        # columns
        A = [self.p(c) for c in d.get("columns", [])]
        B = t.get("columns", [])
        cost = np.array([[self.dist(centre(a), centre(b)) for b in B] for a in A]) if A and B else np.zeros((0, 0))
        self.add("columns", len(B), len(A), assign(cost, GATE["columns"]), [self.where(b) for b in B], [self.where(a) for a in A])
        # stairs: flights
        A = [(self.p(r["rect"]), r.get("from")) for s in d.get("stairs", []) for r in s.get("runs", [])]
        B = e.get("stair_flights", [])
        cost = np.array([[1 - overlap_frac(a[0], b["rect"]) for b in B] for a in A]) if A and B else np.zeros((0, 0))
        pairs = assign(cost, 0.6)
        self.add("stairs", len(B), len(A), pairs, [f"{b['id']} {self.where(b['rect'])}" for b in B],
                 [f"flight {self.where(a[0])}" for a in A])
        self.add("stair_dir", len(B), len(A), [(i, j, c) for i, j, c in pairs if A[i][1] == B[j]["up_from"]],
                 [f"{b['id']} up from {b['up_from']}" for b in B], [f"flight up from {a[1]}" for a in A])
        # projections
        A = [self.p(x["rect"]) for x in d.get("projections", [])]
        B = e.get("projections", [])
        cost = np.array([[1 - overlap_frac(a, b["rect"]) for b in B] for a in A]) if A and B else np.zeros((0, 0))
        self.add("projections", len(B), len(A), assign(cost, 0.5), [b["id"] for b in B], [self.where(a) for a in A])
        # furniture, per type
        found = [x for x in d.get("furniture", [])]
        for typ in FURNITURE:
            A = [self.p(x["rect"]) for x in found if x["type"] == typ]
            B = [x for x in e.get("furniture", []) if x["type"] == typ]
            if not A and not B:
                continue
            cost = np.array([[0.0 if overlap_frac(a, b["rect"]) >= 0.5 else self.dist(centre(a), centre(b["rect"]))
                              for b in B] for a in A]) if A and B else np.zeros((0, 0))
            self.add("f:" + typ, len(B), len(A), assign(cost, GATE["furniture"]), [b["id"] for b in B], [self.where(a) for a in A])
        others = sorted({x["type"] for x in found} - set(FURNITURE))
        for typ in others:
            A = [x for x in found if x["type"] == typ]
            self.add("f:" + typ, 0, len(A), [], [], [self.where(self.p(x["rect"])) for x in A])
        # tags anywhere on the drawing (annotations), else the tags carried by the openings (older drafts)
        ann = d.get("annotations", [])
        if ann:
            A = [(a["text"].upper(), self.p(a["c"])) for a in ann if a.get("kind") == "tag"]
            note = ""
        else:
            A = [(x["tag"].upper(), centre(self.p(x["rect"]))) for k_ in ("doors", "windows") for x in d.get(k_, [])
                 if re.match(r"^[A-Z]+\d+$", x.get("tag", ""))]
            note = "no annotations in the draft: tags taken from the openings (position = opening centre, 1 m gate)"
        B = e.get("tags", [])
        gate = GATE["tags"] if ann else 1.0
        cost = np.array([[self.dist(a[1], b["c"]) if a[0] == b["text"] else 99 for b in B] for a in A]) if A and B else np.zeros((0, 0))
        self.add("tags", len(B), len(A), assign(cost, gate), [f"{b['text']} at {b['c']}" for b in B],
                 [f"{a[0]} at {[round(v) for v in a[1]]}" for a in A], note)
        # dimension strings
        A = [(a["ft"], self.p(a["c"])) for a in ann if a.get("kind") == "dim"]
        B = e.get("dims", [])
        cost = np.array([[self.dist(a[1], b["c"]) if abs(a[0] - b["ft"]) <= 0.01 * b["ft"] else 99 for b in B] for a in A]) \
            if A and B else np.zeros((0, 0))
        self.add("dims", len(B), len(A), assign(cost, GATE["dims"]), [f"{b['ft']} ft at {b['c']}" for b in B],
                 [f"{a[0]:.3f} ft at {[round(v) for v in a[1]]}" for a in A])
        # compass
        nd = d.get("north")
        tc = e.get("compass")
        ok = []
        if nd and tc:
            dd = abs((nd["deg"] - tc["north_deg"] + 180) % 360 - 180)
            if dd <= 10 and self.dist(self.p(nd["at"]), tc["c"]) <= 1.0:
                ok = [(0, 0, dd)]
        self.add("compass", 1 if tc else 0, 1 if nd else 0, ok, ["north arrow"], ["north arrow"] if nd else [])
        return self.rows


GROUPS = {"geometry": ("walls", "doors", "windows", "rooms", "columns", "stairs", "projections"),
          "text": ("door_tags", "window_tags", "sills", "room_names", "labels", "tags", "dims", "compass")}


def summary(rows):
    """Totals over the furniture classes (the per-type rows stay in the table)."""
    f = [v for k, v in rows.items() if k.startswith("f:")]
    t = sum(v["truth"] for v in f)
    n = sum(v["found"] for v in f)
    m = sum(v["matched"] for v in f)
    return {"truth": t, "found": n, "matched": m, "recall": round(m / t, 3) if t else None,
            "precision": round(m / n, 3) if n else None}


def audit(doc, truth=None, extra=None, k=1.0):
    truth = truth or json.loads(TRUTH.read_text())
    extra = extra or json.loads(EXTRA.read_text())
    rows = Audit(doc, truth, extra, k).run()
    rows["furniture (all)"] = summary(rows)
    return rows


def fmt(v):
    return "  -  " if v is None else f"{v * 100:5.1f}"


def table(rows):
    out = [f"{'class':18s} {'truth':>5s} {'found':>5s} {'match':>5s} {'recall':>6s} {'prec.':>6s}"]
    for k, v in rows.items():
        out.append(f"{k:18s} {v['truth']:5d} {v['found']:5d} {v['matched']:5d} {fmt(v['recall']):>6s} {fmt(v['precision']):>6s}")
    return "\n".join(out)


def _touch(a, b, tol):
    return a[0] - tol <= b[2] and b[0] - tol <= a[2] and a[1] - tol <= b[3] and b[1] - tol <= a[3]


def checklist_counts(doc):
    """What a draft holds, in the checklist's terms (counts only)."""
    furn = doc.get("furniture", [])
    n = lambda t: sum(1 for f in furn if f["type"] == t)
    sofas = [f["rect"] for f in furn if f["type"] == "sofa"]
    tol = 0.1 * doc.get("px_per_m", 100)
    groups, seen = [], set()
    for i in range(len(sofas)):                      # touching sofa pieces form one sofa (an L is two arms)
        if i in seen:
            continue
        g, todo = {i}, [i]
        while todo:
            j = todo.pop()
            for k in range(len(sofas)):
                if k not in g and _touch(sofas[j], sofas[k], tol):
                    g.add(k)
                    todo.append(k)
        seen |= g
        groups.append(g)
    return {"stair_flights": sum(len(s["runs"]) for s in doc.get("stairs", [])), "wc_western": n("wc"),
            "wc_indian": n("squat_pan"), "basins": n("basin"), "beds": n("bed"), "hob": n("hob"), "sink": n("sink"),
            "fridge": n("fridge"), "l_sofa": sum(1 for g in groups if len(g) >= 2), "tv_unit": n("tv_unit"),
            "pooja_unit": n("mandir"), "columns": len(doc.get("columns", [])),
            "unnamed_rooms": sum(1 for r in doc.get("rooms", []) if re.fullmatch(r"Room \d+", r.get("name") or ""))}


def check_list(doc, spec):
    """Rows {item, want, found, ok, note} for a counts-only checklist (a drawing without a hand trace)."""
    have = checklist_counts(doc)
    rows = []
    for k, it in spec["items"].items():
        want, tol = it["want"], it.get("tol", 0)
        got = have.get(k)
        rows.append({"item": k, "want": want, "found": got, "ok": got is not None and abs(got - want) <= tol,
                     "note": it.get("note", "")})
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("draft")
    ap.add_argument("--truth", default=str(TRUTH))
    ap.add_argument("--extra", default=str(EXTRA))
    ap.add_argument("--k", type=float, default=1.0, help="draft image size / truth image size")
    ap.add_argument("--json", help="write the rows (with missed and extra lists) here")
    ap.add_argument("--min", action="append", default=[], help="CLASS=RECALL, e.g. columns=0.8 (exit 1 below it)")
    ap.add_argument("--quiet", action="store_true", help="table only, no missed/extra lists")
    ap.add_argument("--checklist", help="counts-only checklist (tools/fixtures/plan2.checklist.json) instead of a truth")
    a = ap.parse_args(argv)
    doc = json.loads(pathlib.Path(a.draft).read_text())
    if a.checklist:
        rows = check_list(doc, json.loads(pathlib.Path(a.checklist).read_text()))
        print(f"{'item':16} {'want':>5} {'found':>6}  ok")
        for r in rows:
            print(f"{r['item']:16} {r['want']:>5} {str(r['found']):>6}  {'yes' if r['ok'] else 'NO '}  {r['note']}")
        print(f"{sum(r['ok'] for r in rows)} of {len(rows)} items as drawn")
        if a.json:
            pathlib.Path(a.json).write_text(json.dumps(rows, indent=1))
        return 0
    rows = audit(doc, json.loads(pathlib.Path(a.truth).read_text()), json.loads(pathlib.Path(a.extra).read_text()), a.k)
    print(table(rows))
    if not a.quiet:
        for k, v in rows.items():
            if v.get("missed") or v.get("extra"):
                print(f"\n{k}:")
                if v.get("note"):
                    print(f"  note: {v['note']}")
                if v.get("missed"):
                    print("  missed: " + "; ".join(v["missed"]))
                if v.get("extra"):
                    print("  extra:  " + "; ".join(v["extra"]))
    if a.json:
        pathlib.Path(a.json).write_text(json.dumps(rows, indent=1))
    bad = []
    for spec in a.min:
        cls, _, val = spec.partition("=")
        r = rows.get(cls)
        if r is None or r["recall"] is None or r["recall"] < float(val):
            bad.append(f"{cls}: recall {None if r is None else r['recall']} < {val}")
    if bad:
        print("\nFAIL " + "; ".join(bad))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
