"""Self-check of the generic plan route (SaaS: build_plan.py --src X.json without --base, tools/generic_plan.py).
usage: test_generic_plan.py
For the two fixtures (tools/fixtures/synth_house.json: 3 rooms; house1_trace.json: house 1's trace as the editor exports
it, without stairs, basement or site): a complete plan.json (types, furniture, a light and a view per room, entry,
style, collision), no check_rules failure, every room reachable at 0.68 m, deterministic output; name inference."""
import json
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import check_paths  # noqa: E402
import check_rules  # noqa: E402
import generic_plan as G  # noqa: E402


def ok(msg):
    print("ok   " + msg)


assert [G.infer_type(n) for n in ("Master Bedroom", "Hall", "Kitchen", "Dining", "Common Bath", "Puja", "Utility", "Passage",
                                  "Balcony", "Store")] == ["bedroom", "living", "kitchen", "dining", "toilet", "pooja", "wash",
                                                           "lobby", "verandah", "other"]
ok("room type inferred from the name (contract keywords)")
assert [v["id"] for v in G.style("natural")["variants"]][0] == "earthy" and G.style("cool")["variants"][0]["id"] == "cool"
ok("style preset first")

tmp = pathlib.Path(tempfile.mkdtemp())
for fx, want in (("synth_house", {"living": "living", "bedroom": "bedroom", "kitchen": "kitchen"}),
                 ("house1_trace", None)):
    outs = []
    for k in range(2):
        out = tmp / f"{fx}{k}.json"
        subprocess.run([sys.executable, str(ROOT / "tools/build_plan.py"), "--src", str(ROOT / f"tools/fixtures/{fx}.json"), "--out", str(out)],
                       check=True, capture_output=True)
        outs.append(out.read_text())
    assert outs[0] == outs[1], f"{fx}: build is not deterministic"
    plan = json.loads(outs[0])
    ids = [r["id"] for r in plan["rooms"]]
    assert all(r["type"] in G.TYPES for r in plan["rooms"])
    if want:
        assert {r["id"]: r["type"] for r in plan["rooms"]} == want
    assert set(plan["views"]) == set(ids), "a view per room"
    assert {l["room"] for l in plan["lights"]} == set(ids), "a light per room"
    assert plan["furniture"] and plan["collision"]["segments"] and plan["style"]["variants"]
    assert plan["meta"]["generic"] and plan["meta"]["entry_door"] and len(plan["meta"]["entry"]) == 2
    assert "basement" not in plan and "site" not in plan and plan["stairs"] == []
    fails = check_rules.run(plan, repo=False)
    assert not fails, fails
    check_paths.plan = plan
    res, start = check_paths.check(0.68)
    assert start and all(res.values()), res
    ok(f"{fx}: {len(ids)} rooms, {len(plan['furniture'])} pieces, {len(plan['lights'])} lights, entry {plan['meta']['entry_door']}, "
       f"0 rule failures, all rooms reachable at 0.68 m, deterministic")

h1 = json.loads((tmp / "house1_trace0.json").read_text())
assert h1["meta"]["entry_door"] == "d_main", "the front door opens onto the verandah"
ok("house 1 trace: the front door (onto the verandah) is the entry")
print("test_generic_plan: ALL PASS")
