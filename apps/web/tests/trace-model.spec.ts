import { readFileSync } from "node:fs";
import path from "node:path";
import { expect, test } from "@playwright/test";
import { doorSides, doorSwing, emptyDoc, exportDoc, openingRect, parseLength, previewBoxes, snap, validateDoc, validateLines, type PlanSrc } from "../src/lib/trace/model";

// Unit tests of the editor's model (no browser). The schema check must agree with tools/plan_src_json.py on the real house.
const REAL = JSON.parse(readFileSync(path.resolve("../../data/plan_src.json"), "utf8")) as PlanSrc;

test("model: the real house's data/plan_src.json is valid here too, broken copies are not", () => {
  expect(validateDoc(REAL)).toEqual([]);
  const bad: unknown[] = [
    { ...REAL, walls: undefined }, { ...REAL, walls: [{ id: "1x", rect: [0, 0, 1, 1] }] }, { ...REAL, walls: [{ id: "w", rect: [5, 0, 1, 1] }] },
    { ...REAL, evil: 1 }, { ...REAL, doors: [{ ...REAL.doors[0], state: "ajar" }] }, { ...REAL, format: "plan_src/9" },
    { ...REAL, walls: [{ id: "w", rect: [0, 0, 1, 1] }, { id: "w", rect: [0, 0, 2, 2] }] }, { ...REAL, px_per_m: Infinity }, null, [],
  ];
  for (const b of bad) expect(validateDoc(b).length, JSON.stringify(b)?.slice(0, 60)).toBeGreaterThan(0);
  expect(validateLines({ format: "scan_lines/1", h: [[1, 2, 3]], v: [] })).toEqual([]);
  expect(validateLines({ format: "scan_lines/1", h: [[1, 2]], v: [] }).length).toBe(1);
});

test("model: lengths in metres, cm, mm, feet and inches", () => {
  expect(parseLength("9.83")).toBeCloseTo(9.83);
  expect(parseLength("983 cm")).toBeCloseTo(9.83);
  expect(parseLength("9830mm")).toBeCloseTo(9.83);
  expect(parseLength(`32'3"`)).toBeCloseTo(9.8298, 4);
  expect(parseLength("32' 3")).toBeCloseTo(9.8298, 4);
  expect(parseLength("32ft 3in")).toBeCloseTo(9.8298, 4);
  expect(parseLength("12'")).toBeCloseTo(3.6576, 4);
  expect(parseLength("abc")).toBeNaN();
});

test("model: snapping goes to traced edges and plan lines, else the 5 cm grid", () => {
  const d: PlanSrc = { ...emptyDoc(), px_per_m: 100, walls: [{ id: "w1", rect: [40, 40, 360, 50] }], editor: { scale: { a: [40, 40], b: [360, 40], m: 3.2 }, grid: [40, 40] } };
  const lines = { format: "scan_lines/1" as const, h: [[250, 40, 360] as [number, number, number]], v: [[200, 40, 260] as [number, number, number]] };
  const c = { doc: d, lines, r: 8, useLines: true, useGrid: true };
  expect(snap([41.5, 48.7], c)).toEqual({ p: [40, 50], how: "edge x, edge y" });
  expect(snap([203, 247], c)).toEqual({ p: [200, 250], how: "line x, line y" });
  expect(snap([123, 177], c).p).toEqual([125, 175]);                       // 5 cm = 5 px grid from (40, 40)
  expect(snap([123, 177], { ...c, useGrid: false }).p).toEqual([123, 177]);
  expect(snap([203, 247], { ...c, useLines: false }).p).toEqual([205, 245]);
});

test("model: an opening started on a wall spans the wall; at a wall's end it is a free rect", () => {
  const d: PlanSrc = { ...emptyDoc(), walls: [{ id: "w1", rect: [193, 208, 214, 1198] }, { id: "w2", rect: [1078, 208, 1099, 380] }] };
  expect(openingRect(d, [193, 294], [214, 474])).toEqual([193, 294, 214, 474]);
  expect(openingRect(d, [200, 294], [205, 474])).toEqual([193, 294, 214, 474]);
  expect(openingRect(d, [1078, 380], [1099, 492])).toEqual([1078, 380, 1099, 492]);
});

test("model: door swing and its read-back; export adds headers, splits walls, moves the origin", () => {
  for (const end of [0, 1] as const) for (const side of [1, -1] as const) {
    for (const r of [[200, 120, 210, 170], [544, 538, 642, 548]] as [number, number, number, number][]) {
      expect(doorSides({ id: "d", tag: "D", rect: r, head: 2.1, state: "open", ...doorSwing(r, end, side) })).toEqual({ hingeEnd: end, side });
    }
  }
  const d: PlanSrc = { ...emptyDoc(), px_per_m: 100, walls: [{ id: "w1", rect: [40, 40, 360, 50] }, { id: "w2", rect: [30, 50, 40, 200] }],
    doors: [{ id: "d1", tag: "D", rect: [100, 40, 190, 50], head: 2.1, state: "open", ...doorSwing([100, 40, 190, 50], 0, 1) }] };
  const out = exportDoc(d);
  expect(validateDoc(out)).toEqual([]);
  expect(out.walls.map((w) => [w.id, w.rect])).toEqual([["w1_a", [40, 40, 100, 50]], ["w1_b", [190, 40, 360, 50]], ["w2", [30, 50, 40, 200]]]);
  expect(out.headers).toEqual([{ id: "hd_d1", rect: [100, 40, 190, 50], z0: 2.1, z1: 3 }]);
  expect(out.origin).toEqual([30, 40]);
  expect(exportDoc(REAL).headers).toEqual(REAL.headers);   // the real house already has its door headers: none added
});

test("model: preview cuts window openings out of walls and leaves no roof", () => {
  const d: PlanSrc = { ...emptyDoc(), px_per_m: 100, walls: [{ id: "w1", rect: [0, 0, 400, 20] }], windows: [{ id: "win1", tag: "W", rect: [100, 0, 200, 20], sill: 0.9, head: 2.1 }] };
  const b = previewBoxes(d).filter((x) => x.kind === "wall").map((x) => [x.x0, x.x1, x.z0, x.z1]);
  expect(b).toEqual([[0, 1, 0, 3], [1, 2, 0, 0.9], [1, 2, 2.1, 3], [2, 4, 0, 3]]);
  const real = previewBoxes(REAL);
  expect(real.filter((x) => x.kind === "glass")).toHaveLength(REAL.windows.length);
  expect(real.filter((x) => x.kind === "leaf")).toHaveLength(REAL.doors.filter((x) => x.state === "open").length);
  expect(Math.max(...real.map((x) => x.z1))).toBeLessThanOrEqual(3.0);
});

test("model: auto-traced stairs, columns, furniture and sunshades show in the preview and pass through export", () => {
  const d: PlanSrc = { ...emptyDoc(), px_per_m: 100, walls: [{ id: "w1", rect: [0, 0, 400, 20] }],
    columns: [[0, 0, 20, 20]], stairs: [{ id: "stair1", runs: [{ id: "flight", rect: [100, 100, 200, 300], from: "s", treads: 8 }] }],
    furniture: [{ id: "bed1", type: "bed", rect: [250, 100, 400, 300], face: "e", room: "r1", conf: 0.9 }],
    projections: [{ id: "proj1", rect: [100, -50, 200, 0], tag: "B1" }], north: { deg: 0, at: [500, 500] },
    annotations: [{ kind: "tag", text: "W1", c: [150, 10] }] };
  expect(validateDoc(d)).toEqual([]);
  const b = previewBoxes(d);
  const treads = b.filter((x) => x.kind === "stair");
  expect(treads).toHaveLength(8);
  expect(treads[0].y1).toBeCloseTo(3, 5);                  // from the south: the first tread is at the south end
  expect(treads[7].z1).toBeGreaterThan(treads[0].z1);
  expect(b.filter((x) => x.kind === "column")).toHaveLength(1);
  expect(b.filter((x) => x.kind === "furniture")[0].z1).toBeCloseTo(0.5, 5);
  expect(b.filter((x) => x.kind === "sunshade")).toHaveLength(1);
  const out = exportDoc(d);
  expect(out.stairs).toEqual(d.stairs);
  expect(out.furniture).toEqual(d.furniture);
  expect(out.annotations).toEqual(d.annotations);
});
