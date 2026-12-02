"""Write tools/plan_src.py as plan_src.json (schemas/plan_src.schema.json). Deterministic: same input, same bytes.
usage: plan_src_to_json.py [OUT]     default data/plan_src.json
       plan_src_to_json.py --check   exit 1 when data/plan_src.json is not what plan_src.py gives today (CI)"""
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import plan_src  # noqa: E402
import plan_src_json as P  # noqa: E402


def text():
    doc = P.from_module(plan_src)
    errs = P.validate(doc)
    if errs:
        raise SystemExit("plan_src.py does not fit the schema: " + "; ".join(errs[:10]))
    # one line per number array, so a wall reads as {"id": ..., "rect": [193, 208, 686, 229]}
    s = json.dumps(doc, indent=1)
    s = re.sub(r"\[\s+(-?[\d.eE+-]+(?:,\s+-?[\d.eE+-]+)*)\s+\]", lambda m: "[" + ", ".join(v.strip() for v in m.group(1).split(",")) + "]", s)
    return s + "\n"


def main(argv):
    out = ROOT / "data/plan_src.json"
    if "--check" in argv:
        ok = out.exists() and out.read_text() == text()
        print("plan_src_to_json: data/plan_src.json " + ("matches tools/plan_src.py" if ok else "is STALE: run tools/plan_src_to_json.py"))
        return 0 if ok else 1
    if len(argv) > 1:
        out = pathlib.Path(argv[1])
    out.write_text(text())
    print(f"plan_src_to_json: wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
