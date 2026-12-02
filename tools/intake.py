"""Validate data/intake.json (rules in schemas/intake.schema.json) and check it against data/plan.json.
usage: intake.py [--require-signed]     exit 1 on any problem; --require-signed also fails while signedOff is empty."""
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
PRESETS = {"warm", "cool", "earthy"}


def problems(intake, plan, root=ROOT):
    e = []
    for k in ("house", "levels", "terrace", "rooms", "fixedItems", "stylePreset", "exteriorPhoto", "signedOff"):
        if k not in intake:
            e.append(f"missing key: {k}")
    if e:
        return e
    if not intake["house"].get("name") or not re.fullmatch(r"[a-z0-9-]+", intake["house"].get("slug", "")):
        e.append("house needs a name and a slug of a-z, 0-9 and -")
    if not intake["levels"]:
        e.append("at least one level")
    for lv in intake["levels"]:
        if not (root / lv.get("plan", "")).is_file():
            e.append(f"level {lv.get('id')}: plan image not found: {lv.get('plan')}")
    if intake["terrace"].get("use") not in ("none", "open", "room"):
        e.append("terrace.use must be none, open or room")
    if intake["stylePreset"] not in PRESETS:
        e.append(f"stylePreset must be one of {sorted(PRESETS)}")
    if not (root / intake["exteriorPhoto"]).is_file():
        e.append(f"exterior photo not found: {intake['exteriorPhoto']}")
    if not re.fullmatch(r"(\d{4}-\d{2}-\d{2})?", intake["signedOff"]):
        e.append("signedOff must be empty or YYYY-MM-DD")
    ids = {r["id"] for r in intake["rooms"]}
    want = {r["id"] for r in plan["rooms"]}
    if ids != want:
        e.append(f"rooms differ from plan.json: only in intake {sorted(ids - want)}, only in plan {sorted(want - ids)}")
    for f in intake["fixedItems"]:
        if f["room"] not in ids | {"basement"}:
            e.append(f"fixed item {f['type']}: unknown room {f['room']}")
    return e


if __name__ == "__main__":
    intake = json.loads((ROOT / "data/intake.json").read_text())
    plan = json.loads((ROOT / "data/plan.json").read_text())
    errs = problems(intake, plan)
    if "--require-signed" in sys.argv and not intake.get("signedOff"):
        errs.append("not signed off: the owner must approve the intake and the plan overlay, then set signedOff to the date")
    print("\n".join("FAIL " + m for m in errs) or "intake: ok" + ("" if intake["signedOff"] else " (not signed off yet)"))
    sys.exit(1 if errs else 0)
