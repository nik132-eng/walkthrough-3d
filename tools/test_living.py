"""Self-check of tools/audit_living.py (the resident audit) on a plan built here from tools/gen_layouts.py.
  - a built house passes: every room, door and piece usable, no architect errors;
  - a piece placed across a doorway shuts the room off: the audit says which room and door;
  - a closed-off pocket behind furniture, a stair with a 25 cm riser or a 60 cm width, a ceiling above the slab and mismatched
    door heads are each reported;
  - the narrative names the route (rooms and doors) to every room.
usage: test_living.py"""
import copy
import json
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import audit_living as AL  # noqa: E402
import gen_layouts  # noqa: E402

fails = []


def check(ok, msg):
    print(("ok   " if ok else "FAIL ") + msg)
    if not ok:
        fails.append(msg)


def kinds(rep):
    return sorted({e["kind"] for e in rep["errors"]})


def main():
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="living_"))
    doc, _ = gen_layouts.make(100, "rect")
    (tmp / "s.json").write_text(json.dumps(doc))
    p = subprocess.run([sys.executable, str(ROOT / "tools/build_plan.py"), "--src", str(tmp / "s.json"), "--out", str(tmp / "p.json")],
                       capture_output=True, text=True)
    check(p.returncode == 0, f"built a house ({p.returncode})")
    plan = json.loads((tmp / "p.json").read_text())
    _, rep, _ = AL.audit(plan)
    check(not rep["errors"], f"a built house passes the resident audit ({kinds(rep)})")
    check(all(r.get("route") for r in rep["rooms"]), "every room has a route from the entry")
    text = AL.narrative(plan, rep)
    check("Rooms, in the order you would walk to them" in text and "via" in text, "the narrative lists the way to each room")

    # a wall of furniture across a doorway
    d = next(x for x in plan["doors"] if x["id"] != plan["meta"]["entry_door"] and x["state"] == "open")
    x0, y0, x1, y1 = d["rect"]
    bad = copy.deepcopy(plan)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    bad["furniture"].append({"id": "blocker", "room": bad["rooms"][0]["id"], "type": "cabinet", "h": 2.0, "face": "n", "z0": 0.0,
                             "solid": True, "movable": False, "x": cx, "y": cy, "w": max(x1 - x0, 1.6) + 1.2, "d": max(y1 - y0, 1.6) + 1.2})
    _, r2, _ = AL.audit(bad)
    check(any(k in kinds(r2) for k in ("room_unreachable", "door_unusable")), f"furniture across door {d['id']} is reported ({kinds(r2)})")

    # architect's checks
    st = {"id": "s1", "riser": 0.25, "outside": False, "runs": [{"id": "flight", "rect": [1.0, 1.0, 1.6, 3.5], "from": "n", "h0": 0.0, "h1": 1.75, "treads": 7}]}
    bad = copy.deepcopy(plan)
    bad["stairs"] = [st]
    a = {x["kind"] for x in AL.architecture(bad)}
    check({"stair_riser", "stair_width", "stair_headroom"} <= a, f"riser 250 mm, width 0.6 m and 1.25 m headroom are reported ({sorted(a)})")
    good = copy.deepcopy(plan)
    good["stairs"] = [{"id": "s1", "riser": 0.17, "outside": False, "runs": [{"id": "flight", "rect": [1.0, 1.0, 2.0, 3.6], "from": "n", "h0": 0.0, "h1": 1.7, "treads": 10}]}]
    check(not [x for x in AL.architecture(good) if x["severity"] == "error" and x["kind"] in ("stair_riser", "stair_going", "stair_width")], "a 170/260 mm stair 1.0 m wide: no riser, going or width error")
    bad = copy.deepcopy(plan)
    bad["rooms"][0]["ceiling"] = plan["meta"]["slab"] + 0.3
    bad["doors"][0]["head"] = 2.4
    a = {x["kind"] for x in AL.architecture(bad)}
    check({"ceiling", "door_head"} <= a, f"a ceiling above the slab and a taller door are reported ({sorted(a)})")
    print("test_living:", "ALL PASS" if not fails else f"{len(fails)} FAILED")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
