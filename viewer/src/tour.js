// Auto tour: a camera path from the main door through the rooms in plan.views order.
// Pure geometry (no DOM, no three.js), so tools/audit_nav.mjs checks the very path the viewer flies.
// Each leg is Nav.route (A* on the walkable grid), relaxed away from walls and furniture until every point keeps
// TOUR.rule from the collision segments (half of the 0.68 m path width in tools/check_paths.py); then timed:
// rest in every stop, between stops a trapezoid speed with raised-cosine ramps.

export const TOUR = {
  seconds: 30,      // target duration; a long house runs longer instead of faster (vmax)
  rule: 0.34,       // m from any collision segment: half of the 0.68 m clear path width
  margin: 0.03,     // the planner keeps this much more than the rule, so it also holds between the 5 cm samples
  ramp: 0.7,        // s from rest up to cruise speed, and back down to rest
  pause: 0.15,      // s at rest in every stop
  vmin: 1.2,        // m/s, cruise speed limits: a short house is toured slower than `seconds` implies, a long one longer
  vmax: 3.4,
  ahead: 0.9,       // m, the camera looks along the path this far ahead
  pitch: -0.08,     // same downward tilt as jumping to a room
  turn: 4,          // rad/s, the camera never turns faster than this
  iters: 60,        // relaxation passes over the path (more barely changes it)
};
const STEP = 0.05;
const wrap = (a) => Math.atan2(Math.sin(a), Math.cos(a));
const smooth = (a, b, x) => { const t = Math.min(1, Math.max(0, (x - a) / (b - a))); return t * t * (3 - 2 * t); };
const blend = (a, b, w) => a + wrap(b - a) * w;
const yawOf = (dx, dy) => Math.atan2(-dx, -dy);                    // the viewer's convention: forward = (-sin yaw, -cos yaw) on plan (x, y)

function segDist(x, y, s) {
  const dx = s[2] - s[0], dy = s[3] - s[1], l2 = dx * dx + dy * dy;
  let t = l2 > 0 ? ((x - s[0]) * dx + (y - s[1]) * dy) / l2 : 0;
  t = t < 0 ? 0 : t > 1 ? 1 : t;
  return Math.hypot(x - (s[0] + dx * t), y - (s[1] + dy * t));
}
// distance from a point to the nearest wall, door leaf or solid furniture edge the walker collides with
export function clearance(nav, x, y) { let m = Infinity; for (const s of nav.ground) { const d = segDist(x, y, s); if (d < m) m = d; } return m; }

// the same distance on a 5 cm grid over a region (capped), cheap enough to look up thousands of times while relaxing the path
function clearField(nav, box, cap = 0.5, h = 0.05) {
  const ox = box[0], oy = box[1], w = Math.ceil((box[2] - ox) / h), n = Math.ceil((box[3] - oy) / h), v = new Float32Array(w * n).fill(cap);
  for (const s of nav.ground) {
    const i0 = Math.max(0, Math.floor((Math.min(s[0], s[2]) - cap - ox) / h)), i1 = Math.min(w - 1, Math.ceil((Math.max(s[0], s[2]) + cap - ox) / h));
    const j0 = Math.max(0, Math.floor((Math.min(s[1], s[3]) - cap - oy) / h)), j1 = Math.min(n - 1, Math.ceil((Math.max(s[1], s[3]) + cap - oy) / h));
    for (let j = j0; j <= j1; j++) for (let i = i0; i <= i1; i++) {
      const d = segDist(ox + (i + 0.5) * h, oy + (j + 0.5) * h, s);
      if (d < v[j * w + i]) v[j * w + i] = d;
    }
  }
  const at = (x, y) => {
    const fx = (x - ox) / h - 0.5, fy = (y - oy) / h - 0.5;
    const i = Math.min(w - 2, Math.max(0, Math.floor(fx))), j = Math.min(n - 2, Math.max(0, Math.floor(fy))), tx = Math.min(1, Math.max(0, fx - i)), ty = Math.min(1, Math.max(0, fy - j));
    const a = v[j * w + i], b = v[j * w + i + 1], c = v[(j + 1) * w + i], d = v[(j + 1) * w + i + 1];
    return a + (b - a) * tx + (c - a) * ty + (a - b - c + d) * tx * ty;
  };
  return { at, grad: (x, y) => [(at(x + 0.02, y) - at(x - 0.02, y)) / 0.04, (at(x, y + 0.02) - at(x, y - 0.02)) / 0.04] };
}

// a point the tour may use: on a walkable cell, at least `need` from the collision segments, and all four corners of a 5 cm square
// around it walkable too (so the 5 cm steps of the path cannot clip a blocked cell). 0.5 m from every wall those cells are free.
const usable = (nav, F, need, x, y) => {
  const c = F.at(x, y);
  return c >= need && nav.free(x, y) && (c >= 0.5 || (nav.free(x - 0.025, y - 0.025) && nav.free(x + 0.025, y - 0.025) && nav.free(x - 0.025, y + 0.025) && nav.free(x + 0.025, y + 0.025)));
};

// the usable point nearest to (x, y) within 0.5 m (the slack tools/check_paths.py gives a view)
function snap(nav, F, need, x, y) {
  let best = null, bd = Infinity;
  for (let dy = -0.5; dy <= 0.5001; dy += 0.025) for (let dx = -0.5; dx <= 0.5001; dx += 0.025) {
    const d = dx * dx + dy * dy;
    if (d < bd && usable(nav, F, need, x + dx, y + dy)) { bd = d; best = [x + dx, y + dy]; }
  }
  return best;
}

// one polyline through all the stops, a point every 5 cm: Nav.route between neighbouring stops. `at` holds the index of each stop.
function chain(nav, pts) {
  const X = [pts[0][0]], Y = [pts[0][1]], at = [0];
  for (let k = 1; k < pts.length; k++) {
    const a = pts[k - 1], b = pts[k];
    const r = nav.route({ x: a[0], y: a[1], level: 'g', onStair: false }, { x: b[0], y: b[1], level: 'g' });
    if (!r || !r.length) return null;
    const way = [a, ...r.slice(0, -1), b];                          // the route ends on the nearest free cell: end exactly on the stop instead
    for (let i = 1; i < way.length; i++) {
      const [x0, y0] = way[i - 1], [x1, y1] = way[i], n = Math.max(1, Math.ceil(Math.hypot(x1 - x0, y1 - y0) / STEP));
      for (let j = 1; j <= n; j++) { X.push(x0 + ((x1 - x0) * j) / n); Y.push(y0 + ((y1 - y0) * j) / n); }
    }
    at.push(X.length - 1);
  }
  return { X, Y, at };
}

// smooth the polyline (stops stay put), pushing every point out until it is usable; a point never moves from usable to unusable
function relax(nav, F, need, X, Y, fixed, iters) {
  const n = X.length;
  for (let it = 0; it < iters; it++) {
    let moved = 0;
    for (let i = 1; i < n - 1; i++) {
      if (fixed[i]) continue;
      let x = (X[i - 1] + X[i] * 2 + X[i + 1]) / 4, y = (Y[i - 1] + Y[i] * 2 + Y[i + 1]) / 4;
      for (let k = 0; k < 10 && !usable(nav, F, need, x, y); k++) {
        const [gx, gy] = F.grad(x, y), l = Math.hypot(gx, gy);
        if (l < 1e-6) break;
        const d = Math.max(0.01, (need - F.at(x, y)) * 1.1);
        x += (gx / l) * d; y += (gy / l) * d;
      }
      if (usable(nav, F, need, x, y) || !usable(nav, F, need, X[i], Y[i])) { moved = Math.max(moved, Math.abs(x - X[i]), Math.abs(y - Y[i])); X[i] = x; Y[i] = y; }
    }
    if (moved < 2e-4) break;
  }
}

// Plan the tour: { stops, duration, length, strict, minClear, path, at(t) }, or null when a room cannot be reached.
//   strict: every centimetre of the path is on walkable cells and at least TOUR.rule from the collision segments.
//           When relaxing cannot manage that, the plain Nav.route path is flown instead (walkable, but maybe closer to a wall).
//   stops:  { id, name, x, y, yaw, s (arc length), t (seconds) } for the door and then every view; `skipped` lists the rooms
//           whose view cannot be reached (then strict is false too)
//   at(t):  { x, y, yaw, pitch, s, progress } where the camera is, and looks, t seconds into the tour
export function planTour(plan, nav, opts = {}) {
  const o = { ...TOUR, ...opts }, need = o.rule + o.margin;
  const door = plan.doors.find((d) => d.id === ((plan.meta && plan.meta.entry_door) || 'd_main')) || plan.doors[0], dr = door.rect;
  const want = [{ id: 'door', name: 'Main door', pos: [(dr[0] + dr[2]) / 2, (dr[1] + dr[3]) / 2], look: null }];
  for (const [id, v] of Object.entries(plan.views || {})) want.push({ id, name: (plan.rooms.find((r) => r.id === id) || { name: id }).name, pos: v.pos, look: v.look });
  if (want.length < 2) return null;
  const xs = want.map((w) => w.pos[0]), ys = want.map((w) => w.pos[1]);
  const F = clearField(nav, [Math.min(...xs) - 1.5, Math.min(...ys) - 1.5, Math.max(...xs) + 1.5, Math.max(...ys) + 1.5]);
  let strict = true;
  const stops = [], skipped = [];
  for (const w of want) {
    let p = snap(nav, F, need, w.pos[0], w.pos[1]);
    if (!p) {                                                       // too tight for the rule: the nearest walkable point, if it is still in that room
      strict = false;
      p = nav.nearestFree(w.pos[0], w.pos[1], 0.6);
      const r = p && nav.roomAt(p[0], p[1], 'g');
      if (!p || (w.look && (!r || r.id !== w.id))) { skipped.push(w.id); continue; }
    }
    stops.push({ ...w, x: p[0], y: p[1] });
  }
  if (stops.length < 2 || stops[0].id !== 'door') return null;
  const raw = chain(nav, stops.map((s) => [s.x, s.y]));
  if (!raw) return null;
  const total = raw.X.length, fixed = new Uint8Array(total);
  for (const i of raw.at) fixed[i] = 1;
  const X = Float64Array.from(raw.X), Y = Float64Array.from(raw.Y), len = new Float64Array(total);
  relax(nav, F, need, X, Y, fixed, o.iters);
  // arc length of every point, and the check on the path as flown: every centimetre on walkable cells and at least `rule`
  // from the collision segments (tools/audit_nav.mjs repeats this with exact distances)
  const measure = (px, py) => {
    for (let i = 1; i < total; i++) len[i] = len[i - 1] + Math.hypot(px[i] - px[i - 1], py[i] - py[i - 1]);
    let minClear = Infinity, at = null, free = nav.free(px[0], py[0]);
    for (let i = 1; i < total; i++) {
      for (let j = 1, m = Math.ceil((len[i] - len[i - 1]) / 0.01); j <= m; j++) {
        const x = px[i - 1] + ((px[i] - px[i - 1]) * j) / m, y = py[i - 1] + ((py[i] - py[i - 1]) * j) / m, c = F.at(x, y);
        if (c < minClear) { minClear = c; at = [x, y]; }
        if (!nav.free(x, y)) free = false;
      }
    }
    return { minClear: minClear - 0.005, at, free };               // 5 mm: the field is sampled every 5 cm, a centimetre step can hide that much
  };
  let PX = X, PY = Y, report = measure(PX, PY);
  if (strict && (report.minClear < o.rule || !report.free)) strict = false;
  if (!strict) { PX = Float64Array.from(raw.X); PY = Float64Array.from(raw.Y); report = measure(PX, PY); }
  const sStop = raw.at.map((i) => len[i]), L = len[total - 1], legs = sStop.slice(1).map((s, k) => s - sStop[k]);
  const P = (s) => {                                                // position at arc length s
    s = Math.min(L, Math.max(0, s));
    let lo = 0, hi = total - 1;
    while (hi - lo > 1) { const m = (lo + hi) >> 1; if (len[m] <= s) lo = m; else hi = m; }
    const d = len[hi] - len[lo], t = d > 0 ? (s - len[lo]) / d : 0;
    return [PX[lo] + (PX[hi] - PX[lo]) * t, PY[lo] + (PY[hi] - PY[lo]) * t];
  };
  // heading while travelling along leg k: towards the point `ahead` metres on, but never beyond the next stop
  const travel = (k, s) => {
    const a = P(s), b = P(Math.min(s + o.ahead, sStop[k + 1]));
    if (Math.hypot(b[0] - a[0], b[1] - a[1]) > 0.05) return yawOf(b[0] - a[0], b[1] - a[1]);
    const c = P(sStop[k + 1] - 0.4), e = P(sStop[k + 1]);
    return yawOf(e[0] - c[0], e[1] - c[1]);
  };
  const view = stops.map((s) => (s.look ? yawOf(s.look[0] - s.x, s.look[1] - s.y) : travel(0, sStop[0])));   // each stop's own view; the door looks into the house
  stops.forEach((s, k) => { s.yaw = view[k]; s.s = sStop[k]; });

  // time: the cruise speed that makes the tour last `seconds` (within vmin..vmax); each leg goes from rest to rest
  const dur = (l, v) => Math.max(l / v + o.ramp, 2 * o.ramp);
  const sum = (v) => legs.reduce((t, l) => t + dur(l, v), 0) + o.pause * (legs.length + 1);
  let v = o.vmax;
  if (sum(o.vmax) < o.seconds) {
    let lo = o.vmin, hi = o.vmax;
    for (let i = 0; i < 40; i++) { const m = (lo + hi) / 2; if (sum(m) > o.seconds) lo = m; else hi = m; }
    v = hi;
  }
  const t0 = [], d0 = [];                                           // start and length in seconds of each leg
  let t = o.pause;
  for (const l of legs) { t0.push(t); d0.push(dur(l, v)); t += dur(l, v) + o.pause; }
  const duration = t;
  stops.forEach((s, k) => { s.t = k === 0 ? 0 : t0[k - 1] + d0[k - 1]; });
  // arc length at time t: a raised-cosine ramp up, cruise, a ramp down (a leg too short to reach cruise speed is two ramps)
  const ramp = (vp, u) => (vp / 2) * (u - (o.ramp / Math.PI) * Math.sin((Math.PI * u) / o.ramp));
  const sAt = (t) => {
    for (let k = 0; k < legs.length; k++) {
      if (t > t0[k] + d0[k]) continue;
      const u = t - t0[k], l = legs[k], vp = Math.min(v, l / o.ramp);
      if (u <= 0) return sStop[k];                                  // resting in the stop before this leg
      const s = u < o.ramp ? ramp(vp, u) : d0[k] - u < o.ramp ? l - ramp(vp, d0[k] - u) : (vp * o.ramp) / 2 + vp * (u - o.ramp);
      return sStop[k] + Math.min(l, s);
    }
    return L;
  };
  const R0 = 0.3, R1 = 2;                                           // within R0 of a stop the camera is wanted to show the stop's own view, from R1 on to look where it goes
  const wanted = (s) => {
    let k = 0;
    while (k < legs.length - 1 && s > sStop[k + 1]) k++;
    const y = blend(travel(k, Math.min(s, sStop[k + 1])), view[k], 1 - smooth(R0, R1, s - sStop[k]));
    return blend(y, view[k + 1], 1 - smooth(R0, R1, sStop[k + 1] - s));
  };
  // the camera turns like a critically damped spring pulled towards the wanted yaw, never faster than `turn`: no snap where the wanted
  // yaw jumps (a view straight behind the direction of travel). Simulated once, every 10 ms, so the yaw is a plain function of time.
  const DT = 0.01, K = 9, track = new Float64Array(Math.ceil(duration / DT) + 2);
  let psi = wanted(0), om = 0;
  for (let i = 0; i < track.length; i++) {
    track[i] = psi;
    om = Math.max(-o.turn, Math.min(o.turn, om + (K * K * wrap(wanted(sAt((i + 1) * DT)) - psi) - 2 * K * om) * DT));
    psi += om * DT;
  }
  const yawAt = (t) => { const f = Math.min(track.length - 1, Math.max(0, t / DT)), i = Math.min(track.length - 2, Math.floor(f)); return track[i] + (track[i + 1] - track[i]) * (f - i); };
  return {
    stops, skipped, duration, length: L, speed: v, strict, minClear: report.minClear, minClearAt: report.at, walkable: report.free,
    path: { x: PX, y: PY, s: len },
    at(t) { const s = sAt(t), p = P(s); return { x: p[0], y: p[1], yaw: yawAt(t), pitch: o.pitch, s, progress: Math.min(1, t / duration) }; },
  };
}
