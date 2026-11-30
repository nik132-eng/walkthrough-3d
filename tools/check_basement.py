"""Asserts for the basement trace in data/plan.json (chunk 2 of docs/phase2-plan.md). usage: check_basement.py"""
import json, pathlib
P = json.load(open(pathlib.Path(__file__).resolve().parent.parent / "data/plan.json"))
B, ft = P["basement"], 0.3048
ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name, info)


w = [r["rect"] for r in B["walls"] if r["id"] in ("b_w", "b_e", "b_s")]
check("outer size 33'3\" x 37'4.5\"", abs(max(r[2] for r in w) - 33.25 * ft) < 0.05 and abs(max(r[3] for r in w) - 37.375 * ft) < 0.05,
      (round(max(r[2] for r in w), 2), round(max(r[3] for r in w), 2)))
ti = B["tank"]["inner"]
check("tank inner 13'3\" x 16'0\" (the drawing's BEDROOM label)", abs((ti[2] - ti[0]) - 13.25 * ft) < 0.06 and abs((ti[3] - ti[1]) - 16 * ft) < 0.06,
      (round(ti[2] - ti[0], 3), round(ti[3] - ti[1], 3)))
check("six columns, each about 0.24 m", len(B["columns"]) == 6 and all(abs((c[2] - c[0]) - 0.24) < 0.02 for c in B["columns"]))
st = B["stair"]
flight = next(r for r in st["runs"] if r["id"] == "flight")
check("stair: 16 risers, 4 up to the landing + 12 on the flight", st["risers"] == 16 and sum(r["treads"] for r in st["runs"]) == 15
      and abs(flight["h1"] - 15 * st["riser"]) < 0.002, (st["risers"], flight["h1"]))
check("stair platform at -0.107 m, just under the ground-floor sill", abs(st["platform_z"] - (B["floor_z"] + 16 * st["riser"])) < 0.002, st["platform_z"])
e = P["ext_stair"]["rect"]
check("D3: flight east end matches the external stair's east end within 0.15 m", abs(flight["rect"][2] - e[2]) < 0.15, (flight["rect"][2], e[2]))
check("D3: stair strip y matches the external stair within 0.15 m", abs(flight["rect"][1] - e[1]) < 0.15 and abs(flight["rect"][3] - e[3]) < 0.15, (flight["rect"][1], e[1]))
d2 = next(d for d in P["doors"] if d["id"] == "d_north")["rect"]
pl = st["platform"]
check("platform lies in front of the ground-floor north door D2", pl[0] <= d2[0] and pl[2] >= d2[2], (pl[0], pl[2], d2[0], d2[2]))
check("clear height 2.7 m", abs(B["clear_h"] - 2.7) < 0.001)
op, car, tk = B["opening"]["rect"], B["car_bay"], B["tank"]["outer"]
check("opening is 3.36 m wide, car bay on its axis (+-0.6 m)", abs((op[2] - op[0]) - 3.36) < 0.05 and abs((car[0] + car[2]) / 2 - (op[0] + op[2]) / 2) < 0.6)
check("car bay clear of the tank and inside the room", car[1] > tk[3] and car[3] < B["rooms"][0]["rects"][0][3])
check("ground floor unchanged: 10 rooms and 3 floor slabs as before", len(P["rooms"]) == 10 and len(P["floor_slabs"]) == 3)
rp = B["ramp"]["rect"]
check("ramp slope under 8% over the full driveway run", (B["road_z"] - B["floor_z"]) / (rp[3] - rp[1]) < 0.08, round((B["road_z"] - B["floor_z"]) / (rp[3] - rp[1]) * 100, 1))
print("ALL PASS" if ok else "FAILED")
raise SystemExit(0 if ok else 1)
