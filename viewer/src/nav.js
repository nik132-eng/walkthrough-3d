// Collision and navigation, all driven by plan.json.
// Coordinates: plan x (east) and y (south) in metres; the viewer maps them to three.js x and z.
// The walker is an invisible circle that slides along wall segments and furniture boxes.

export class Nav {
  constructor(plan) {
    this.plan = plan;
    this.R = plan.meta.radius;
    const segs = plan.collision.segments.map((s) => s.slice());
    const rect = (r) => [[r[0], r[1], r[2], r[1]], [r[2], r[1], r[2], r[3]], [r[2], r[3], r[0], r[3]], [r[0], r[3], r[0], r[1]]];
    for (const f of plan.furniture) {
      if (!f.solid) continue;
      segs.push(...rect([f.x - f.w / 2, f.y - f.d / 2, f.x + f.w / 2, f.y + f.d / 2]));
    }
    // stair: solid when you are on the floor, a walled ramp when you are on it
    const st = plan.stairs[0];
    const [lo, la, up] = st.runs;
    this.st = { lo: lo.rect, la: la.rect, up: up.rect, h: [lo.h0, lo.h1, la.h1, up.h1], block: st.headroom_block_from_y };
    const L = lo.rect, A = la.rect, U = up.rect;
    segs.push([L[0], L[1], L[2], L[1]], [L[0], L[3], L[2], L[3]]);            // lower flight: north + south sides, east end open
    segs.push(...rect(A));
    segs.push(...rect([U[0], st.headroom_block_from_y, U[2], U[3]]));         // low headroom under the upper flight
    this.ground = segs;
    const top = U[1] + 0.2;
    this.stair = [
      [L[2], L[1], U[2], L[1]], [U[2], L[1], U[2], top], [U[2], top, U[0], top],
      [U[0], top, U[0], A[3]], [U[0], A[3], L[2], A[3]],
    ];
    this.entryX = L[2];
    this.center = { c1: [L[2] + 0.45, (L[1] + L[3]) / 2], c2: [(A[0] + A[2]) / 2, (A[1] + A[3]) / 2], c3: [(U[0] + U[2]) / 2, U[1] + 0.55] };
    this.buildGrid();
  }

  inRect(x, y, r, pad = 0) { return x >= r[0] - pad && x <= r[2] + pad && y >= r[1] - pad && y <= r[3] + pad; }
  onStairArea(x, y) { const s = this.st; return this.inRect(x, y, s.lo) || this.inRect(x, y, s.la) || this.inRect(x, y, s.up); }

  // floor height under the walker (0 on the ground floor, ramps up along the stair)
  height(x, y, onStair) {
    if (!onStair) return 0;
    const s = this.st, cl = (v) => Math.min(1, Math.max(0, v));
    if (this.inRect(x, y, s.up)) return s.h[2] + (s.h[3] - s.h[2]) * cl((s.up[3] - y) / (s.up[3] - s.up[1]));
    if (this.inRect(x, y, s.la)) {
      const a = Math.atan2(s.la[2] - x, y - s.la[1]);                          // 0 at the east edge, 90deg at the north edge
      return s.h[1] + (s.h[2] - s.h[1]) * cl(a / (Math.PI / 2));
    }
    return s.h[0] + (s.h[1] - s.h[0]) * cl((s.lo[2] - x) / (s.lo[2] - s.lo[0]));
  }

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

  // move by (dx, dy) with sliding; state = {x, y, onStair}
  move(state, dx, dy) {
    const dist = Math.hypot(dx, dy);
    const steps = Math.max(1, Math.ceil(dist / 0.08));
    for (let i = 0; i < steps; i++) {
      const p = { x: state.x + dx / steps, y: state.y + dy / steps };
      this.resolve(p, state.onStair ? this.stair : this.ground);
      state.x = p.x; state.y = p.y;
      const s = this.st;
      if (!state.onStair && this.inRect(p.x, p.y, s.lo) && p.x < this.entryX - 0.02) state.onStair = true;
      else if (state.onStair && p.x > this.entryX + 0.02 && !this.inRect(p.x, p.y, s.up) && !this.inRect(p.x, p.y, s.la)) state.onStair = false;
    }
    return state;
  }

  // ---------------------------------------------------------------- path finding (ground floor)
  buildGrid() {
    const c = (this.cell = 0.1);
    this.ox = -1.0; this.oy = -1.0;
    const w = (this.gw = Math.ceil(15.5 / c)), h = (this.gh = Math.ceil(14.5 / c));
    const blocked = (this.blocked = new Uint8Array(w * h));
    const pad = this.R + 0.02;
    for (const s of this.ground) {
      const x0 = Math.floor((Math.min(s[0], s[2]) - pad - this.ox) / c), x1 = Math.ceil((Math.max(s[0], s[2]) + pad - this.ox) / c);
      const y0 = Math.floor((Math.min(s[1], s[3]) - pad - this.oy) / c), y1 = Math.ceil((Math.max(s[1], s[3]) + pad - this.oy) / c);
      const dx = s[2] - s[0], dy = s[3] - s[1], len2 = dx * dx + dy * dy;
      for (let j = Math.max(0, y0); j <= Math.min(h - 1, y1); j++) {
        for (let i = Math.max(0, x0); i <= Math.min(w - 1, x1); i++) {
          const px = this.ox + (i + 0.5) * c, py = this.oy + (j + 0.5) * c;
          let t = len2 > 0 ? ((px - s[0]) * dx + (py - s[1]) * dy) / len2 : 0;
          t = t < 0 ? 0 : t > 1 ? 1 : t;
          const ex = px - (s[0] + dx * t), ey = py - (s[1] + dy * t);
          if (ex * ex + ey * ey < pad * pad) blocked[j * w + i] = 1;
        }
      }
    }
    // the stair footprint is not ground
    const s = this.st;
    for (let j = 0; j < h; j++) for (let i = 0; i < w; i++) {
      const px = this.ox + (i + 0.5) * c, py = this.oy + (j + 0.5) * c;
      if (this.inRect(px, py, s.lo) || this.inRect(px, py, s.la) || (this.inRect(px, py, s.up) && py > s.block)) blocked[j * w + i] = 1;
    }
    // keep only the area connected to the living room, so taps outside never route through walls
    const seen = new Uint8Array(w * h);
    const start = this.cellOf(8.0, 3.2);
    const q = [start]; seen[start] = 1;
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

  cellOf(x, y) { return Math.floor((y - this.oy) / this.cell) * this.gw + Math.floor((x - this.ox) / this.cell); }
  cellPos(k) { return [this.ox + ((k % this.gw) + 0.5) * this.cell, this.oy + (((k / this.gw) | 0) + 0.5) * this.cell]; }
  free(x, y) {
    const i = Math.floor((x - this.ox) / this.cell), j = Math.floor((y - this.oy) / this.cell);
    return i >= 0 && j >= 0 && i < this.gw && j < this.gh && !this.blocked[j * this.gw + i];
  }

  // nearest walkable point to (x, y) within maxR metres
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
    const g = new Float32Array(w * h).fill(Infinity), came = new Int32Array(w * h).fill(-1);
    const open = [[0, S]]; g[S] = 0;
    const gi = G % w, gj = (G / w) | 0;
    const dirs = [[1, 0, 1], [-1, 0, 1], [0, 1, 1], [0, -1, 1], [1, 1, 1.414], [1, -1, 1.414], [-1, 1, 1.414], [-1, -1, 1.414]];
    let found = false;
    while (open.length) {
      let bi = 0;
      for (let k = 1; k < open.length; k++) if (open[k][0] < open[bi][0]) bi = k;
      const [, cur] = open.splice(bi, 1)[0];
      if (cur === G) { found = true; break; }
      const i = cur % w, j = (cur / w) | 0;
      for (const [di, dj, cost] of dirs) {
        const x = i + di, y = j + dj;
        if (x < 0 || y < 0 || x >= w || y >= h) continue;
        const n = y * w + x;
        if (this.blocked[n]) continue;
        if (di && dj && (this.blocked[j * w + x] || this.blocked[y * w + i])) continue;
        const ng = g[cur] + cost;
        if (ng < g[n]) { g[n] = ng; came[n] = cur; open.push([ng + Math.hypot(x - gi, y - gj), n]); }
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

  // full route including the stair. target.stair = true when the tapped point is on the stair.
  route(state, target) {
    const s = this.st, c = this.center, pts = [];
    const here = [state.x, state.y];
    if (state.onStair) {
      if (target.stair) {                                                    // stay on the stair
        const up = this.inRect(target.x, target.y, s.up), wasUp = this.inRect(state.x, state.y, s.up);
        if (up !== wasUp) pts.push(c.c2);
        pts.push(up ? [c.c3[0], Math.max(target.y, c.c3[1])] : this.inRect(target.x, target.y, s.la) ? c.c2 : [Math.max(target.x, s.lo[0] + 0.1), c.c1[1]]);
        return pts;
      }
      if (this.inRect(state.x, state.y, s.up)) pts.push(c.c2);
      pts.push(c.c1);
      const rest = this.path(c.c1, [target.x, target.y]);
      return rest ? pts.concat(rest) : pts;
    }
    if (target.stair) {
      const first = this.path(here, c.c1);
      if (!first) return null;
      pts.push(...first);
      if (this.inRect(target.x, target.y, s.lo)) pts.push([target.x, c.c1[1]]);
      else { pts.push(c.c2); if (this.inRect(target.x, target.y, s.up)) pts.push([c.c3[0], Math.max(target.y, c.c3[1])]); }
      return pts;
    }
    return this.path(here, [target.x, target.y]);
  }

  roomAt(x, y) {
    for (const r of this.plan.rooms) for (const q of r.rects) if (this.inRect(x, y, q, 0.12)) return r;
    return null;
  }
}
