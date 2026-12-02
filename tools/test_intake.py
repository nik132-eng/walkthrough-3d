"""Self-check for intake.py. usage: test_intake.py"""
import copy
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import intake as it

intake = json.loads((ROOT / "data/intake.json").read_text())
plan = json.loads((ROOT / "data/plan.json").read_text())
assert not it.problems(intake, plan), it.problems(intake, plan)

bad = copy.deepcopy(intake)
bad["rooms"].pop()
bad["stylePreset"] = "neon"
bad["signedOff"] = "yesterday"
msgs = " | ".join(it.problems(bad, plan))
assert "rooms differ" in msgs and "stylePreset" in msgs and "signedOff" in msgs, msgs
print("test_intake: ALL PASS")
