/* The click-to-trace editor's data model (M3). Pure functions only (no DOM, no Node), shared by the editor in the
 * browser, the trace API on the server and the tests.
 *
 * The document is a plan_src.json (schemas/plan_src.schema.json): image pixels, x right, y down, rect = [x0, y0, x1, y1]
 * with inclusive pixel edges (a wall drawn on rows 208..229 is [.., 208, .., 229]), heights in metres. The editor keeps
 * its own extras under `editor` (scale points); build_plan.py ignores them. exportDoc() adds what the pipeline expects
 * and the editor does not ask for: origin at the outer NW corner, a header over every door, walls split under doors. */
import schema from "@/generated/plan-src.schema.json" with { type: "json" };

export type Rect = [number, number, number, number];
export type Pt = [number, number];
export type Wall = { id: string; rect: Rect; z0?: number; z1?: number };
export type Header = { id: string; rect: Rect; z0: number; z1: number };
export type Win = { id: string; tag: string; rect: Rect; sill: number; head: number };
export type Door = { id: string; tag: string; rect: Rect; head: number; state: "open" | "closed"; hinge: Pt; leaf_end: Pt };
export const ROOM_TYPES = ["bedroom", "living", "kitchen", "dining", "toilet", "pooja", "wash", "lobby", "verandah", "other"] as const;
export type RoomType = (typeof ROOM_TYPES)[number];
export type Room = { id: string; name: string; written_size?: string; rects: Rect[]; ceiling: number; floor: string; label: Pt; type?: RoomType };
export type EditorMeta = { scale?: { a: Pt; b: Pt; m: number }; grid?: Pt; lines_sha256?: string };
/* What tools/auto_trace.py reads from the drawing beyond walls/openings/rooms (optional; the editor shows them and
 * passes them through unchanged; the generic build turns them into stairs, furniture and sunshades). */
export type Side = "n" | "e" | "s" | "w";
export type StairRun = { id: string; rect: Rect; from: Side; treads: number };
export type Stair = { id: string; runs: StairRun[]; conf?: number; inside?: boolean };
export type Piece = { id: string; type: string; rect: Rect; face?: Side; room?: string; conf?: number };
export type Projection = { id: string; rect: Rect; tag?: string };
export type Annotation = { kind: "tag" | "dim" | "sill" | "note"; text: string; c: Pt; ft?: number };
export type PlanSrc = {
  $schema?: string; format: "plan_src/1"; image?: string; px_per_m: number; origin: Pt;
  slab?: number; slab_t?: number; door_head?: number; ground_z?: number; riser?: number;
  walls: Wall[]; headers?: Header[]; windows: Win[]; doors: Door[]; rooms: Room[];
  columns?: Rect[]; stairs?: Stair[]; furniture?: Piece[]; projections?: Projection[]; north?: { deg: number; at: Pt }; annotations?: Annotation[];
  editor?: EditorMeta; [k: string]: unknown;
};
export type Lines = { format: "scan_lines/1"; h: [number, number, number][]; v: [number, number, number][]; image?: { w: number; h: number; sha256?: string }; params?: unknown };
export type Kind = "walls" | "headers" | "windows" | "doors" | "rooms";

export const SLAB = 3.0, DOOR_HEAD = 2.1;
export const LIMITS = { traceBytes: 512 * 1024, linesBytes: 1024 * 1024, imageBytes: 4_000_000, lines: 20_000 };

export function emptyDoc(): PlanSrc {
  return { format: "plan_src/1", px_per_m: 100, origin: [0, 0], slab: SLAB, door_head: DOOR_HEAD, walls: [], headers: [], windows: [], doors: [], rooms: [], editor: {} };
}

/* ------------------------------------------------------------------------------------------------ validation */
type S = Record<string, any>;   // eslint-disable-line @typescript-eslint/no-explicit-any
const ROOT = schema as S;

function check(v: unknown, s: S, path: string, errs: string[]) {
  if (errs.length > 20) return;
  if (s.$ref) s = ROOT.$defs[String(s.$ref).split("/").pop()!];
  const types: string[] = s.type ? (Array.isArray(s.type) ? s.type : [s.type]) : [];
  const is: Record<string, (x: unknown) => boolean> = {
    object: (x) => !!x && typeof x === "object" && !Array.isArray(x), array: Array.isArray, string: (x) => typeof x === "string",
    number: (x) => typeof x === "number" && Number.isFinite(x), integer: Number.isInteger, null: (x) => x === null, boolean: (x) => typeof x === "boolean",
  };
  if (types.length && !types.some((t) => is[t](v))) { errs.push(`${path}: expected ${types.join("/")}`); return; }
  if (s.enum && !s.enum.includes(v)) errs.push(`${path}: must be one of ${s.enum.join(", ")}`);
  if ("const" in s && v !== s.const) errs.push(`${path}: must be ${JSON.stringify(s.const)}`);
  if (typeof v === "string") {
    if (s.maxLength !== undefined && v.length > s.maxLength) errs.push(`${path}: longer than ${s.maxLength}`);
    if (s.pattern && !new RegExp(s.pattern).test(v)) errs.push(`${path}: does not match ${s.pattern}`);
  }
  if (typeof v === "number") {
    if (s.minimum !== undefined && v < s.minimum) errs.push(`${path}: below ${s.minimum}`);
    if (s.maximum !== undefined && v > s.maximum) errs.push(`${path}: above ${s.maximum}`);
    if (s.exclusiveMinimum !== undefined && v <= s.exclusiveMinimum) errs.push(`${path}: must be above ${s.exclusiveMinimum}`);
  }
  if (Array.isArray(v)) {
    if (s.minItems !== undefined && v.length < s.minItems) errs.push(`${path}: fewer than ${s.minItems} items`);
    if (s.maxItems !== undefined && v.length > s.maxItems) { errs.push(`${path}: more than ${s.maxItems} items`); return; }
    if (s.items) v.forEach((x, i) => check(x, s.items, `${path}[${i}]`, errs));
  }
  if (is.object(v)) {
    const o = v as Record<string, unknown>;
    for (const k of s.required ?? []) if (!Object.prototype.hasOwnProperty.call(o, k)) errs.push(`${path}: missing ${k}`);
    const props: S = s.properties ?? {};
    for (const k of Object.keys(o)) {
      if (Object.prototype.hasOwnProperty.call(props, k)) check(o[k], props[k], `${path}.${k}`, errs);
      else if (s.additionalProperties === false) errs.push(`${path}: unknown key ${k}`);
    }
  }
}

/** Problems with a plan_src.json document (same rules as tools/plan_src_json.py validate()); empty = valid. */
export function validateDoc(doc: unknown): string[] {
  const errs: string[] = [];
  check(doc, ROOT, "$", errs);
  if (errs.length) return errs;
  const d = doc as PlanSrc;
  for (const k of ["walls", "headers", "windows", "doors", "rooms"] as Kind[]) {
    const items = (d[k] ?? []) as { id: string; rect?: Rect; rects?: Rect[] }[];
    const seen = new Set<string>();
    items.forEach((it, i) => {
      if (seen.has(it.id)) errs.push(`$.${k}: duplicate id ${it.id}`);
      seen.add(it.id);
      for (const r of k === "rooms" ? it.rects! : [it.rect!]) if (r[0] > r[2] || r[1] > r[3]) errs.push(`$.${k}[${i}]: rect must have x0 <= x1 and y0 <= y1`);
    });
  }
  const ed = d.editor as S | undefined;
  if (ed && JSON.stringify(ed).length > 2000) errs.push("$.editor: too large");
  return errs;
}

/** Problems with a scan_lines.py JSON; empty = valid. */
export function validateLines(x: unknown): string[] {
  if (!x || typeof x !== "object" || Array.isArray(x)) return ["lines must be a JSON object"];
  const l = x as S;
  if (l.format !== "scan_lines/1") return ['lines.format must be "scan_lines/1" (tools/scan_lines.py output)'];
  for (const k of ["h", "v"]) {
    if (!Array.isArray(l[k])) return [`lines.${k} must be an array`];
    if (l[k].length > LIMITS.lines) return [`lines.${k}: more than ${LIMITS.lines} lines`];
    for (const t of l[k]) if (!Array.isArray(t) || t.length !== 3 || !t.every((n: unknown) => typeof n === "number" && Number.isFinite(n) && Math.abs(n) < 1e5)) return [`lines.${k}: each line is [pos, from, to]`];
  }
  return [];
}

/** Only the keys the editor understands; drops anything else (so a stored document never carries unknown fields). */
export function cleanLines(l: Lines): Lines {
  return { format: "scan_lines/1", h: l.h, v: l.v, ...(l.image ? { image: { w: Number(l.image.w), h: Number(l.image.h), ...(typeof l.image.sha256 === "string" ? { sha256: l.image.sha256.slice(0, 64) } : {}) } } : {}) };
}

/* ------------------------------------------------------------------------------------------------ helpers */
export const rectOf = (a: Pt, b: Pt): Rect => [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[0], b[0]), Math.max(a[1], b[1])];
export const r2 = (v: number) => Math.round(v * 100) / 100;
export const inRect = (p: Pt, r: Rect, pad = 0) => p[0] >= r[0] - pad && p[0] <= r[2] + pad && p[1] >= r[1] - pad && p[1] <= r[3] + pad;
export const horiz = (r: Rect) => r[2] - r[0] >= r[3] - r[1];

/** "9.83", "9.83 m", "983 cm", "9830 mm", "32'3\"", "32' 3", "32ft 3in", "32'" -> metres (NaN if unreadable). */
export function parseLength(s: string): number {
  const t = s.trim().toLowerCase().replace(/\s+/g, " ");
  let m = t.match(/^(\d+(?:\.\d+)?) ?(?:'|ft|feet|foot)(?: ?(\d+(?:\.\d+)?) ?(?:"|''|in|inch|inches)?)?$/);
  if (m) return (Number(m[1]) * 12 + Number(m[2] ?? 0)) * 0.0254;
  m = t.match(/^(\d+(?:\.\d+)?) ?(mm|cm|m)?$/);
  if (m) return Number(m[1]) / ({ mm: 1000, cm: 100, m: 1 }[m[2] ?? "m"] ?? 1);
  return NaN;
}

export function slugId(name: string, taken: Set<string>, prefix = "r"): string {
  let id = name.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 40);
  if (!/^[a-z]/.test(id)) id = `${prefix}_${id}`.replace(/_+$/, "");
  let out = id, i = 2;
  while (taken.has(out)) out = `${id}_${i++}`;
  return out;
}

export function nextId(prefix: string, taken: Set<string>) {
  let i = 1;
  while (taken.has(`${prefix}${i}`)) i++;
  return `${prefix}${i}`;
}

export const allIds = (d: PlanSrc) => new Set([...d.walls, ...(d.headers ?? []), ...d.windows, ...d.doors, ...d.rooms].map((x) => x.id));

/* ------------------------------------------------------------------------------------------------ snapping */
export type SnapCtx = { doc: PlanSrc; lines: Lines | null; r: number; useLines: boolean; useGrid: boolean };
export type Snapped = { p: Pt; how: string };

/** Snap a point (image px), each axis on its own: to the nearest edge of something already traced or detected plan line
 *  within c.r (so a tap near a corner lands on both of its lines), else to the 5 cm grid from the first wall corner. */
export function snap(p: Pt, c: SnapCtx): Snapped {
  const V: [number, number, number, number][] = [], H: [number, number, number, number][] = [];   // [pos, from, to, rank]
  const add = (r: Rect) => { V.push([r[0], r[1], r[3], 0], [r[2], r[1], r[3], 0]); H.push([r[1], r[0], r[2], 0], [r[3], r[0], r[2], 0]); };
  for (const w of [...c.doc.walls, ...(c.doc.headers ?? []), ...c.doc.windows, ...c.doc.doors]) add(w.rect);
  for (const r of c.doc.rooms) r.rects.forEach(add);
  if (c.useLines && c.lines) {
    for (const [pos, a, b] of c.lines.v) V.push([pos, a, b, 1]);
    for (const [pos, a, b] of c.lines.h) H.push([pos, a, b, 1]);
  }
  const axis = (pos: number, along: number, ls: [number, number, number, number][]) => {
    let hit: [number, number] | null = null, d0 = c.r + 1e-9;
    for (const l of ls) {
      const d = Math.abs(l[0] - pos);
      if (along < l[1] - c.r || along > l[2] + c.r) continue;
      if (d < d0 - 1e-9 || (hit && Math.abs(d - d0) < 1e-9 && l[3] < hit[1])) { d0 = d; hit = [l[0], l[3]]; }
    }
    return hit;
  };
  const hx = axis(p[0], p[1], V), hy = axis(p[1], p[0], H);
  let x = hx ? hx[0] : null, y = hy ? hy[0] : null;
  const how = [hx ? (hx[1] ? "line x" : "edge x") : "", hy ? (hy[1] ? "line y" : "edge y") : ""];
  const sc = c.doc.editor?.scale, g = c.doc.editor?.grid;
  if (c.useGrid && sc && g) {
    const step = 0.05 * c.doc.px_per_m;                    // 5 cm in px, from the grid origin (first wall corner)
    if (x === null) { x = g[0] + Math.round((p[0] - g[0]) / step) * step; how[0] = "5 cm x"; }
    if (y === null) { y = g[1] + Math.round((p[1] - g[1]) / step) * step; how[1] = "5 cm y"; }
  }
  const h = how.filter(Boolean);
  return { p: [r2(x ?? p[0]), r2(y ?? p[1])], how: h.length ? h.join(", ") : "free" };
}

/** The wall a door or window click lands on, when it is inside the wall and not at one of its ends. */
export function wallAt(d: PlanSrc, p: Pt, tol = 1): Wall | null {
  for (const w of d.walls) {
    const r = w.rect;
    if (!inRect(p, r, 0.01)) continue;
    const along = horiz(r) ? p[0] : p[1], lo = horiz(r) ? r[0] : r[1], hi = horiz(r) ? r[2] : r[3];
    if (along - lo > tol && hi - along > tol) return w;
  }
  return null;
}

/** Opening rect from two clicks: across the whole wall when the first click is on a wall, else the two corners. */
export function openingRect(d: PlanSrc, a: Pt, b: Pt): Rect {
  const w = wallAt(d, a);
  if (!w) return rectOf(a, b);
  const r = w.rect;
  return horiz(r) ? [Math.min(a[0], b[0]), r[1], Math.max(a[0], b[0]), r[3]] : [r[0], Math.min(a[1], b[1]), r[2], Math.max(a[1], b[1])];
}

/* ------------------------------------------------------------------------------------------------ doors */
/** Hinge at one end of the opening on the swing side; open leaf at 90 degrees, as long as the opening. */
export function doorSwing(rect: Rect, hingeEnd: 0 | 1, side: 1 | -1): { hinge: Pt; leaf_end: Pt } {
  const h = horiz(rect);
  const w = h ? rect[2] - rect[0] : rect[3] - rect[1];
  const hinge: Pt = h ? [hingeEnd ? rect[2] : rect[0], side > 0 ? rect[3] : rect[1]] : [side > 0 ? rect[2] : rect[0], hingeEnd ? rect[3] : rect[1]];
  const leaf: Pt = h ? [hinge[0], hinge[1] + side * w] : [hinge[0] + side * w, hinge[1]];
  return { hinge: [r2(hinge[0]), r2(hinge[1])], leaf_end: [r2(leaf[0]), r2(leaf[1])] };
}

/** Which end the hinge is at and which side the leaf opens to, read back from a door. */
export function doorSides(d: Door): { hingeEnd: 0 | 1; side: 1 | -1 } {
  const r = d.rect, h = horiz(r);
  const mid = h ? (r[0] + r[2]) / 2 : (r[1] + r[3]) / 2, at = h ? d.hinge[0] : d.hinge[1];
  const across = h ? d.leaf_end[1] - d.hinge[1] : d.leaf_end[0] - d.hinge[0];
  return { hingeEnd: at > mid ? 1 : 0, side: across >= 0 ? 1 : -1 };
}

/* ------------------------------------------------------------------------------------------------ export */
const overlapArea = (a: Rect, b: Rect) => Math.max(0, Math.min(a[2], b[2]) - Math.max(a[0], b[0])) * Math.max(0, Math.min(a[3], b[3]) - Math.max(a[1], b[1]));
const sameRect = (a: Rect, b: Rect, tol = 1) => a.every((v, i) => Math.abs(v - b[i]) <= tol);

/** The plan_src.json the pipeline reads: origin at the NW corner of the walls, a header over each door, walls split
 *  where a door was placed on them, numbers rounded to 0.01 px. The editor's scale points stay under `editor`. */
export function exportDoc(src: PlanSrc, image = "plan/floor-plan.png"): PlanSrc {
  const d: PlanSrc = JSON.parse(JSON.stringify(src));
  const slab = d.slab ?? SLAB;
  const walls: Wall[] = [];
  for (const w of d.walls) {
    const cut = d.doors.filter((o) => overlapArea(o.rect, w.rect) > 0.5 * Math.max(1e-9, (o.rect[2] - o.rect[0]) * (o.rect[3] - o.rect[1])));
    if (!cut.length) { walls.push(w); continue; }
    const h = horiz(w.rect);
    const spans: [number, number][] = cut.map((o) => (h ? [o.rect[0], o.rect[2]] : [o.rect[1], o.rect[3]]) as [number, number]).sort((a, b) => a[0] - b[0]);
    let at = h ? w.rect[0] : w.rect[1];
    const end = h ? w.rect[2] : w.rect[3];
    const parts: [number, number][] = [];
    for (const [a, b] of spans) { if (a > at) parts.push([at, a]); at = Math.max(at, b); }
    if (end > at) parts.push([at, end]);
    parts.forEach(([a, b], i) => walls.push({ ...w, id: parts.length > 1 ? `${w.id}_${"abcdefghij"[i] ?? i}` : w.id, rect: h ? [a, w.rect[1], b, w.rect[3]] : [w.rect[0], a, w.rect[2], b] }));
  }
  d.walls = walls;
  d.headers = [...(d.headers ?? [])];
  const ids = allIds(d);
  for (const o of d.doors) {
    if (d.headers.some((hd) => sameRect(hd.rect, o.rect))) continue;
    const id = ids.has(`hd_${o.id}`) ? nextId(`hd_${o.id}_`, ids) : `hd_${o.id}`;
    ids.add(id);
    d.headers.push({ id, rect: [...o.rect], z0: o.head, z1: slab });
  }
  if (d.walls.length) d.origin = [Math.min(...d.walls.map((w) => w.rect[0])), Math.min(...d.walls.map((w) => w.rect[1]))];
  const round = (x: unknown): unknown => (typeof x === "number" ? r2(x) : Array.isArray(x) ? x.map(round) : x && typeof x === "object" ? Object.fromEntries(Object.entries(x).map(([k, v]) => [k, k === "px_per_m" ? v : round(v)])) : x);
  const out = round(d) as PlanSrc;
  return { $schema: "../schemas/plan_src.schema.json", ...out, format: "plan_src/1", image: src.image ?? image };
}

/* ------------------------------------------------------------------------------------------------ 3D preview */
/** A box from (x0, y0, z0) to (x1, y1, z1); for kind "leaf" (x0, y0) -> (x1, y1) is the leaf's line, 4 cm thick. */
export type Box = { kind: "wall" | "header" | "glass" | "leaf" | "floor" | "column" | "stair" | "furniture" | "sunshade"; x0: number; y0: number; x1: number; y1: number; z0: number; z1: number; room?: string };

/** Boxes in metres (x east, y south, z up) for the fast preview: walls with door and window openings cut out,
 *  headers and beams, glass, open door leaves, room floors. No roof (dollhouse). */
export function previewBoxes(src: PlanSrc): Box[] {
  const d = exportDoc(src);
  const k = d.px_per_m, [ox, oy] = d.origin, slab = d.slab ?? SLAB;
  const m = (r: Rect) => ({ x0: (r[0] - ox) / k, y0: (r[1] - oy) / k, x1: (r[2] - ox) / k, y1: (r[3] - oy) / k });
  const out: Box[] = [];
  for (const w of d.walls) {
    const z0 = w.z0 ?? 0, z1 = w.z1 ?? slab, h = horiz(w.rect);
    const ops = [
      ...d.windows.filter((o) => overlapArea(o.rect, w.rect) > 0).map((o) => ({ r: o.rect, lo: o.sill, hi: o.head })),
      ...d.doors.filter((o) => overlapArea(o.rect, w.rect) > 0).map((o) => ({ r: o.rect, lo: -99, hi: o.head })),
    ];
    const a0 = h ? w.rect[0] : w.rect[1], a1 = h ? w.rect[2] : w.rect[3];
    const cuts = new Set([a0, a1]);
    for (const o of ops) for (const v of h ? [o.r[0], o.r[2]] : [o.r[1], o.r[3]]) if (v > a0 && v < a1) cuts.add(v);
    const xs = [...cuts].sort((p, q) => p - q);
    for (let i = 0; i + 1 < xs.length; i++) {
      const s0 = xs[i], s1 = xs[i + 1], mid = (s0 + s1) / 2;
      const here = ops.filter((o) => (h ? o.r[0] <= mid && mid <= o.r[2] : o.r[1] <= mid && mid <= o.r[3]));
      let zs: [number, number][] = [[z0, z1]];
      for (const o of here) zs = zs.flatMap(([p, q]) => [[p, Math.min(q, o.lo)], [Math.max(p, o.hi), q]] as [number, number][]).filter(([p, q]) => q - p > 0.005);
      const r: Rect = h ? [s0, w.rect[1], s1, w.rect[3]] : [w.rect[0], s0, w.rect[2], s1];
      for (const [p, q] of zs) out.push({ kind: "wall", ...m(r), z0: p, z1: q });
    }
  }
  for (const hd of d.headers ?? []) out.push({ kind: "header", ...m(hd.rect), z0: hd.z0, z1: hd.z1 });
  for (const w of d.windows) {
    const b = m(w.rect), h = horiz(w.rect), c = h ? (b.y0 + b.y1) / 2 : (b.x0 + b.x1) / 2;
    out.push({ kind: "glass", ...(h ? { x0: b.x0, x1: b.x1, y0: c - 0.01, y1: c + 0.01 } : { y0: b.y0, y1: b.y1, x0: c - 0.01, x1: c + 0.01 }), z0: w.sill, z1: w.head });
  }
  for (const o of d.doors) {
    if (o.state !== "open") continue;
    const hx = (o.hinge[0] - ox) / k, hy = (o.hinge[1] - oy) / k, lx = (o.leaf_end[0] - ox) / k, ly = (o.leaf_end[1] - oy) / k;
    out.push({ kind: "leaf", x0: hx, y0: hy, x1: lx, y1: ly, z0: 0, z1: o.head });   // a segment, hinge -> open leaf end
  }
  for (const r of d.rooms) for (const q of r.rects) out.push({ kind: "floor", ...m(q), z0: -0.02, z1: 0, room: r.id });
  // what auto-trace read from the drawing: columns, stair treads, furniture blocks, sunshades (rough heights)
  for (const q of d.columns ?? []) out.push({ kind: "column", ...m(q), z0: 0, z1: slab });
  for (const st of d.stairs ?? []) for (const run of st.runs) {
    const b = m(run.rect), n = Math.max(1, Math.min(30, Math.round(run.treads || 1))), rise = n <= 6 ? 0.15 : 0.175;
    for (let i = 0; i < n; i++) {
      const a0 = i / n, a1 = (i + 1) / n, w = b.x1 - b.x0, h = b.y1 - b.y0;
      const t = run.from === "w" ? { x0: b.x0 + w * a0, x1: b.x0 + w * a1, y0: b.y0, y1: b.y1 }
        : run.from === "e" ? { x0: b.x1 - w * a1, x1: b.x1 - w * a0, y0: b.y0, y1: b.y1 }
        : run.from === "n" ? { x0: b.x0, x1: b.x1, y0: b.y0 + h * a0, y1: b.y0 + h * a1 }
        : { x0: b.x0, x1: b.x1, y0: b.y1 - h * a1, y1: b.y1 - h * a0 };
      out.push({ kind: "stair", ...t, z0: 0, z1: Math.min(slab - 0.2, rise * (i + 1)) });
    }
  }
  const H: Record<string, number> = { bed: 0.5, bedside: 0.5, wardrobe: 2.1, sofa: 0.8, coffee_table: 0.4, tv_unit: 0.45, mandir: 1.8, rug: 0.01,
    dining_table: 0.75, chair: 0.85, counter: 0.9, hob: 0.95, sink: 0.92, fridge: 1.8, squat_pan: 0.15, wc: 0.75, basin: 0.85, shelf: 1.8 };
  for (const f of d.furniture ?? []) out.push({ kind: "furniture", ...m(f.rect), z0: 0, z1: H[f.type] ?? 0.6 });
  for (const p of d.projections ?? []) out.push({ kind: "sunshade", ...m(p.rect), z0: 2.1, z1: 2.2 });
  return out;
}

/** A room's type when the owner has not picked one: keywords in its name (same list as tools/plan_src_json.py room_type). */
const TYPE_WORDS: [string, RoomType][] = [["bed", "bedroom"], ["living", "living"], ["hall", "living"], ["lounge", "living"], ["kitchen", "kitchen"],
  ["dining", "dining"], ["toilet", "toilet"], ["bath", "toilet"], ["wc", "toilet"], ["pooja", "pooja"], ["puja", "pooja"], ["wash", "wash"],
  ["utility", "wash"], ["lobby", "lobby"], ["passage", "lobby"], ["corridor", "lobby"], ["verandah", "verandah"], ["veranda", "verandah"],
  ["balcony", "verandah"], ["porch", "verandah"]];
export function inferRoomType(r: { name: string; type?: string }): RoomType {
  if (r.type && (ROOM_TYPES as readonly string[]).includes(r.type)) return r.type as RoomType;
  const n = r.name.toLowerCase();
  return TYPE_WORDS.find(([w]) => n.includes(w))?.[1] ?? "other";
}
