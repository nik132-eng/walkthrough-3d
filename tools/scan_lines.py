"""Detect dark horizontal/vertical runs in the plan image (used while tracing).
usage: scan_lines.py MINLEN THRESH"""
import sys
import numpy as np
from PIL import Image

ml = int(sys.argv[1]) if len(sys.argv) > 1 else 60
th = int(sys.argv[2]) if len(sys.argv) > 2 else 90
im = np.array(Image.open('plan/floor-plan.png').convert('RGBA')).astype(int)
r, g, b, a = [im[..., i] for i in range(4)]
dark = (r < th) & (g < th) & (b < th) & (a > 128)


def runs(mask, axis, minlen):
    out = []
    n = mask.shape[0] if axis == 0 else mask.shape[1]
    for i in range(n):
        line = mask[i] if axis == 0 else mask[:, i]
        d = np.diff(np.concatenate([[0], line.astype(int), [0]]))
        s = np.where(d == 1)[0]
        e = np.where(d == -1)[0]
        for a_, b_ in zip(s, e):
            if b_ - a_ >= minlen:
                out.append((i, int(a_), int(b_)))
    return out


def merge(rs):
    out = []
    for i, a_, b_ in rs:
        hit = None
        for o in out[-12:]:
            if i - o[1] <= 1 and abs(a_ - o[2]) < 4 and abs(b_ - o[3]) < 4:
                hit = o
        if hit:
            hit[1] = i
        else:
            out.append([i, i, a_, b_])
    return out


hs = [t for t in merge(runs(dark, 0, ml)) if 200 <= t[0] <= 1320 and 190 <= t[2] <= 1340]
vs = [t for t in merge(sorted(runs(dark, 1, ml))) if 190 <= t[0] <= 1340 and t[2] >= 200]
print('H y:x0-x1 | ' + ' '.join(f"{t[0]}:{t[2]}-{t[3]}" for t in hs))
print('V x:y0-y1 | ' + ' '.join(f"{t[0]}:{t[2]}-{t[3]}" for t in vs))
