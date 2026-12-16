// Collision and navigation, all driven by plan.json.
// Coordinates: plan x (east) and y (south) in metres; the viewer maps them to three.js x and z.
// The walker is an invisible circle. Two levels share the same x/y plane:
//   'g' ground: the house, verandah and plot, wall segments and furniture boxes; height 0 indoors, -0.6 on the plot.
//   'b' basement: the hall, its stair, the vehicle ramp and the road, a union of walkable rects; height from the stair and ramp.
// The only ways between them are the basement stair's top door (D2, a portal) and, for walking on the road, the ramp.
// A SaaS house whose stair can be climbed (plan.stairs[i].climb, tools/upper_floor.py) has a third level:
//   'u' the roof terrace at plan.upper.z, with the stair head, reached by the climbable stair; the walker is on 'g' with
//       onStair = true while on the treads (height from the tread under the walker) and switches to 'u' at the stair head's door.

const clamp01 = (v) => Math.min(1, Math.max(0, v));
const inR = (x, y, r, pad = 0) => x >= r[0] - pad && x <= r[2] + pad && y >= r[1] - pad && y <= r[3] + pad;
const rectSegs = (r) => [[r[0], r[1], r[2], r[1]], [r[2], r[1], r[2], r[3]], [r[2], r[3], r[0], r[3]], [r[0], r[3], r[0], r[1]]];

// point in a polygon (even-odd), distance from a point to a polygon's edges
const inPoly = (poly, x, y) => {
  let c = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const a = poly[i], b = poly[j];
    if ((a[1] > y) !== (b[1] > y) && x < ((b[0] - a[0]) * (y - a[1])) / (b[1] - a[1]) + a[0]) c = !c;
  }
  return c;
};
const distPoly = (poly, x, y) => {
  let d = Infinity;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const a = poly[i], b = poly[j], dx = b[0] - a[0], dy = b[1] - a[1], l2 = dx * dx + dy * dy;
    const t = l2 ? Math.min(1, Math.max(0, ((x - a[0]) * dx + (y - a[1]) * dy) / l2)) : 0;
    d = Math.min(d, Math.hypot(x - a[0] - dx * t, y - a[1] - dy * t));
  }
  return d;
};
// block every cell within pad of a segment
function stampSegs(G, segs, pad) {
  const { ox, oy, cell: c } = G;
  for (const s of segs) {
    const x0 = Math.floor((Math.min(s[0], s[2]) - pad - ox) / c), x1 = Math.ceil((Math.max(s[0], s[2]) + pad - ox) / c);
    const y0 = Math.floor((Math.min(s[1], s[3]) - pad - oy) / c), y1 = Math.ceil((Math.max(s[1], s[3]) + pad - oy) / c);
    const dx = s[2] - s[0], dy = s[3] - s[1], len2 = dx * dx + dy * dy;
    for (let j = Math.max(0, y0); j <= Math.min(G.gh - 1, y1); j++) {
      for (let i = Math.max(0, x0); i <= Math.min(G.gw - 1, x1); i++) {
        const px = ox + (i + 0.5) * c, py = oy + (j + 0.5) * c;
        let t = len2 > 0 ? ((px - s[0]) * dx + (py - s[1]) * dy) / len2 : 0;
        t = t < 0 ? 0 : t > 1 ? 1 : t;
        const ex = px - (s[0] + dx * t), ey = py - (s[1] + dy * t);
        if (ex * ex + ey * ey < pad * pad) G.blocked[j * G.gw + i] = 1;
      }
    }
  }
}

// ---------------------------------------------------------------- grid + A*
class Grid {
  constructor(ox, oy, w, h, cell = 0.1) { Object.assign(this, { ox, oy, gw: w, gh: h, cell }); this.blocked = new Uint8Array(w * h); }
  cellOf(x, y) { return Math.floor((y - this.oy) / this.cell) * this.gw + Math.floor((x - this.ox) / this.cell); }
  cellPos(k) { return [this.ox + ((k % this.gw) + 0.5) * this.cell, this.oy + (((k / this.gw) | 0) + 0.5) * this.cell]; }
  free(x, y) {
    const i = Math.floor((x - this.ox) / this.cell), j = Math.floor((y - this.oy) / this.cell);
    return i >= 0 && j >= 0 && i < this.gw && j < this.gh && !this.blocked[j * this.gw + i];
  }
  // keep only the cells connected to (x, y)
  keepConnected(x, y) {
    const { gw: w, gh: h, blocked } = this;
    const seen = new Uint8Array(w * h), start = this.cellOf(x, y), q = [start];
    seen[start] = 1;
    while (q.length) {
      const k = q.pop(), i = k % w, j = (k / w) | 0;
      for (const [di, dj] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
        const a = i + di, b = j + dj;
        if (a < 0 || b < 0 || a >= w || b >= h) continue;
        const n = b * w + a;
        if (!seen[n] && !blocked[n]) { seen[n] = 1; q.push(n); }
      }
    }
    for (let k = 0; k < w * h; k++) if (!seen[k]) blocked[k] = 1;
  }
  nearestFree(x, y, maxR = 1.5) {
    if (this.free(x, y)) return [x, y];
    const n = Math.ceil(maxR / this.cell);
    let best = null, bd = Infinity;
    const ci = Math.floor((x - this.ox) / this.cell), cj = Math.floor((y - this.oy) / this.cell);
    for (let dj = -n; dj <= n; dj++) for (let di = -n; di <= n; di++) {
      const i = ci + di, j = cj + dj;
      if (i < 0 || j < 0 || i >= this.gw || j >= this.gh || this.blocked[j * this.gw + i]) continue;
      const d = di * di + dj * dj;
      if (d < bd) { bd = d; best = j * this.gw + i; }
    }
    return best === null ? null : this.cellPos(best);
  }
  los(a, b) {
    const d = Math.hypot(b[0] - a[0], b[1] - a[1]), n = Math.ceil(d / 0.05);
    for (let i = 0; i <= n; i++) {
      const t = n ? i / n : 0;
      if (!this.free(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)) return false;
    }
    return true;
  }
  // A* on the grid, then straighten with line-of-sight checks
  path(from, to) {
    const a = this.nearestFree(from[0], from[1]), b = this.nearestFree(to[0], to[1]);
    if (!a || !b) return null;
    if (this.los(a, b)) return [b];
    const w = this.gw, h = this.gh, S = this.cellOf(a[0], a[1]), G = this.cellOf(b[0], b[1]);
    const g = new Float64Array(w * h).fill(Infinity), came = new Int32Array(w * h).fill(-1);
    const heap = [[0, S]]; g[S] = 0;                                  // binary min-heap on f
    const push = (it) => { let i = heap.push(it) - 1; while (i > 0) { const p = (i - 1) >> 1; if (heap[p][0] <= heap[i][0]) break; [heap[p], heap[i]] = [heap[i], heap[p]]; i = p; } };
    const pop = () => {
      const top = heap[0], last = heap.pop();
      if (heap.length) {
        heap[0] = last;
        let i = 0;
        for (;;) { let m = i; const l = 2 * i + 1, r = l + 1; if (l < heap.length && heap[l][0] < heap[m][0]) m = l; if (r < heap.length && heap[r][0] < heap[m][0]) m = r; if (m === i) break; [heap[m], heap[i]] = [heap[i], heap[m]]; i = m; }
      }
      return top;
    };
    const gi = G % w, gj = (G / w) | 0;
    const dirs = [[1, 0, 1], [-1, 0, 1], [0, 1, 1], [0, -1, 1], [1, 1, 1.414], [1, -1, 1.414], [-1, 1, 1.414], [-1, -1, 1.414]];
    let found = false;
    while (heap.length) {
      const [, cur] = pop();
      if (cur === G) { found = true; break; }
      const i = cur % w, j = (cur / w) | 0;
      for (const [di, dj, cost] of dirs) {
        const x = i + di, y = j + dj;
        if (x < 0 || y < 0 || x >= w || y >= h) continue;
        const n = y * w + x;
        if (this.blocked[n]) continue;
        if (di && dj && (this.blocked[j * w + x] || this.blocked[y * w + i])) continue;
        const ng = g[cur] + cost;
        if (ng < g[n]) { g[n] = ng; came[n] = cur; push([ng + Math.hypot(x - gi, y - gj), n]); }
      }
    }
    if (!found) return null;
    const cells = [];
    for (let k = G; k !== -1; k = came[k]) cells.push(this.cellPos(k));
    cells.reverse();
    const out = [];
    let i = 0;
    while (i < cells.length - 1) {
      let j = cells.length - 1;
      while (j > i + 1 && !this.los(cells[i], cells[j])) j--;
      out.push(cells[j]);
      i = j;
    }
    out[out.length - 1] = b;
    return out;
  }
}

export class Nav {
  constructor(plan) {
    this.plan = plan;
    this.R = plan.meta.radius;
    this.cl = (plan.stairs || []).map((st) => st.climb).find(Boolean) || null;      // a stair that can be climbed (tools/upper_floor.py)
    this.up = this.cl && plan.upper ? plan.upper : null;
    this.buildGround();
    if (plan.basement) this.buildBasement();                  // a SaaS house (tools/generic_plan.py) has one level (and a terrace) only
    if (this.cl && this.up) this.buildClimb();
  }

  inRect(x, y, r, pad = 0) { return inR(x, y, r, pad); }
  onStairArea(x, y) {
    if (this.cl) return inR(x, y, this.cl.box);
    const s = this.st; return !!s && (inR(x, y, s.lo) || inR(x, y, s.la) || inR(x, y, s.up));
  }

  // ---------------------------------------------------------------- ground level
  buildGround() {
    if (!this.plan.basement) { this.buildGroundGeneric(); return; }
    const plan = this.plan;
    const segs = plan.collision.segments.map((s) => s.slice());
    // the collision list closes the top of the verandah steps; the viewer walks down them
    const vs = plan.verandah.steps.rect, gate = [vs[0], vs[1] - 0.25, vs[0], vs[3] + 0.05];
    this.steps = vs;
    const same = (s) => s.every((v, i) => Math.abs(v - gate[i]) < 1e-3);
    for (let i = segs.length - 1; i >= 0; i--) if (same(segs[i])) segs.splice(i, 1);
    segs.push([vs[0], vs[1], vs[2], vs[1]], [vs[0], vs[3], vs[2], vs[3]]);   // the steps have no side exits (they would drop 0.6 m)
    for (const f of plan.furniture) {
      if (!f.solid) continue;
      segs.push(...rectSegs([f.x - f.w / 2, f.y - f.d / 2, f.x + f.w / 2, f.y + f.d / 2]));
    }
    // stair: solid when you are on the floor, a walled ramp when you are on it
    const st = plan.stairs[0];
    const [lo, la, up] = st.runs;
    this.st = { lo: lo.rect, la: la.rect, up: up.rect, h: [lo.h0, lo.h1, la.h1, up.h1], block: st.headroom_block_from_y };
    const L = lo.rect, A = la.rect, U = up.rect;
    segs.push([L[0], L[1], L[2], L[1]], [L[0], L[3], L[2], L[3]]);            // lower flight: north + south sides, east end open
    segs.push(...rectSegs(A));
    segs.push(...rectSegs([U[0], st.headroom_block_from_y, U[2], U[3]]));     // low headroom under the upper flight
    // site: the plot walls, the entrance pit, the basement stair block beside the house, parked car, planters
    const site = plan.site, b = plan.basement;
    const P = site.plot, X0 = P[0] + site.wall_side, X1 = P[2] - site.wall_side, Y0 = P[1] + site.wall_road, Y1 = P[3] - site.wall_side;
    this.plot = [X0, Y0, X1, Y1];
    const ob = b.walls.find((w) => w.id === 'b_w').rect, oe = b.walls.find((w) => w.id === 'bs_e').rect, bn = b.walls.find((w) => w.id === 'bs_n').rect;
    this.stairBlock = [ob[0], bn[1], oe[2], 0.0];
    const hall = b.rooms[0].rects[0], op = b.opening.rect;
    this.pit = [op[0] - 0.23, b.ramp.rect[1] - 0.23, b.walls.find((w) => w.id === 'b_e').rect[2], 0.0];
    segs.push(...rectSegs(this.plot), ...rectSegs(this.stairBlock), ...rectSegs(this.pit));
    for (const r of site.solids) segs.push(...rectSegs(r));
    this.ground = segs;
    const top = U[1] + 0.2;
    this.stair = [
      [L[2], L[1], U[2], L[1]], [U[2], L[1], U[2], top], [U[2], top, U[0], top],
      [U[0], top, U[0], A[3]], [U[0], A[3], L[2], A[3]],
    ];
    this.entryX = L[2];
    this.center = { c1: [L[2] + 0.45, (L[1] + L[3]) / 2], c2: [(A[0] + A[2]) / 2, (A[1] + A[3]) / 2], c3: [(U[0] + U[2]) / 2, U[1] + 0.55] };
    // portal to the basement stair: door D2 on the living room's north wall
    const d2 = plan.doors.find((d) => d.id === 'd_north').rect;
    this.d2 = d2;
    this.portalX = [d2[0] + 0.05, d2[2] - 0.05];
    // the walker centre cannot get closer than R to the stair block's south edge (y = 0), so the switch lines sit just beyond that
    this.gTrig = this.R + 0.06; this.gEnter = this.R + 0.16;          // ground: switch to the basement when y < gTrig; arrive at gEnter
    this.hallRect = hall;
    // path-finding grid over the house and plot
    const c = 0.1, ox = X0 - 0.25, oy = Y0 - 0.25;
    const G = (this.G = new Grid(ox, oy, Math.ceil((X1 - X0 + 0.5) / c), Math.ceil((Y1 - Y0 + 0.5) / c), c));
    const pad = this.R + 0.02;
    for (const s of this.ground) {
      const x0 = Math.floor((Math.min(s[0], s[2]) - pad - ox) / c), x1 = Math.ceil((Math.max(s[0], s[2]) + pad - ox) / c);
      const y0 = Math.floor((Math.min(s[1], s[3]) - pad - oy) / c), y1 = Math.ceil((Math.max(s[1], s[3]) + pad - oy) / c);
      const dx = s[2] - s[0], dy = s[3] - s[1], len2 = dx * dx + dy * dy;
      for (let j = Math.max(0, y0); j <= Math.min(G.gh - 1, y1); j++) {
        for (let i = Math.max(0, x0); i <= Math.min(G.gw - 1, x1); i++) {
          const px = ox + (i + 0.5) * c, py = oy + (j + 0.5) * c;
          let t = len2 > 0 ? ((px - s[0]) * dx + (py - s[1]) * dy) / len2 : 0;
          t = t < 0 ? 0 : t > 1 ? 1 : t;
          const ex = px - (s[0] + dx * t), ey = py - (s[1] + dy * t);
          if (ex * ex + ey * ey < pad * pad) G.blocked[j * G.gw + i] = 1;
        }
      }
    }
    for (let j = 0; j < G.gh; j++) for (let i = 0; i < G.gw; i++) {                    // outside the plot, the pit, the stair block and the stair footprint are not ground
      const px = ox + (i + 0.5) * c, py = oy + (j + 0.5) * c, s = this.st, k = j * G.gw + i;
      if (!inR(px, py, this.plot) || inR(px, py, this.pit) || inR(px, py, this.stairBlock)) G.blocked[k] = 1;
      if (inR(px, py, s.lo) || inR(px, py, s.la) || (inR(px, py, s.up) && py > s.block)) G.blocked[k] = 1;
    }
    G.keepConnected(8.0, 3.2);                                                         // keep only what connects to the living room
  }

  // a single-floor SaaS house: walls, door leaves and solid furniture; walkable only inside the house (outside is 0.45 m or
  // more below the floor, with no steps), connected to the entry. No stair, basement, verandah or plot.
  buildGroundGeneric() {
    const plan = this.plan, segs = plan.collision.segments.map((s) => s.slice());
    for (const f of plan.furniture) if (f.solid) segs.push(...rectSegs([f.x - f.w / 2, f.y - f.d / 2, f.x + f.w / 2, f.y + f.d / 2]));
    const H = plan.floor_slabs[0];
    segs.push(...rectSegs(H));                                  // outside doors close at the slab edge: no stepping off the plinth
    this.ground = segs;
    this.st = null; this.stair = []; this.steps = null;
    this.plot = H;
    const c = 0.05, ox = H[0] - 0.25, oy = H[1] - 0.25;          // 5 cm: a 0.7 m gap between a door leaf and a table stays passable
    const G = (this.G = new Grid(ox, oy, Math.ceil((H[2] - H[0] + 0.5) / c), Math.ceil((H[3] - H[1] + 0.5) / c), c));
    const pad = this.R + 0.02;
    for (const s of segs) {
      const x0 = Math.floor((Math.min(s[0], s[2]) - pad - ox) / c), x1 = Math.ceil((Math.max(s[0], s[2]) + pad - ox) / c);
      const y0 = Math.floor((Math.min(s[1], s[3]) - pad - oy) / c), y1 = Math.ceil((Math.max(s[1], s[3]) + pad - oy) / c);
      const dx = s[2] - s[0], dy = s[3] - s[1], len2 = dx * dx + dy * dy;
      for (let j = Math.max(0, y0); j <= Math.min(G.gh - 1, y1); j++) {
        for (let i = Math.max(0, x0); i <= Math.min(G.gw - 1, x1); i++) {
          const px = ox + (i + 0.5) * c, py = oy + (j + 0.5) * c;
          let t = len2 > 0 ? ((px - s[0]) * dx + (py - s[1]) * dy) / len2 : 0;
          t = t < 0 ? 0 : t > 1 ? 1 : t;
          const ex = px - (s[0] + dx * t), ey = py - (s[1] + dy * t);
          if (ex * ex + ey * ey < pad * pad) G.blocked[j * G.gw + i] = 1;
        }
      }
    }
    for (let j = 0; j < G.gh; j++) for (let i = 0; i < G.gw; i++) {
      const px = ox + (i + 0.5) * c, py = oy + (j + 0.5) * c;
      // indoors: a room, a door, or a strip between two rooms no wider than a wall (a wall the trace left out: Nav.move lets you
      // through there, so tap-to-walk and the room buttons must too); never off the slab
      if (!inR(px, py, H) || (!this.indoor(px, py, 0.36) && !plan.doors.some((d) => inR(px, py, d.rect, 0.05)))) G.blocked[j * G.gw + i] = 1;
      if (this.cl && inR(px, py, this.cl.box)) G.blocked[j * G.gw + i] = 1;       // the treads are walked with onStair, not as ground
    }
    const e = plan.meta.entry || Object.values(plan.views)[0].pos, s0 = G.nearestFree(e[0], e[1], 2.0) || e;
    G.keepConnected(s0[0], s0[1]);
  }

  // ---------------------------------------------------------------- roof terrace and the climbable stair
  buildClimb() {
    const cl = this.cl, up = this.up, c = 0.05;
    const ex = cl.exit_line, d = cl.exit_dir, len = Math.hypot(d[0], d[1]) || 1;
    this.cx = { n: [d[0] / len, d[1] / len], e0: ex[0], ev: [ex[1][0] - ex[0][0], ex[1][1] - ex[0][1]] };
    this.cx.elen = Math.hypot(...this.cx.ev);
    this.stairSegs = [...cl.sides, ...(cl.layout === 'u' ? cl.far : []), ...(cl.well_segs || [])];
    this.upperSegs = up.collision.segments;
    const sl = this.plan.roof_slabs;
    const x0 = Math.min(...sl.map((q) => q[0])), y0 = Math.min(...sl.map((q) => q[1])), x1 = Math.max(...sl.map((q) => q[2])), y1 = Math.max(...sl.map((q) => q[3]));
    const ox = x0 - 0.25, oy = y0 - 0.25;
    const U = (this.U = new Grid(ox, oy, Math.ceil((x1 - x0 + 0.5) / c), Math.ceil((y1 - y0 + 0.5) / c), c));
    stampSegs(U, this.upperSegs, this.R + 0.02);
    for (let j = 0; j < U.gh; j++) for (let i = 0; i < U.gw; i++) {
      const px = ox + (i + 0.5) * c, py = oy + (j + 0.5) * c;
      if (!sl.some((q) => inR(px, py, q)) || inR(px, py, up.head.outer)) U.blocked[j * U.gw + i] = 1;
    }
    const f = U.nearestFree(cl.X[0], cl.X[1], 1.0);
    if (f) U.keepConnected(f[0], f[1]);
  }
  // the tread under a point (or the nearest tread when the point sits on a seam)
  climbZ(x, y) {
    let best = null, bd = Infinity;
    for (const t of this.cl.treads) {
      if (inPoly(t.poly, x, y)) return t.z;
      const dd = distPoly(t.poly, x, y);
      if (dd < bd) { bd = dd; best = t.z; }
    }
    return best === null ? 0 : best;
  }
  // signed distance past the stair head's door, outwards (negative inside the stair), and whether the point is in the doorway's width
  outS(x, y) { const c = this.cx; return (x - c.e0[0]) * c.n[0] + (y - c.e0[1]) * c.n[1]; }
  inDoorway(x, y, pad = 0.05) {
    const c = this.cx, t = ((x - c.e0[0]) * c.ev[0] + (y - c.e0[1]) * c.ev[1]) / (c.elen * c.elen);
    return t >= -pad / c.elen && t <= 1 + pad / c.elen;
  }
  // movement with the stair: ground, treads (onStair) and the terrace
  moveClimb(state, dx, dy) {
    const cl = this.cl, steps = Math.max(1, Math.ceil(Math.hypot(dx, dy) / 0.08));
    for (let i = 0; i < steps; i++) {
      const p = { x: state.x + dx / steps, y: state.y + dy / steps };
      this.resolve(p, state.level === 'u' ? this.upperSegs : state.onStair ? this.stairSegs : this.ground);
      state.x = p.x; state.y = p.y;
      if (state.level === 'u') {
        if (this.outS(p.x, p.y) < -0.02 && this.inDoorway(p.x, p.y) && inR(p.x, p.y, cl.box)) { state.level = 'g'; state.onStair = true; }      // down the stair (through the stair head's doorway, into the box)
      } else if (state.onStair) {
        if (!inR(p.x, p.y, cl.box)) {
          if (this.outS(p.x, p.y) > 0 && this.inDoorway(p.x, p.y)) { state.level = 'u'; state.onStair = false; }       // out at the top
          else state.onStair = false;                                                                                    // off the foot
        }
      } else if (inR(p.x, p.y, cl.box) && cl.treads.some((t) => inPoly(t.poly, p.x, p.y))) state.onStair = true;       // onto the first tread
    }
    return state;
  }
  // route across the stair: this.path on each level plus the stair's walk line
  routeClimb(state, target) {
    const cl = this.cl, lvl = state.level || 'g', tl = target.level || 'g';
    const walk = cl.walk.map((w) => [w[0], w[1]]);
    const nearIdx = (x, y) => { let bi = 0, bd = Infinity; walk.forEach((w, k) => { const dd = Math.hypot(w[0] - x, w[1] - y); if (dd < bd) { bd = dd; bi = k; } }); return bi; };
    const here = [state.x, state.y], goal = [target.x, target.y];
    const tIdx = target.stair ? nearIdx(goal[0], goal[1]) : tl === 'u' ? walk.length - 1 : 0;
    const up = (a, b) => (a <= b ? walk.slice(a, b + 1) : walk.slice(b, a + 1).reverse());
    if (lvl === 'g' && !state.onStair && tl === 'g' && !target.stair) return this.path(here, goal, 'g');
    if (lvl === 'u' && tl === 'u') return this.path(here, goal, 'u');
    let out = [], idx;
    if (lvl === 'g' && !state.onStair) {                                          // walk to the foot, then up
      const a = this.path(here, cl.E, 'g'); if (!a) return null;
      out = a.slice(); idx = 0;
    } else if (lvl === 'g') idx = nearIdx(here[0], here[1]);                     // already on the treads
    else {                                                                        // on the terrace: to the door, then down
      const a = this.path(here, cl.X, 'u'); if (!a) return null;
      out = a.slice(); out.push([cl.X[0], cl.X[1]]); idx = walk.length - 1;
    }
    const towards = tl === 'u' && !target.stair ? walk.length - 1 : tIdx;
    out = out.concat(up(idx, towards));
    if (tl === 'u' && !target.stair) {                                            // out at the top, then across the terrace
      out.push([cl.X[0], cl.X[1]]);
      const b = this.path([cl.X[0], cl.X[1]], goal, 'u'); if (!b) return null;
      return out.concat(b);
    }
    if (!target.stair) {                                                          // off the foot, then to the goal
      out.push([cl.E[0], cl.E[1]]);
      const b = this.path([cl.E[0], cl.E[1]], goal, 'g'); if (!b) return null;
      return out.concat(b);
    }
    return out;
  }

  // ---------------------------------------------------------------- basement level
  buildBasement() {
    const b = this.plan.basement, R = this.R;
    this.Rb = R * 0.9;                                                                 // edge clearance when testing walkable rects
    const runs = Object.fromEntries(b.stair.runs.map((r) => [r.id, r]));
    this.bs = { south: runs.south, landing: runs.landing, flight: runs.flight, plat: b.stair.platform, platZ: b.stair.platform_z, fz: b.floor_z };
    const hall = b.rooms[0].rects[0], op = b.opening.rect, ramp = b.ramp.rect, road = this.plan.site.plot;
    this.ramp = ramp; this.hall = hall;
    this.road = [road[0], ramp[1] - 3.55, road[2] + 5, ramp[1]];                          // walkable strip of road in front of the plot
    this.bwalk = [hall, runs.south.rect, runs.landing.rect, runs.flight.rect, b.stair.platform, op, ramp, this.road];
    this.bsolid = [];
    for (const c of b.columns) this.bsolid.push(c);
    const sr = runs.south.rect;
    this.bsolid.push([sr[2] - 0.04, sr[1], sr[2] + 0.02, sr[3]]);                         // the balustrade on the open side of the three hall treads
    for (const f of b.furniture || []) if (f.solid) this.bsolid.push([f.x - f.w / 2, f.y - f.d / 2, f.x + f.w / 2, f.y + f.d / 2]);
    const c = 0.1, ox = this.road[0] - 0.2, oy = this.road[1] - 0.2;
    const B = (this.B = new Grid(ox, oy, Math.ceil((this.road[2] - this.road[0] + 0.4) / c), Math.ceil((hall[3] - oy + 0.2) / c), c));
    for (let j = 0; j < B.gh; j++) for (let i = 0; i < B.gw; i++) {
      const px = ox + (i + 0.5) * c, py = oy + (j + 0.5) * c;
      if (!this.canStand(px, py, 0.1)) B.blocked[j * B.gw + i] = 1;     // paths keep 10 cm more clearance than the physics needs, so cut corners stay standable
    }
    B.keepConnected((hall[0] + hall[2]) / 2, (hall[1] + hall[3]) / 2);
    this.bTrig = -(this.Rb + 0.03); this.bEnter = -(this.Rb + 0.07);                   // platform: switch to the ground floor when y > bTrig; arrive at bEnter
  }

  inWalk(x, y) { for (const r of this.bwalk) if (inR(x, y, r)) return true; return false; }
  // can a walker with this centre stand here (basement)? wall clearance by sampling a ring, obstacles by exact circle-rect distance
  canStand(x, y, extra = 0) {
    const r = this.Rb + extra;
    if (!this.inWalk(x, y)) return false;
    for (let k = 0; k < 16; k++) { const a = (k / 16) * Math.PI * 2; if (!this.inWalk(x + Math.cos(a) * r, y + Math.sin(a) * r)) return false; }
    for (const s of this.bsolid) {
      const dx = Math.max(s[0] - x, 0, x - s[2]), dy = Math.max(s[1] - y, 0, y - s[3]);
      if (dx * dx + dy * dy < (this.R + extra) * (this.R + extra)) return false;
    }
    return true;
  }

  // ---------------------------------------------------------------- heights
  // floor height under the walker, metres above the ground floor (negative below it)
  height(x, y, state) {
    const level = state.level || 'g';
    if (level === 'b') return this.heightB(x, y);
    if (this.cl) {
      if (level === 'u') return this.up.z;
      if (state.onStair) return this.climbZ(x, y);
    }
    if (state.onStair) {
      const s = this.st;
      if (inR(x, y, s.up)) return s.h[2] + (s.h[3] - s.h[2]) * clamp01((s.up[3] - y) / (s.up[3] - s.up[1]));
      if (inR(x, y, s.la)) {
        const a = Math.atan2(s.la[2] - x, y - s.la[1]);                            // 0 at the east edge, 90deg at the north edge
        return s.h[1] + (s.h[2] - s.h[1]) * clamp01(a / (Math.PI / 2));
      }
      return s.h[0] + (s.h[1] - s.h[0]) * clamp01((s.lo[2] - x) / (s.lo[2] - s.lo[0]));
    }
    const gz = this.plan.meta.ground_z;
    if (!this.plan.basement) return inR(x, y, this.plot) ? 0 : gz;                  // SaaS house: one floor on its plinth
    if (this.steps && inR(x, y, this.steps)) return gz * clamp01((x - this.steps[0]) / (this.steps[2] - this.steps[0]));
    return this.indoor(x, y) ? 0 : gz;
  }
  indoor(x, y, pad = 0.12) { for (const r of this.plan.rooms) for (const q of r.rects) if (inR(x, y, q, pad)) return true; return false; }
  heightB(x, y) {
    const s = this.bs, fz = s.fz, rel = (r, t) => r.h0 + (r.h1 - r.h0) * clamp01(t);
    const sr = s.south.rect, lr = s.landing.rect, fr = s.flight.rect, pr = s.plat;
    const top = s.platZ - fz;
    if (inR(x, y, pr)) return s.platZ;
    if (inR(x, y, fr)) return fz + rel({ h0: s.flight.h0, h1: top }, (x - fr[0]) / (fr[2] - fr[0]));
    if (inR(x, y, lr)) return fz + rel(s.landing, (lr[3] - y) / 0.3);                // one tread: the rise happens over its first 0.3 m
    if (inR(x, y, sr)) return fz + rel(s.south, (sr[3] - y) / (sr[3] - sr[1]));
    if (inR(x, y, this.ramp)) return this.plan.site.road_z + (fz - this.plan.site.road_z) * clamp01((y - this.ramp[1]) / (this.ramp[3] - this.ramp[1]));
    if (y < this.ramp[1]) return this.plan.site.road_z;
    return fz;
  }

  // ---------------------------------------------------------------- movement
  // push a circle out of the segments it overlaps
  resolve(p, segs) {
    const R = this.R;
    for (let it = 0; it < 4; it++) {
      let moved = false;
      for (const s of segs) {
        const ax = s[0], ay = s[1], bx = s[2], by = s[3];
        const dx = bx - ax, dy = by - ay, len2 = dx * dx + dy * dy;
        let t = len2 > 0 ? ((p.x - ax) * dx + (p.y - ay) * dy) / len2 : 0;
        t = t < 0 ? 0 : t > 1 ? 1 : t;
        const cx = ax + dx * t, cy = ay + dy * t;
        let nx = p.x - cx, ny = p.y - cy;
        const d2 = nx * nx + ny * ny;
        if (d2 >= R * R) continue;
        let d = Math.sqrt(d2);
        if (d < 1e-6) { const l = Math.sqrt(len2) || 1; nx = -dy / l; ny = dx / l; d = 0; } else { nx /= d; ny /= d; }
        p.x = cx + nx * R; p.y = cy + ny * R;
        moved = true;
      }
      if (!moved) break;
    }
  }

  // move by (dx, dy) with sliding; state = {x, y, level, onStair}
  move(state, dx, dy) {
    if (!state.level) state.level = 'g';
    const dist = Math.hypot(dx, dy);
    if (state.level === 'b') {
      const steps = Math.max(1, Math.ceil(dist / 0.02));
      if (!this.canStand(state.x, state.y)) {                                        // squeezed into a margin: nudge out
        out: for (const k of [0.02, 0.05, 0.1]) {
          for (const [nx, ny] of [[0, -1], [0, 1], [-1, 0], [1, 0], [-1, -1], [1, -1], [-1, 1], [1, 1]]) {
            if (this.canStand(state.x + nx * k, state.y + ny * k)) { state.x += nx * k; state.y += ny * k; break out; }
          }
        }
      }
      for (let i = 0; i < steps; i++) {
        const sx = dx / steps, sy = dy / steps;
        if (this.canStand(state.x + sx, state.y + sy)) { state.x += sx; state.y += sy; }
        else if (this.canStand(state.x + sx, state.y)) state.x += sx;
        else if (this.canStand(state.x, state.y + sy)) state.y += sy;
        // up the stair and through D2: switch to the ground floor just inside the living room
        if (state.y > this.bTrig && state.y < 0 && state.x > this.portalX[0] && state.x < this.portalX[1] && sy > 0) {
          state.level = 'g'; state.y = this.gEnter; state.onStair = false;
          return this.move(state, dx * (1 - (i + 1) / steps), dy * (1 - (i + 1) / steps));
        }
      }
      return state;
    }
    if (this.cl) return this.moveClimb(state, dx, dy);
    const steps = Math.max(1, Math.ceil(dist / 0.08));
    for (let i = 0; i < steps; i++) {
      const p = { x: state.x + dx / steps, y: state.y + dy / steps };
      this.resolve(p, state.onStair ? this.stair : this.ground);
      state.x = p.x; state.y = p.y;
      const s = this.st;
      if (!s) continue;
      if (!state.onStair && inR(p.x, p.y, s.lo) && p.x < this.entryX - 0.02) state.onStair = true;
      else if (state.onStair && p.x > this.entryX + 0.02 && !inR(p.x, p.y, s.up) && !inR(p.x, p.y, s.la)) state.onStair = false;
      // down through D2 onto the basement stair platform
      if (!state.onStair && dy < 0 && state.y < this.gTrig && state.x > this.portalX[0] && state.x < this.portalX[1]) {
        state.level = 'b'; state.y = this.bEnter;
        return this.move(state, dx * (1 - (i + 1) / steps), dy * (1 - (i + 1) / steps));
      }
    }
    return state;
  }

  // ---------------------------------------------------------------- queries on the current level
  grid(level) { return level === 'u' && this.U ? this.U : level === 'b' && this.B ? this.B : this.G; }
  free(x, y, level = 'g') { return this.grid(level).free(x, y); }
  nearestFree(x, y, maxR = 1.5, level = 'g') { return this.grid(level).nearestFree(x, y, maxR); }
  path(from, to, level = 'g') { return this.grid(level).path(from, to); }

  // full route including the stairs and the basement door. target = { x, y, stair, level }.
  route(state, target) {
    const lvl = state.level || 'g', tl = target.level || 'g';
    if (this.cl) return this.routeClimb(state, target);
    if (lvl !== tl) {
      const px = (this.portalX[0] + this.portalX[1]) / 2;
      if (lvl === 'g') {                                                           // to the basement through D2
        const a = this.route(state, { x: px, y: this.gEnter + 0.02, level: 'g' });
        const b = this.path([px, this.bEnter - 0.06], [target.x, target.y], 'b');
        return a && b ? a.concat([[px, this.bEnter - 0.06]], b) : null;
      }
      const a = this.path([state.x, state.y], [px, this.bEnter - 0.06], 'b');      // back up to the ground floor
      const b = this.route({ x: px, y: this.gEnter + 0.04, onStair: false, level: 'g' }, target);
      return a && b ? a.concat([[px, this.gEnter + 0.04]], b) : null;
    }
    if (lvl === 'b') return this.path([state.x, state.y], [target.x, target.y], 'b');
    if (!this.st) return this.path([state.x, state.y], [target.x, target.y]);
    const s = this.st, c = this.center, pts = [];
    const here = [state.x, state.y];
    if (state.onStair) {
      if (target.stair) {                                                          // stay on the stair
        const up = inR(target.x, target.y, s.up), wasUp = inR(state.x, state.y, s.up);
        if (up !== wasUp) pts.push(c.c2);
        pts.push(up ? [c.c3[0], Math.max(target.y, c.c3[1])] : inR(target.x, target.y, s.la) ? c.c2 : [Math.max(target.x, s.lo[0] + 0.1), c.c1[1]]);
        return pts;
      }
      if (inR(state.x, state.y, s.up)) pts.push(c.c2);
      pts.push(c.c1);
      const rest = this.path(c.c1, [target.x, target.y]);
      return rest ? pts.concat(rest) : pts;
    }
    if (target.stair) {
      const first = this.path(here, c.c1);
      if (!first) return null;
      pts.push(...first);
      if (inR(target.x, target.y, s.lo)) pts.push([target.x, c.c1[1]]);
      else { pts.push(c.c2); if (inR(target.x, target.y, s.up)) pts.push([c.c3[0], Math.max(target.y, c.c3[1])]); }
      return pts;
    }
    return this.path(here, [target.x, target.y]);
  }

  // the room (or pseudo room) under a point on a level; null when nowhere in particular
  roomAt(x, y, level = 'g') {
    if (level === 'u' && this.up) {
      for (const r of this.up.rooms) for (const q of r.rects) if (inR(x, y, q)) return r;
      return null;
    }
    if (level === 'b' && this.plan.basement) {
      for (const r of this.plan.basement.rooms) for (const q of r.rects) if (inR(x, y, q, 0.12)) return r;
      if (inR(x, y, this.ramp, 0.05)) return { id: 'ramp', name: 'Vehicle ramp', written_size: '' };
      if (inR(x, y, this.road)) return { id: 'road', name: 'Road', written_size: '' };
      return null;
    }
    for (const r of this.plan.rooms) for (const q of r.rects) if (inR(x, y, q, 0.12)) return r;
    if (this.plan.basement && inR(x, y, this.plot)) return { id: 'outside', name: 'Outside', written_size: '' };
    return null;
  }
}
