// Movable furniture (M5): which pieces may move, where a moved piece stands, and whether a drop is allowed.
// Pure geometry on plan.json, no three.js, so tools/audit_nav.mjs and the tests run it in Node.
//
// A layout is a list of { id, x, z, rotationY }: the centre of the piece's footprint in plan metres (three.js x and z are
// plan x and y) and its turn around the vertical axis in radians, relative to the designer's orientation.
//
// A drop is refused when the piece's footprint (the axis-aligned box of its turned w x d rectangle):
//   - leaves its own room, or touches a wall at body height, a column or a stair run,
//   - lies in a door's opening or in the quarter disc its leaf sweeps (tools/check_rules.py swing_hits),
//   - hides more than a quarter of a window's glass (check_rules window rule; solid pieces only),
//   - overlaps a fixed solid piece or another piece (designer overlaps, and chairs under tables, are allowed),
//   - or leaves a room unreachable from the main door with a 0.68 m wide path (tools/check_paths.py, ported below).

// keep equal to MOVABLE in tools/furnish.py (tools/test_furnish.py checks it); used when a bundle's plan.json predates the flag
export const MOVABLE_TYPES = ['bed', 'sofa', 'armchair', 'chair', 'coffee_table', 'side_table', 'dining_table', 'bedside', 'pouf', 'bench',
  'plant', 'floor_lamp', 'dresser', 'tv_unit', 'console', 'clothes_rack'];
export const CARRIED_TYPES = ['table_lamp', 'floor_lamp'];   // a lamp standing on a moved piece goes with it
const TUCK = { seat: ['chair', 'pouf', 'bench', 'armchair'], table: ['dining_table', 'coffee_table'] };
export const PATH_WIDTH = 0.68;
export const SNAP = { move: 0.05, turn: Math.PI / 12 };
const SWING_STEP = 0.05, ROOM_TOL = 0.06, BLOCK_FRAC = 0.25;

export function isMovable(f) {
  if (typeof f.movable === 'boolean') return f.movable;
  return MOVABLE_TYPES.includes(f.type) && (f.z0 || 0) === 0;
}

/** Offset (dx, dz) turned by `a` radians the way three.js turns an object about +y. */
export const turn = (dx, dz, a) => [dx * Math.cos(a) + dz * Math.sin(a), -dx * Math.sin(a) + dz * Math.cos(a)];
const overlap = (a, b, grow = 0) => a[0] < b[2] + grow && b[0] < a[2] + grow && a[1] < b[3] + grow && b[1] < a[3] + grow;
const solid = (f) => !!f.solid && (f.z0 || 0) < 2.0 && (f.z0 || 0) + (f.h || 0) > 0.05;
export const designRect = (f) => [f.x - f.w / 2, f.y - f.d / 2, f.x + f.w / 2, f.y + f.d / 2];

/** The axis-aligned footprint of item f standing at pose p ({x, z, rotationY}); the designer pose when p is missing. */
export function footprint(f, p) {
  if (!p) return designRect(f);
  const c = Math.abs(Math.cos(p.rotationY || 0)), s = Math.abs(Math.sin(p.rotationY || 0));
  const hw = (f.w * c + f.d * s) / 2, hd = (f.w * s + f.d * c) / 2;
  return [p.x - hw, p.z - hd, p.x + hw, p.z + hd];
}

/** check_rules.inside: every 5 cm sample of r lies in one of rects (with a tolerance for wall thickness). */
function inside(r, rects, tol = ROOM_TOL) {
  const nx = Math.max(1, Math.round((r[2] - r[0]) / 0.05)), ny = Math.max(1, Math.round((r[3] - r[1]) / 0.05));
  for (let i = 0; i <= nx; i++) for (let j = 0; j <= ny; j++) {
    const x = r[0] + ((r[2] - r[0]) * i) / nx, y = r[1] + ((r[3] - r[1]) * j) / ny;
    if (!rects.some((q) => q[0] - tol <= x && x <= q[2] + tol && q[1] - tol <= y && y <= q[3] + tol)) return false;
  }
  return true;
}

/** check_rules.swing_hits: does rect r overlap the quarter disc the door leaf sweeps between closed and open? */
export function swingHits(door, r) {
  const dr = door.rect, [hx, hy] = door.hinge;
  const horiz = dr[2] - dr[0] > dr[3] - dr[1];
  const [cx, cy] = horiz ? (Math.abs(hx - dr[2]) < Math.abs(hx - dr[0]) ? [-1, 0] : [1, 0]) : (Math.abs(hy - dr[3]) < Math.abs(hy - dr[1]) ? [0, -1] : [0, 1]);
  let ox = door.leaf_end[0] - hx, oy = door.leaf_end[1] - hy;
  const n = Math.hypot(ox, oy); ox /= n; oy /= n;
  const rad = door.width, sClosed = cx * oy - cy * ox;
  for (let x = r[0]; x <= r[2] + 1e-9; x += SWING_STEP) {
    for (let y = r[1]; y <= r[3] + 1e-9; y += SWING_STEP) {
      const px = x - hx, py = y - hy, d = Math.hypot(px, py);
      if (d > 0 && d <= rad && (cx * py - cy * px) * sClosed >= 0 && (ox * py - oy * px) * sClosed <= 0) return true;
    }
  }
  return false;
}

// ---------------------------------------------------------------- the 0.68 m path rule (tools/check_paths.py)
const CELL = 0.05;
let OX = -1.0, OY = -1.0, GW = Math.round(16.5 / CELL), GH = Math.round(14.5 / CELL), START = [9.1, 2.55];
/** The grid: this repo's house as check_paths.py; a SaaS plan (meta.entry) gets bounds from its walls, as check_paths.py. */
function setup(plan) {
  const e = plan.meta && plan.meta.entry;
  if (!e) { OX = -1.0; OY = -1.0; GW = Math.round(16.5 / CELL); GH = Math.round(14.5 / CELL); START = [9.1, 2.55]; return; }
  const xs = plan.walls.flatMap((w) => [w.rect[0], w.rect[2]]), ys = plan.walls.flatMap((w) => [w.rect[1], w.rect[3]]);
  OX = Math.min(...xs) - 1.0; OY = Math.min(...ys) - 1.0;
  GW = Math.floor((Math.max(...xs) - OX + 1.0) / CELL); GH = Math.floor((Math.max(...ys) - OY + 1.0) / CELL); START = e;
}
const px = (v, o) => (v - o) / CELL;

function fillRect(g, r) {
  const i0 = Math.max(0, Math.round(px(r[0], OX))), i1 = Math.min(GW - 1, Math.round(px(r[2], OX)));
  const j0 = Math.max(0, Math.round(px(r[1], OY))), j1 = Math.min(GH - 1, Math.round(px(r[3], OY)));
  for (let j = j0; j <= j1; j++) g.fill(1, j * GW + i0, j * GW + i1 + 1);
}
function line(g, s) {
  const x0 = px(s[0], OX), y0 = px(s[1], OY), x1 = px(s[2], OX), y1 = px(s[3], OY);
  const n = Math.max(1, Math.ceil(Math.hypot(x1 - x0, y1 - y0) * 2));
  for (let k = 0; k <= n; k++) {
    const i = Math.round(x0 + ((x1 - x0) * k) / n), j = Math.round(y0 + ((y1 - y0) * k) / n);
    if (i >= 0 && j >= 0 && i < GW && j < GH) g[j * GW + i] = 1;
  }
}
// 1-D squared distance transform (Felzenszwalb and Huttenlocher), used along rows then columns
function edt1(f, n, d, v, z) {
  let k = 0; v[0] = 0; z[0] = -Infinity; z[1] = Infinity;
  for (let q = 1; q < n; q++) {
    let s;
    for (;;) { const p = v[k]; s = (f[q] + q * q - (f[p] + p * p)) / (2 * q - 2 * p); if (s <= z[k]) k--; else break; }
    k++; v[k] = q; z[k] = s; z[k + 1] = Infinity;
  }
  k = 0;
  for (let q = 0; q < n; q++) { while (z[k + 1] < q) k++; const p = v[k]; d[q] = (q - p) * (q - p) + f[p]; }
}
/** Squared distance (in cells) from each cell to the nearest blocked cell. */
function sqDist(blocked) {
  const INF = 1e12, out = new Float64Array(GW * GH), n = Math.max(GW, GH);
  const f = new Float64Array(n), d = new Float64Array(n), v = new Int32Array(n), z = new Float64Array(n + 1);
  for (let i = 0; i < GW; i++) {
    for (let j = 0; j < GH; j++) f[j] = blocked[j * GW + i] ? 0 : INF;
    edt1(f, GH, d, v, z);
    for (let j = 0; j < GH; j++) out[j * GW + i] = d[j];
  }
  for (let j = 0; j < GH; j++) {
    for (let i = 0; i < GW; i++) f[i] = out[j * GW + i];
    edt1(f, GW, d, v, z);
    for (let i = 0; i < GW; i++) out[j * GW + i] = d[i];
  }
  return out;
}

/** Static part of the path grid: collision segments, walls at body height, stair runs and every solid piece that cannot move. */
function baseGrid(plan) {
  setup(plan);
  const g = new Uint8Array(GW * GH);
  for (const s of plan.collision.segments) line(g, s);   // walls, open door leaves, verandah columns (no furniture)
  for (const w of plan.walls) if (w.z0 <= 1.0 && w.z1 >= 0.5) fillRect(g, w.rect);
  for (const f of plan.furniture) if (solid(f) && !isMovable(f)) fillRect(g, designRect(f));
  for (const st of plan.stairs || []) for (const run of st.runs) {
    const r = run.rect.slice();
    if (run.id === 'upper') r[1] = st.headroom_block_from_y;
    fillRect(g, r);
  }
  return g;
}

/** check_paths.check(width) with the movable pieces at their layout poses: { roomId: reachable }. */
export function pathCheck(plan, poses, width = PATH_WIDTH, base = baseGrid(plan)) {
  setup(plan);
  const g = base.slice();
  for (const f of plan.furniture) if (solid(f) && isMovable(f)) fillRect(g, footprint(f, poses.get(f.id)));
  const d2 = sqDist(g), lim = (width / 2 / CELL) ** 2 - 1e-6;
  const free = (k) => d2[k] >= lim;
  const lab = new Int32Array(GW * GH);
  const start = Math.floor(px(START[1], OY)) * GW + Math.floor(px(START[0], OX));   // just inside the main door
  const res = {};
  if (free(start)) {
    const q = [start]; lab[start] = 1;
    while (q.length) {
      const k = q.pop(), i = k % GW, j = (k / GW) | 0;
      if (i > 0 && !lab[k - 1] && free(k - 1)) { lab[k - 1] = 1; q.push(k - 1); }
      if (i < GW - 1 && !lab[k + 1] && free(k + 1)) { lab[k + 1] = 1; q.push(k + 1); }
      if (j > 0 && !lab[k - GW] && free(k - GW)) { lab[k - GW] = 1; q.push(k - GW); }
      if (j < GH - 1 && !lab[k + GW] && free(k + GW)) { lab[k + GW] = 1; q.push(k + GW); }
    }
  }
  for (const room of plan.rooms) {
    const [vx, vy] = plan.views[room.id].pos;
    let ok = false;
    for (let j = Math.floor(px(vy - 0.4, OY)); j <= Math.floor(px(vy + 0.4, OY)) && !ok; j++) {
      for (let i = Math.floor(px(vx - 0.4, OX)); i <= Math.floor(px(vx + 0.4, OX)); i++) if (lab[j * GW + i]) { ok = true; break; }
    }
    res[room.id] = ok;
  }
  return res;
}

// ---------------------------------------------------------------- layouts
/** Lamps that stand on a movable piece and go with it: { pieceId: [items] }. */
export function carriedBy(plan) {
  const out = {};
  for (const p of plan.furniture) {
    if (!isMovable(p)) continue;
    const r = designRect(p), top = (p.z0 || 0) + p.h;
    const kids = plan.furniture.filter((f) => f !== p && !isMovable(f) && CARRIED_TYPES.includes(f.type) && (f.z0 || 0) > 0
      && Math.abs((f.z0 || 0) - top) < 0.12 && f.x > r[0] && f.x < r[2] && f.y > r[1] && f.y < r[3]);
    if (kids.length) out[p.id] = kids;
  }
  return out;
}

/** Keep only entries that name a movable piece of this plan and carry finite numbers inside the plot. */
export function cleanLayout(plan, items) {
  const byId = new Map(plan.furniture.map((f) => [f.id, f]));
  const P = plan.site ? plan.site.plot : plan.floor_slabs[0], out = new Map();
  for (const it of Array.isArray(items) ? items : []) {
    const f = it && byId.get(it.id);
    if (!f || !isMovable(f) || ![it.x, it.z, it.rotationY].every(Number.isFinite)) continue;
    if (it.x < P[0] || it.x > P[2] || it.z < P[1] || it.z > P[3]) continue;
    out.set(f.id, { x: it.x, z: it.z, rotationY: Math.atan2(Math.sin(it.rotationY), Math.cos(it.rotationY)) });
  }
  return out;
}

export class LayoutRules {
  constructor(plan) {
    this.plan = plan;
    this.byId = new Map(plan.furniture.map((f) => [f.id, f]));
    this.rooms = Object.fromEntries(plan.rooms.map((r) => [r.id, r.rects]));
    this.walls = plan.walls.filter((w) => w.z0 <= 1.0 && w.z1 >= 0.5).map((w) => w.rect).concat(plan.columns || []);
    // the stair runs where they block a person (the low end of the upper flight is open below: the dining table stands there)
    this.stairs = (plan.stairs || []).flatMap((st) => st.runs.map((r) => (r.id === 'upper' ? [r.rect[0], st.headroom_block_from_y, r.rect[2], r.rect[3]] : r.rect)));
    this.base = baseGrid(plan);
    // pairs that already overlap in the designer layout stay allowed (chairs drawn close together)
    this.allowed = new Set();
    const sol = plan.furniture.filter(solid);
    for (let i = 0; i < sol.length; i++) for (let j = i + 1; j < sol.length; j++) {
      if (overlap(designRect(sol[i]), designRect(sol[j]))) { this.allowed.add(`${sol[i].id}|${sol[j].id}`); this.allowed.add(`${sol[j].id}|${sol[i].id}`); }
    }
  }

  pairOk(a, b) {
    if (this.allowed.has(`${a.id}|${b.id}`)) return true;
    const tuck = (s, t) => TUCK.seat.includes(s.type) && TUCK.table.includes(t.type);
    return tuck(a, b) || tuck(b, a);
  }

  /** Can piece `id` stand at pose p, with the other pieces at `poses` (Map id -> pose)? { ok, reason }
   *  opts.path = false skips the 0.68 m path rule (the cheap checks, used for live feedback while dragging) */
  check(id, p, poses, opts = {}) {
    const f = this.byId.get(id);
    if (!f || !isMovable(f)) return { ok: false, reason: 'This piece is fixed' };
    const r = footprint(f, p), name = f.type.replace(/_/g, ' ');
    for (const d of this.plan.doors) {
      if (overlap(r, d.rect) || (d.hinge && swingHits(d, r))) return { ok: false, reason: `The ${name} would block a door` };
    }
    if (this.rooms[f.room] && !inside(r, this.rooms[f.room])) return { ok: false, reason: `The ${name} must stay in its room` };
    if (this.walls.some((w) => overlap(r, w, -0.005))) return { ok: false, reason: `The ${name} would go into a wall` };
    if (this.stairs.some((s) => overlap(r, s, -ROOM_TOL))) return { ok: false, reason: `The ${name} would block the stair` };
    if (solid(f)) {
      for (const w of this.plan.windows) {
        const q = w.rect, horiz = q[2] - q[0] > q[3] - q[1];
        const zone = horiz ? [q[0], q[1] - 0.25, q[2], q[3] + 0.25] : [q[0] - 0.25, q[1], q[2] + 0.25, q[3]];
        const covers = Math.min((f.z0 || 0) + f.h, w.head) - Math.max(f.z0 || 0, w.sill);
        if (f.type !== 'plant' && covers > BLOCK_FRAC * (w.head - w.sill) && overlap(r, zone)) return { ok: false, reason: `The ${name} would block a window` };
      }
    }
    for (const g of this.plan.furniture) {
      if (g === f || !(solid(g) || isMovable(g)) || !(solid(f) || isMovable(f))) continue;
      if (!isMovable(g) && !solid(g)) continue;
      if (overlap(r, footprint(g, poses.get(g.id)), -0.005) && !this.pairOk(f, g)) {
        return { ok: false, reason: `The ${name} would hit the ${g.type.replace(/_/g, ' ')}` };
      }
    }
    if (solid(f) && opts.path !== false) {
      const next = new Map(poses); next.set(id, p);
      const res = pathCheck(this.plan, next, PATH_WIDTH, this.base);
      const cut = Object.keys(res).filter((k) => !res[k]);
      if (cut.length) {
        const rn = this.plan.rooms.find((x) => x.id === cut[0]);
        return { ok: false, reason: `The ${name} would leave less than ${PATH_WIDTH} m to walk to the ${rn ? rn.name.toLowerCase() : cut[0]}` };
      }
    }
    return { ok: true, reason: '' };
  }

  /** plan with the moved pieces (and the lamps they carry) at their poses, for the walker's collision and paths */
  planWith(poses) {
    const carried = carriedBy(this.plan), move = new Map();
    for (const [id, p] of poses) {
      const f = this.byId.get(id); if (!f) continue;
      move.set(id, { f, p });
      for (const k of carried[id] || []) {
        const [ox, oz] = turn(k.x - f.x, k.y - f.y, p.rotationY);
        move.set(k.id, { f: k, p: { x: p.x + ox, z: p.z + oz, rotationY: p.rotationY } });
      }
    }
    const furniture = this.plan.furniture.map((f) => {
      const m = move.get(f.id); if (!m) return f;
      const r = footprint(f, m.p);
      return { ...f, x: (r[0] + r[2]) / 2, y: (r[1] + r[3]) / 2, w: r[2] - r[0], d: r[3] - r[1] };
    });
    return { ...this.plan, furniture };
  }
}
