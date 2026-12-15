"""Self-check of the stair rules of tools/auto_symbols.py + tools/auto_trace.py on a drawing made here (no owner plan):
a house outline, a stair room open only at its north end (walls on both long sides and at the south end), a flight of
7 treads with an arrow whose head points at the SEALED south end, and the landing mark (a square with two diagonals) there.
Real-world rules the tracer must follow (the 'where do I get onto this stair?' question):
  - the landing is found and joined to the flight's box;
  - the flight starts at the open end (north) and rises toward the landing, whatever the arrow says;
  - a room that the open end touches grows over the gap so the foot is on walkable floor;
  - the stair counts as inside (a stair room), so the build puts it on the floor, not on the ground outside.
usage: test_stair_access.py (calls the functions on masks of the drawing; the whole tracer needs a CAD-style drawing)"""
import pathlib
import sys

import cv2
import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
RED, BLK, YEL, BG = (230, 30, 30), (20, 20, 20), (230, 200, 60), (255, 255, 255)
fails = []


def check(ok, msg):
    print(("ok   " if ok else "FAIL ") + msg)
    if not ok:
        fails.append(msg)


def drawing():
    im = np.full((760, 1000, 3), BG, np.uint8)
    rect = lambda x0, y0, x1, y1, c: cv2.rectangle(im, (x0, y0), (x1, y1), c, -1)
    # house outline 14 px walls (0.14 m at 100 px/m), x 100..900, y 100..574
    for r in ((100, 100, 900, 114), (100, 560, 900, 574), (100, 100, 114, 574), (886, 100, 900, 574)):
        rect(*r, RED)
    # stair room: x 600..714 (walls 14 px + 100 px clear), from y 330 to the south wall; open to the north
    rect(600, 344, 614, 574, RED)
    rect(700, 344, 714, 574, RED)
    # a partition so the room above the stair is a room of its own
    rect(114, 330, 600, 344, RED)
    # flight: 7 treads of 25 px (0.25 m) from y 340 to 515, tread lines across the 86 px clear width
    for k in range(8):
        y = 340 + 25 * k
        cv2.line(im, (614, y), (700, y), BLK, 2)
    # landing mark below the flight: diagonals meeting at the middle of the flight's end line
    cv2.line(im, (657, 515), (614, 558), BLK, 2)
    cv2.line(im, (657, 515), (700, 558), BLK, 2)
    cv2.line(im, (614, 558), (700, 558), BLK, 2)
    # arrow: tail near the open north end, head at the sealed south end (the wrong way round)
    cv2.line(im, (657, 350), (657, 556), YEL, 2)
    cv2.line(im, (657, 556), (645, 536), YEL, 2)
    cv2.line(im, (657, 556), (669, 536), YEL, 2)
    return im


def main():
    sys.path.insert(0, str(ROOT / "tools"))
    import auto_symbols as SY
    import auto_trace as A
    rgb = cv2.cvtColor(drawing(), cv2.COLOR_BGR2RGB)
    m = A.colours(rgb)
    ppm, T = 100.0, 14.0
    walls = [[100, 100, 900, 114], [100, 560, 900, 574], [100, 100, 114, 574], [886, 100, 900, 574], [600, 344, 614, 574],
             [700, 344, 714, 574], [114, 330, 600, 344]]
    rooms = [{"id": "hall", "name": "Hall", "rects": [[614, 114, 886, 330]]}, {"id": "left", "name": "Left", "rects": [[114, 114, 600, 330]]}]
    fl = SY.stairs(m, T, ppm, rooms, walls)
    check(len(fl) == 1, f"one flight read ({len(fl)})")
    if not fl:
        return 1
    f = fl[0]
    check(6 <= f["treads"] <= 8, f"about 7 treads ({f['treads']})")
    check(f["landing"] is not None, "landing mark found (square with two diagonals)")
    if f["landing"]:
        check(f["landing"][1] >= f["rect"][3] - 6 and f["landing"][3] - f["landing"][1] > 35, f"landing lies beyond the flight's south end, {(f['landing'][3] - f['landing'][1]) / ppm:.2f} m deep")
    # the drawn arrow points at the sealed south end: the build must still start the flight at the open north end
    doc = {"walls": [{"id": f"w{i}", "rect": q} for i, q in enumerate(walls)], "rooms": rooms,
           "stairs": [{"id": "stair1", "runs": [{"id": "flight", "rect": f["rect"], "from": "s", "treads": f["treads"]},
                                                {"id": "landing", "rect": f["landing"] or [614, 515, 700, 558], "from": "s", "treads": 1}]}]}
    notes = A.stair_access(doc, ppm)
    run = doc["stairs"][0]["runs"][0]
    check(run["from"] == "n" and notes and notes[0].get("flipped"), f"foot turned to the open north end (from={run['from']})")
    check(doc["stairs"][0].get("inside") is True, "walled on both long sides: counts as a stair room (inside)")
    # the room above the stair grows over a 0.2 m gap so the foot opens onto floor
    doc["rooms"][0]["rects"] = [[614, 114, 886, 322]]
    done = A.link_stairs(doc, ppm, 1000, 760)
    check(bool(done) and done[0]["room"] == "hall", f"room joined to the stair's open end ({done})")
    print("test_stair_access:", "ALL PASS" if not fails else f"{len(fails)} FAILED")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
