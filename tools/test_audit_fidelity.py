"""Fidelity floor for tools/auto_trace.py, measured by tools/audit_fidelity.py against the hand trace of plan/floor-plan.png.
usage: test_audit_fidelity.py
Full size and a 60 % copy. The floors sit a little under what the tracer reaches today (docs/auto-trace-fidelity.md),
so a regression fails and normal jitter does not. The symbol rules were tuned on this drawing: these numbers are an
upper bound for other plans, not a promise (the owner's second plan is measured with a counts-only checklist,
tools/fixtures/plan2.checklist.json, outside CI because the drawing is not in the repo).
Also checks the checklist counter on a small synthetic draft."""
import json
import pathlib
import subprocess
import sys
import tempfile

import cv2

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import audit_fidelity as AF  # noqa: E402

FLOORS = {
    "full": dict(walls=0.50, doors=0.85, windows=0.90, window_tags=0.90, rooms=0.60, labels=0.90, columns=0.90, stairs=0.75,
                 stair_dir=0.75, projections=0.85, tags=0.90, dims=0.80, compass=1.0, **{"furniture (all)": 0.90}),
    "s60": dict(walls=0.30, doors=0.55, windows=0.90, window_tags=0.80, rooms=0.30, labels=0.90, columns=0.85, stairs=0.75,
                stair_dir=0.75, projections=0.85, tags=0.85, dims=0.80, compass=1.0, **{"furniture (all)": 0.55}),
}
PRECISION = {"full": {"furniture (all)": 0.90, "stairs": 0.90, "columns": 0.90}, "s60": {"furniture (all)": 0.65}}


def ok(msg):
    print("ok   " + msg)


def main():
    tmp = pathlib.Path(tempfile.mkdtemp())
    img = cv2.imread(str(ROOT / "plan/floor-plan.png"))
    s60 = tmp / "s60.png"
    cv2.imwrite(str(s60), cv2.resize(img, None, fx=0.6, fy=0.6, interpolation=cv2.INTER_AREA))
    fails = []
    for name, src, k in (("full", ROOT / "plan/floor-plan.png", 1.0), ("s60", s60, 0.6)):
        out = tmp / f"{name}.json"
        subprocess.run([sys.executable, str(ROOT / "tools/auto_trace.py"), str(src), "--out", str(out)], check=True,
                       capture_output=True)
        rows = AF.audit(json.loads(out.read_text()), k=k)
        for cls, floor in FLOORS[name].items():
            r = rows[cls]["recall"]
            if r is not None and r >= floor:
                ok(f"{name}: {cls} recall {r} (floor {floor})")
            else:
                fails.append(f"{name}: {cls} recall {r} < {floor}")
        for cls, floor in PRECISION[name].items():
            p = rows[cls]["precision"]
            if p is not None and p >= floor:
                ok(f"{name}: {cls} precision {p} (floor {floor})")
            else:
                fails.append(f"{name}: {cls} precision {p} < {floor}")

    doc = {"px_per_m": 100, "rooms": [{"name": "Room 1"}, {"name": "Passage"}],
           "stairs": [{"runs": [{}]}, {"runs": [{}, {}]}], "columns": [[0, 0, 1, 1]] * 4,
           "furniture": [{"type": "sofa", "rect": [0, 0, 200, 80]}, {"type": "sofa", "rect": [195, 0, 280, 220]},
                         {"type": "sofa", "rect": [600, 600, 700, 680]}, {"type": "wc", "rect": [0, 0, 1, 1]},
                         {"type": "squat_pan", "rect": [0, 0, 1, 1]}, {"type": "mandir", "rect": [0, 0, 1, 1]}]}
    c = AF.checklist_counts(doc)
    assert (c["stair_flights"], c["l_sofa"], c["wc_western"], c["wc_indian"], c["pooja_unit"], c["columns"], c["unnamed_rooms"]) == \
        (3, 1, 1, 1, 1, 4, 1), c
    rows = AF.check_list(doc, json.loads((ROOT / "tools/fixtures/plan2.checklist.json").read_text()))
    assert {r["item"] for r in rows} >= {"stair_flights", "basins", "beds", "l_sofa", "columns"}
    assert not any(r["item"] == "columns" and r["ok"] for r in rows)       # 4 is outside 10 +- 3
    ok("checklist counter (synthetic draft): flights, L-sofa from touching pieces, WC kinds, unnamed rooms")
    fx = (ROOT / "tools/fixtures/plan2.checklist.json").read_text()
    assert "Mr" not in fx and "/20" not in fx, "the checklist must not carry the title block's text"
    ok("plan2 checklist holds counts only")
    if fails:
        print("\n".join("FAIL " + f for f in fails))
        sys.exit(1)
    print("test_audit_fidelity: ALL PASS")


if __name__ == "__main__":
    main()
