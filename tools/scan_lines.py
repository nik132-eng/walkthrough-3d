"""Snap lines for the trace editor: the faces of straight horizontal and vertical ink runs in a plan image (OpenCV).
usage: scan_lines.py IMAGE [OUT.json] [--minlen 18] [--ink 170]
       scan_lines.py --score [plan_src.json]   how many traced wall faces have a detected line within 1 px

Output (format scan_lines/1), in image pixels with the conventions of plan_src.py (a wall drawn on rows 208..229 has
faces at y = 208 and y = 229):
  {"h": [[y, x0, x1], ...], "v": [[x, y0, y1], ...], "image": {"w", "h", "sha256"}, "params": {...}}
The admin trace page loads this JSON (uploaded with the plan image) and snaps clicks to it; nothing runs on the server.

Method: ink = darkest channel below --ink (the overlay metric's test); opening with a --minlen x 1 kernel keeps runs of
at least --minlen px along one axis (text and hatching drop out); a face is an ink pixel whose neighbour across the run
is not ink; faces are cut into runs along the axis and kept when at least --minlen long. Axis-aligned lines only:
plans with slanted walls get no snap lines for those walls (the 5 cm grid still applies)."""
import hashlib
import json
import pathlib
import sys

import cv2
import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent


def ink_mask(path, ink=170):
    im = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if im is None:
        raise SystemExit(f"cannot read {path}")
    if im.ndim == 2:
        im = cv2.cvtColor(im, cv2.COLOR_GRAY2BGRA)
    elif im.shape[2] == 3:
        im = cv2.cvtColor(im, cv2.COLOR_BGR2BGRA)
    return ((im[..., :3].min(axis=2) < ink) & (im[..., 3] > 128)).astype(np.uint8)


def _runs(mask, minlen):
    """[(row, start, end_inclusive)] of runs of True along each row of a 0/1 array, at least minlen long."""
    out = []
    pad = np.zeros((mask.shape[0], 1), np.int8)
    d = np.diff(np.hstack([pad, mask.astype(np.int8), pad]), axis=1)
    rows, cols = np.nonzero(d)
    vals = d[rows, cols]
    starts = [(r, c) for r, c, v in zip(rows, cols, vals) if v == 1]
    ends = [(r, c) for r, c, v in zip(rows, cols, vals) if v == -1]
    for (r, s), (_, e) in zip(starts, ends):
        if e - s >= minlen:
            out.append((int(r), int(s), int(e - 1)))
    return out


def faces(ink, minlen):
    """Horizontal faces [[y, x0, x1]] of an ink mask (apply to ink.T for vertical faces)."""
    k = cv2.getStructuringElement(cv2.MORPH_RECT, (minlen | 1, 1))   # odd: an even kernel shifts the opening by 1 px
    bars = cv2.morphologyEx(ink, cv2.MORPH_OPEN, k)            # runs of at least minlen along x
    up = np.zeros_like(bars)
    up[1:] = bars[:-1]
    down = np.zeros_like(bars)
    down[:-1] = bars[1:]
    top = bars & (1 - up)
    bot = bars & (1 - down)
    seen, out = set(), []
    for m in (top, bot):
        for r, s, e in _runs(m, minlen):
            if (r, s, e) not in seen:                         # a 1 px line is its own top and bottom face
                seen.add((r, s, e))
                out.append([r, s, e])
    return sorted(out)


def scan(path, minlen=18, ink=170):
    m = ink_mask(path, ink)
    data = pathlib.Path(path).read_bytes()
    return {
        "format": "scan_lines/1",
        "image": {"w": int(m.shape[1]), "h": int(m.shape[0]), "sha256": hashlib.sha256(data).hexdigest()},
        "params": {"minlen": minlen, "ink": ink, "opencv": cv2.__version__},
        "h": faces(m, minlen),
        "v": faces(np.ascontiguousarray(m.T), minlen),
    }


def score(doc, lines, tol=1):
    """Share of traced wall faces (4 per wall rect) with detected lines within tol px covering half the face."""
    H, V = lines["h"], lines["v"]
    hit = total = 0
    missing = []
    for w in doc["walls"]:
        x0, y0, x1, y1 = w["rect"]
        for kind, c, a, b in (("h", y0, x0, x1), ("h", y1, x0, x1), ("v", x0, y0, y1), ("v", x1, y0, y1)):
            total += 1
            cand = H if kind == "h" else V
            need = 0.5 * (b - a)
            cov = np.zeros(int(b - a) + 1, bool)              # union of the lines along the face (joins cut faces up)
            for l in cand:
                if abs(l[0] - c) <= tol and l[2] >= a and l[1] <= b:
                    cov[int(max(a, l[1]) - a):int(min(b, l[2]) - a) + 1] = True
            if cov.sum() >= need:
                hit += 1
            else:
                missing.append(f"{w['id']}:{kind}{c}")
    return hit / max(1, total), missing


def main(argv):
    opt = lambda k, d: type(d)(argv[argv.index(k) + 1]) if k in argv else d
    minlen, ink = opt("--minlen", 18), opt("--ink", 170)
    args = [a for i, a in enumerate(argv[1:], 1) if not a.startswith("--") and argv[i - 1] not in ("--minlen", "--ink")]
    if "--score" in argv:
        src = pathlib.Path(args[0]) if args else ROOT / "data/plan_src.json"
        doc = json.loads(src.read_text())
        lines = scan(ROOT / doc.get("image", "plan/floor-plan.png"), minlen, ink)
        s, miss = score(doc, lines)
        print(f"scan_lines: {len(lines['h'])} horizontal, {len(lines['v'])} vertical lines; "
              f"{s * 100:.1f}% of traced wall faces have lines within 1 px along half their length")
        print("no line under:", " ".join(miss) if miss else "-")
        return 0
    if not args:
        print(__doc__)
        return 2
    out = scan(args[0], minlen, ink)
    text = json.dumps(out, separators=(",", ":"))
    if len(args) > 1:
        pathlib.Path(args[1]).write_text(text)
        print(f"scan_lines: {len(out['h'])} horizontal, {len(out['v'])} vertical lines -> {args[1]} ({len(text)} bytes)")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
