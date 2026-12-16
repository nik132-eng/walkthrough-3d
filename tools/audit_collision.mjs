// usage: node tools/audit_collision.mjs PLAN.json [--out findings.json] [--seed N] [--walkers N] [--frames N]
// Walk-through audit with the viewer's own collision code (viewer/src/nav.js, imported, not re-implemented).
// The truth it checks against is what the house shows (docs/collision-contract.md): every wall piece that reaches the body band
// (0.3..1.75 m), every window, every closed door and open leaf, every solid furniture box, column and (one-floor houses) stair
// flight, and the floor slabs/plinth you stand on. Probes, all driven through Nav.move exactly as main.js drives it:
//   push   : from every side of every solid, at 0.15 m spacing, straight and at +-35 / +-65 deg, three per-frame step sizes
//   corner : around every corner of every solid, 16 approach angles
//   random : seeded random walkers from the entry and every view (direction changes, wall hugging, 0.03-0.16 m per frame)
//   spawn  : view positions as main.js uses them (raw for the default view, nearestFree for jumps), entry, tour stops
//   grid   : every free cell of the path grid (tap-to-walk targets) must be standable
//   route  : walk the route from the entry to every room's view, step by step
//   doors  : clear width, a straight walk through, leaf inside the room
// A finding is recorded when the walker centre enters a solid (shrunk by 1 cm) or the move from one frame to the next crosses
// one ("leak" for walls/windows/doors, "inside" for furniture, columns, stairs), leaves the floor slabs ("outside"), or comes
// closer to a wall than the camera's near plane needs ("camera"). Prints JSON (or writes --out).
import fs from 'fs';
import { Nav } from '../viewer/src/nav.js';

const args = process.argv.slice(2);
const opt = (k, d) => { const i = args.indexOf(k); return i >= 0 ? args[i + 1] : d; };
const planPath = args.find((a, i) => !a.startsWith('--') && !(i > 0 && args[i - 1].startsWith('--')));
if (!planPath) { console.error('usage: node tools/audit_collision.mjs PLAN.json [--out F] [--seed N] [--walkers N] [--frames N]'); process.exit(2); }
const plan = JSON.parse(fs.readFileSync(planPath, 'utf8'));
const SEED = Number(opt('--seed', 7)), WALKERS = Number(opt('--walkers', 6)), FRAMES = Number(opt('--frames', 2500));

const t0 = Date.now();
const nav = new Nav(plan);
const R = nav.R;
const BODY = [0.3, 1.75];                         // a piece that reaches into this height band is felt by the walker
const EYE = plan.meta.eye || 1.6;
// camera: main.js PerspectiveCamera(68 deg vertical, aspect, near 0.05); S.fov is 68 unless changed. Worst aspect: a phone held
// sideways (~2.4) or a wide desktop window (~2.4); widest pinch-zoom fov. The near-plane corner sits this far from the eye:
const NEAR = 0.05, FOV = 95, ASPECT = 2.4;                 // pinch zoom allows up to 95 deg (main.js)
const th = Math.tan((FOV / 2) * Math.PI / 180);
const CAM_NEED = NEAR * Math.sqrt(1 + th * th * (1 + ASPECT * ASPECT));
const EPS = 0.01;

// ------------------------------------------------------------------ the truth: what is solid
const solids = [];
const add = (kind, id, r, extra = {}) => { if (r && r[2] - r[0] > 1e-6 && r[3] - r[1] > 1e-6) solids.push({ kind, id, r: r.slice(), ...extra }); };
for (const w of plan.walls) if (w.z0 < BODY[1] && w.z1 > BODY[0]) add('wall', w.id, w.rect, { tall: w.z1 > EYE });
for (const w of plan.windows) add('window', w.id, w.rect, { tall: true });
for (const d of plan.doors) {
  if (d.state === 'closed') add('door', d.id, d.rect, { tall: true });
  else {                                                // open leaf: a 4 cm board from the hinge to the leaf end
    const [ax, ay] = d.hinge, [bx, by] = d.leaf_end, h = 0.02;
    add('leaf', d.id, [Math.min(ax, bx) - h, Math.min(ay, by) - h, Math.max(ax, bx) + h, Math.max(ay, by) + h], { tall: true, seg: [ax, ay, bx, by] });
  }
}
for (const c of plan.columns || []) add('column', 'column', c, { tall: true });
if (plan.verandah) {
  for (const c of plan.verandah.columns) add('column', 'verandah_col', c, { tall: true });
  for (const p of plan.verandah.parapets) if (p.h > BODY[0]) add('wall', 'parapet', p.rect);
}
const generic = !plan.basement;
const climbIds = new Set((plan.stairs || []).filter((st) => st.climb).map((st) => st.id));
if (generic) for (const st of plan.stairs || []) {
  if (st.climb) {                                         // a stair people climb (tools/upper_floor.py): closed sides, the well, the foot of flight B
    for (const sg of [...st.climb.sides, ...st.climb.far, ...st.climb.foot_block]) {
      const h = 0.02;
      add('leaf', `${st.id}/box`, [Math.min(sg[0], sg[2]) - h, Math.min(sg[1], sg[3]) - h, Math.max(sg[0], sg[2]) + h, Math.max(sg[1], sg[3]) + h], { tall: true, seg: sg });
    }
    continue;
  }
  if (climbIds.has(st.id.replace(/_landing$/, ''))) continue;      // the landing is part of the climbable box
  for (const run of st.runs) add('stair', `${st.id}/${run.id}`, run.rect, { tall: true });
}
// furniture: every solid piece, and a floor-standing piece the house shows (a floor lamp, a plant) even when not marked solid;
// cloth (curtains), flat things (rugs) and pieces hung on a wall are passable
const SOFT = new Set(['curtain', 'curtain_rod', 'rug', 'blind', 'drain', 'clothes_rack', 'wall_art', 'slat_panel', 'panel', 'tv', 'ac', 'fan', 'pendant', 'bell', 'table_lamp', 'wall_light']);
for (const f of plan.furniture || []) {
  const z0 = f.z0 || 0, z1 = z0 + (f.h || 0);
  if (z1 <= 0.25 || z0 >= BODY[1]) continue;
  const standing = !f.solid && !SOFT.has(f.type) && z0 < 0.6 && z1 > 0.9 && Math.min(f.w, f.d) >= 0.15;
  if (!f.solid && !standing) continue;
  add('furniture', f.id, [f.x - f.w / 2, f.y - f.d / 2, f.x + f.w / 2, f.y + f.d / 2], { tall: z1 > EYE - 0.1, soft: !f.solid });
}
const SLABS = generic ? plan.floor_slabs : null;     // the original house has its own plot/basement rules (audit_nav.mjs)
const WALLISH = new Set(['wall', 'window', 'door', 'leaf']);
// a wall piece is a leak; a solid piece an error; a piece the plan marks not solid (a floor lamp) only a warning ('ghost')
const clsOf = (s) => (WALLISH.has(s.kind) ? 'leak' : s.soft ? 'ghost' : 'inside');

// ------------------------------------------------------------------ geometry helpers
const inside = (x, y, r, e = EPS) => x > r[0] + e && x < r[2] - e && y > r[1] + e && y < r[3] - e;
const rectDist = (x, y, r) => Math.hypot(Math.max(r[0] - x, 0, x - r[2]), Math.max(r[1] - y, 0, y - r[3]));
const segDist = (x, y, s) => {
  const dx = s[2] - s[0], dy = s[3] - s[1], l2 = dx * dx + dy * dy;
  let t = l2 ? ((x - s[0]) * dx + (y - s[1]) * dy) / l2 : 0; t = Math.max(0, Math.min(1, t));
  return Math.hypot(x - s[0] - dx * t, y - s[1] - dy * t);
};
const solidDist = (x, y, s) => (s.seg ? Math.max(0, segDist(x, y, s.seg) - 0.02) : rectDist(x, y, s.r));
const solidInside = (x, y, s) => (s.seg ? segDist(x, y, s.seg) < 0.02 - 1e-3 && inside(x, y, s.r, 0) : inside(x, y, s.r));
// does the move a->b pass through the solid (shrunk by EPS)? slab test on the rect; a leaf is a segment-segment test
function crosses(ax, ay, bx, by, s) {
  if (s.seg) {
    const [cx, cy, dx, dy] = s.seg, o = (px, py, qx, qy, rx, ry) => Math.sign((qx - px) * (ry - py) - (qy - py) * (rx - px));
    return o(ax, ay, bx, by, cx, cy) * o(ax, ay, bx, by, dx, dy) < 0 && o(cx, cy, dx, dy, ax, ay) * o(cx, cy, dx, dy, bx, by) < 0;
  }
  const r = [s.r[0] + EPS, s.r[1] + EPS, s.r[2] - EPS, s.r[3] - EPS];
  if (r[0] >= r[2] || r[1] >= r[3]) return false;
  let t0 = 0, t1 = 1;
  const d = [bx - ax, by - ay], p = [ax, ay];
  for (let k = 0; k < 2; k++) {
    if (Math.abs(d[k]) < 1e-12) { if (p[k] <= r[k] || p[k] >= r[k + 2]) return false; continue; }
    let u = (r[k] - p[k]) / d[k], v = (r[k + 2] - p[k]) / d[k];
    if (u > v) [u, v] = [v, u];
    t0 = Math.max(t0, u); t1 = Math.min(t1, v);
    if (t0 >= t1) return false;
  }
  return true;
}
const onSlab = (x, y) => !SLABS || SLABS.some((q) => x >= q[0] - 1e-6 && x <= q[2] + 1e-6 && y >= q[1] - 1e-6 && y <= q[3] + 1e-6);
// spatial bins so a probe only tests nearby solids
const BIN = 1.0, bins = new Map();
const bkey = (i, j) => i * 100003 + j;
solids.forEach((s, k) => {
  for (let i = Math.floor(s.r[0] / BIN) - 1; i <= Math.floor(s.r[2] / BIN) + 1; i++)
    for (let j = Math.floor(s.r[1] / BIN) - 1; j <= Math.floor(s.r[3] / BIN) + 1; j++) { const b = bkey(i, j); if (!bins.has(b)) bins.set(b, []); bins.get(b).push(k); }
});
const near = (x, y) => bins.get(bkey(Math.floor(x / BIN), Math.floor(y / BIN))) || [];
const nearBetween = (ax, ay, bx, by) => { const a = near(ax, ay), b = near(bx, by); return a === b ? a : [...new Set([...a, ...b])]; };

// standable start: on the slab, not inside or within R - 1 cm of a solid, and settled by the viewer's own resolve
function standable(x, y) {
  if (!onSlab(x, y)) return false;
  for (const k of near(x, y)) if (solidDist(x, y, solids[k]) < R - 0.01) return false;
  const p = { x, y }; nav.resolve(p, nav.ground);
  return Math.hypot(p.x - x, p.y - y) < 1e-4;
}

// ------------------------------------------------------------------ findings
const findings = [];
const seen = new Map();
function report(cls, kind, x, y, msg, key) {
  const k = `${cls}|${key || kind}|${Math.round(x * 5)}|${Math.round(y * 5)}`;   // one per 20 cm cell and cause
  if (seen.has(k)) { seen.get(k).hits++; return; }
  const f = { class: cls, kind, at: [Math.round(x * 1000) / 1000, Math.round(y * 1000) / 1000], msg, hits: 1 };
  seen.set(k, f); findings.push(f);
}
let minWall = Infinity, minWallAt = null, frames = 0;
// check one frame's move a->b (the walker centre) against the truth
function checkMove(ax, ay, bx, by, probe) {
  frames++;
  for (const k of nearBetween(ax, ay, bx, by)) {
    const s = solids[k];
    const into = solidInside(bx, by, s), thru = !into && crosses(ax, ay, bx, by, s);
    if (into || thru) {
      const cls = clsOf(s);
      report(cls, s.kind, bx, by, `${probe}: walker centre ${thru ? 'passed through' : 'inside'} ${s.kind} ${s.id}`, s.id);
    } else if (s.tall && WALLISH.has(s.kind)) {
      const d = solidDist(bx, by, s);
      if (d < minWall) { minWall = d; minWallAt = [bx, by, s.id]; }
      if (d < CAM_NEED + 0.005) report('camera', s.kind, bx, by, `${probe}: eye ${d.toFixed(3)} m from ${s.kind} ${s.id} (near plane needs ${CAM_NEED.toFixed(3)} m)`, s.id);
    }
  }
  if (SLABS && !onSlab(bx, by)) report('outside', 'slab', bx, by, `${probe}: walker left the floor slab (stands in the air or the garden at floor height)`);
}
// drive the walker like main.js: one Nav.move per frame
function drive(st, dx, dy, probe) {
  const ax = st.x, ay = st.y;
  const was = (st.level || 'g') + !!st.onStair;
  nav.move(st, dx, dy);
  // house 1's basement and stair (the walker is up on a flight, above the dining chairs under it): audit_nav.mjs covers them
  if (was === 'gfalse' && (st.level || 'g') === 'g' && !st.onStair) checkMove(ax, ay, st.x, st.y, probe);
}

// ------------------------------------------------------------------ probes
const counts = { push: 0, corner: 0, random: 0 };
const STEPS = [0.03, 0.095, 0.16];               // per frame: tour push, 1.9 m/s at 20 fps, 3.2 m/s (shift) at the 50 ms frame cap
function pushFrom(x, y, ux, uy, dist, step, probe) {
  const st = { x, y, level: 'g', onStair: false };
  const n = Math.ceil(dist / step);
  for (let i = 0; i < n; i++) drive(st, ux * step, uy * step, probe);
  return st;
}
const ANG = [0, 35, -35, 65, -65].map((a) => (a * Math.PI) / 180);
for (const s of solids) {
  const [x0, y0, x1, y1] = s.r, sides = [[x0, y0, x1, y0, 0, -1], [x1, y0, x1, y1, 1, 0], [x1, y1, x0, y1, 0, 1], [x0, y1, x0, y0, -1, 0]];
  const thick = Math.max(x1 - x0, y1 - y0);
  for (const [ax, ay, bx, by, nx, ny] of sides) {
    const L = Math.hypot(bx - ax, by - ay), n = Math.max(1, Math.round(L / 0.15));
    for (let i = 0; i <= n; i++) {
      const t = i / n, px = ax + (bx - ax) * t + nx * (R + 0.03), py = ay + (by - ay) * t + ny * (R + 0.03);
      if (!standable(px, py)) continue;
      for (const a of ANG) {
        const c = Math.cos(a), sn = Math.sin(a), ux = -(nx * c - ny * sn), uy = -(nx * sn + ny * c);
        for (const step of STEPS) { pushFrom(px, py, ux, uy, thick + 2 * R + 0.4, step, 'push'); counts.push++; }
      }
    }
  }
  for (const [cx, cy] of [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]) {
    for (let k = 0; k < 16; k++) {
      const a = (k / 16) * Math.PI * 2, px = cx + Math.cos(a) * (R + 0.04), py = cy + Math.sin(a) * (R + 0.04);
      if (!standable(px, py)) continue;
      for (const step of [0.03, 0.16]) { pushFrom(px, py, -Math.cos(a), -Math.sin(a), 1.2, step, 'corner'); counts.corner++; }
    }
  }
}

// seeded random walkers
let rs = SEED >>> 0;
const rnd = () => { rs = (rs + 0x6D2B79F5) >>> 0; let t = rs; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
const starts = [];
const entry = plan.meta.entry;
if (entry) starts.push(['entry', entry]);
for (const [id, v] of Object.entries(plan.views || {})) starts.push([`view ${id}`, v.pos]);
for (const [label, p] of starts) {
  const f = nav.nearestFree(p[0], p[1], 2.0);
  if (!f) continue;
  for (let w = 0; w < WALKERS; w++) {
    const st = { x: f[0], y: f[1], level: 'g', onStair: false };
    let dir = rnd() * Math.PI * 2, left = 0, step = 0.05;
    for (let i = 0; i < FRAMES; i++) {
      if (left-- <= 0) { dir = rnd() * Math.PI * 2; left = 20 + Math.floor(rnd() * 120); step = STEPS[Math.floor(rnd() * 3)]; }
      const bx = st.x, by = st.y;
      drive(st, Math.cos(dir) * step, Math.sin(dir) * step, `random from ${label}`);
      if (Math.hypot(st.x - bx, st.y - by) < step * 0.3 && rnd() < 0.3) dir += (rnd() - 0.5) * 0.6;   // slide along what stopped it
      counts.random++;
    }
  }
}

// ------------------------------------------------------------------ spawn points
function spawnCheck(label, x, y) {
  for (const s of solids) {
    if (solidInside(x, y, s)) { report(clsOf(s), s.kind, x, y, `${label}: starts inside ${s.kind} ${s.id}`, s.id); return; }
    const d = solidDist(x, y, s);
    if (d < R - 0.02) report('spawn', s.kind, x, y, `${label}: starts ${d.toFixed(2)} m from ${s.kind} ${s.id} (overlaps the walker)`, s.id);
  }
  if (SLABS && !onSlab(x, y)) report('outside', 'slab', x, y, `${label}: starts off the floor slab`);
  if (!nav.free(x, y)) report('spawn', 'grid', x, y, `${label}: not on a walkable cell of the path grid`);
}
const views = Object.entries(plan.views || {});
const def = plan.views?.living || (views[0] && views[0][1]);
if (def) spawnCheck('default start (main.js readHash: raw view position)', def.pos[0], def.pos[1]);
if (entry) { const f = nav.nearestFree(entry[0], entry[1], 2.0); if (!f) report('spawn', 'entry', entry[0], entry[1], 'entry: no walkable cell within 2 m'); else spawnCheck('entry', f[0], f[1]); }
for (const [id, v] of views) {
  const f = nav.nearestFree(v.pos[0], v.pos[1], 1.5);
  if (!f) { report('unreachable', 'view', v.pos[0], v.pos[1], `view ${id}: no walkable cell within 1.5 m (room button does nothing useful)`); continue; }
  spawnCheck(`view ${id} (jump)`, f[0], f[1]);
}

// ------------------------------------------------------------------ path grid soundness + reachability
const G = nav.G;
let freeCells = 0;
for (let k = 0; k < G.gw * G.gh; k++) {
  if (G.blocked[k]) continue;
  freeCells++;
  const [x, y] = G.cellPos(k);
  for (const i of near(x, y)) { const s = solids[i]; if (solidInside(x, y, s)) report(clsOf(s), s.kind, x, y, `path grid: walkable cell inside ${s.kind} ${s.id} (tap-to-walk can put you there)`, s.id); }
  if (SLABS && !onSlab(x, y)) report('outside', 'slab', x, y, 'path grid: walkable cell off the floor slab');
}
const rooms = {};
for (const r of plan.rooms) {
  let n = 0;
  for (const q of r.rects) for (let y = q[1] + 0.05; y < q[3]; y += 0.1) for (let x = q[0] + 0.05; x < q[2]; x += 0.1) if (G.free(x, y)) n++;
  rooms[r.id] = { free_m2: Math.round(n * 0.01 * 100) / 100 };
  if (n * 0.01 < 0.3) {
    const q = r.rects.reduce((a, b) => ((b[2] - b[0]) * (b[3] - b[1]) > (a[2] - a[0]) * (a[3] - a[1]) ? b : a));
    report('unreachable', 'room', (q[0] + q[2]) / 2, (q[1] + q[3]) / 2, `room ${r.id} (${r.name}): ${(n * 0.01).toFixed(2)} m2 reachable from the entry`, r.id);
  }
}
// walk the route from the entry to every view, frame by frame
if (entry) {
  const f0 = nav.nearestFree(entry[0], entry[1], 2.0);
  for (const [id, v] of views) {
    if (!f0 || rooms[id]?.free_m2 < 0.3) continue;
    const goal = nav.nearestFree(v.pos[0], v.pos[1], 1.5);
    if (!goal) continue;
    const st = { x: f0[0], y: f0[1], level: 'g', onStair: false };
    const route = nav.route(st, { x: goal[0], y: goal[1], level: 'g' });
    if (!route) { report('unreachable', 'route', goal[0], goal[1], `no route from the entry to view ${id}`, id); continue; }
    for (const t of route) {
      let guard = 0;
      while (Math.hypot(t[0] - st.x, t[1] - st.y) >= 0.12 && guard++ < 2000) {
        const dx = t[0] - st.x, dy = t[1] - st.y, d = Math.hypot(dx, dy), sp = Math.min(d, 0.06);
        drive(st, (dx / d) * sp, (dy / d) * sp, `route to ${id}`);
      }
    }
    if (Math.hypot(st.x - goal[0], st.y - goal[1]) > 0.3) report('unreachable', 'route', st.x, st.y, `walking the route to view ${id} got stuck ${Math.hypot(st.x - goal[0], st.y - goal[1]).toFixed(2)} m short`, id);
  }
}

// ------------------------------------------------------------------ doors
const doors = [];
for (const d of plan.doors) {
  const [x0, y0, x1, y1] = d.rect, horiz = x1 - x0 >= y1 - y0, width = horiz ? x1 - x0 : y1 - y0;
  const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2, deep = horiz ? y1 - y0 : x1 - x0;
  // clear width: the opening minus what an open leaf (4 cm board at the hinge jamb) takes
  let clear = width;
  if (d.state !== 'closed') {
    const h = d.hinge, inOpen = horiz ? h[0] > x0 - 0.1 && h[0] < x1 + 0.1 : h[1] > y0 - 0.1 && h[1] < y1 + 0.1;
    if (inOpen) clear = width - 0.04;
  }
  const rec = { id: d.id, width: Math.round(width * 1000) / 1000, clear: Math.round(clear * 1000) / 1000, state: d.state, passable: null };
  if (d.state === 'closed') { rec.passable = false; doors.push(rec); continue; }
  if (clear < 0.8) report('door', 'narrow', cx, cy, `door ${d.id}: clear width ${clear.toFixed(2)} m < 0.8 m`, d.id);
  // straight through, both ways, from 0.25 m past the walker radius on each side
  const off = deep / 2 + R + 0.25, ux = horiz ? 0 : 1, uy = horiz ? 1 : 0;
  let pass = false, tried = 0;
  const far = deep / 2 + R + 0.05, outer = SLABS && (!onSlab(cx + ux * far, cy + uy * far) || !onSlab(cx - ux * far, cy - uy * far));
  rec.exterior = !!outer;                               // a door on the slab edge: the house ends there (no stepping off the plinth)
  for (const sgn of outer ? [] : [1, -1]) {
    const sx = cx - ux * off * sgn, sy = cy - uy * off * sgn;
    if (!standable(sx, sy)) continue;
    tried++;
    const st = pushFrom(sx, sy, ux * sgn, uy * sgn, 2 * off, 0.03, `door ${d.id}`);
    if ((st.x - cx) * ux * sgn + (st.y - cy) * uy * sgn > deep / 2 + 0.05) pass = true;
  }
  rec.passable = tried ? pass : null;
  if (tried && !pass) report('door', 'blocked', cx, cy, `door ${d.id}: a straight walk through the opening is stopped (leaf, furniture or a wall in the way)`, d.id);
  // the open leaf must swing inside a room, not through a wall
  if (d.state !== 'closed') {
    const [hx, hy] = d.hinge, [lx, ly] = d.leaf_end, mx = hx + (lx - hx) * 0.6, my = hy + (ly - hy) * 0.6;
    for (const s of solids) if (s.kind === 'wall' && inside(mx, my, s.r, 0.005)) report('door', 'leaf', mx, my, `door ${d.id}: open leaf drawn through wall ${s.id}`, d.id);
  }
  doors.push(rec);
}

// ------------------------------------------------------------------ stairs (one-floor houses: blocked flights)
const stairs = [];
if (generic) for (const st of plan.stairs || []) for (const run of (climbIds.has(st.id.replace(/_landing$/, '')) ? [] : st.runs)) {
  const r = run.rect, segs = nav.ground;
  const edges = [[r[0], r[1], r[2], r[1]], [r[2], r[1], r[2], r[3]], [r[2], r[3], r[0], r[3]], [r[0], r[3], r[0], r[1]]];
  const closed = edges.every((e) => segs.some((s) => Math.abs(s[0] - e[0]) < 1e-3 && Math.abs(s[1] - e[1]) < 1e-3 && Math.abs(s[2] - e[2]) < 1e-3 && Math.abs(s[3] - e[3]) < 1e-3));
  stairs.push({ id: `${st.id}/${run.id}`, mode: closed ? 'blocked' : 'open', h0: run.h0, h1: run.h1 });
  if (!closed) report('stair', 'open', (r[0] + r[2]) / 2, (r[1] + r[3]) / 2, `stair ${st.id}/${run.id}: not closed in the collision and the viewer has no heights for it (walk into a hole or float)`, st.id);
}

// ------------------------------------------------------------------ the climbable stair and the roof terrace
// Everything is driven through Nav.move / Nav.route as main.js does it. Checked: a route from every room's view up to the terrace
// and back is walked step by step (arrives, never inside a wall, the well, the parapet or the stair head); random walkers on
// the treads and on the terrace; height never jumps more than two risers in a frame, stays between the floor and the terrace;
// pushes into every parapet and stair head wall from the terrace side; the terrace is one connected area.
const CL = nav.cl, UP = nav.up;
let climb = null;
if (CL && UP) {
  const roof = plan.roof_slabs, box = CL.box, well = CL.well || null;
  const onRoof = (x, y) => roof.some((q) => x >= q[0] - 1e-6 && x <= q[2] + 1e-6 && y >= q[1] - 1e-6 && y <= q[3] + 1e-6);
  const tsol = [...UP.parapet.rects.map((r) => ({ id: 'parapet', r })),
    ...UP.head.walls.filter((w) => w.z1 > UP.z + BODY[0] && w.z0 < UP.z + BODY[1]).map((w) => ({ id: 'stair head wall', r: w.rect }))];
  climb = { steps: 0, max_jump_m: 0, routes_up: 0, routes_down: 0, treads: CL.treads.length, riser_cm: Math.round(CL.riser * 1000) / 10 };
  const driveC = (st, dx, dy, probe) => {
    const az = nav.height(st.x, st.y, st), lv = st.level;
    nav.move(st, dx, dy); climb.steps++;
    const z = nav.height(st.x, st.y, st), dz = Math.abs(z - az);
    if (st.level === lv) climb.max_jump_m = Math.max(climb.max_jump_m, dz);
    if (st.level === 'u') {
      for (const t of tsol) if (inside(st.x, st.y, t.r)) report('leak', 'terrace', st.x, st.y, `${probe}: walker centre inside the ${t.id} on the terrace`, t.id);
      if (!onRoof(st.x, st.y)) report('outside', 'slab', st.x, st.y, `${probe}: walker left the roof slab`);
    } else if (st.onStair) {
      if (well && inside(st.x, st.y, well)) report('stair', 'well', st.x, st.y, `${probe}: walker centre in the well between the flights`, 'well');
      if (!inside(st.x, st.y, box, -0.05)) report('stair', 'box', st.x, st.y, `${probe}: walker on the stair outside its box`, 'box');
    }
    if (dz > 2 * CL.riser + 0.03 && st.level === lv) report('stair', 'jump', st.x, st.y, `${probe}: height jumps ${dz.toFixed(2)} m in one frame`, 'jump');
    if (z < -0.01 || z > UP.z + 0.01) report('stair', 'range', st.x, st.y, `${probe}: height ${z.toFixed(2)} m is outside the floor .. terrace range`, 'range');
  };
  const walkRoute = (st, route, probe) => {
    for (const t of route) {
      let guard = 0;
      while (Math.hypot(t[0] - st.x, t[1] - st.y) >= 0.12 && guard++ < 3000) {
        const dx = t[0] - st.x, dy = t[1] - st.y, d = Math.hypot(dx, dy), sp = Math.min(d, 0.06);
        const bx = st.x, by = st.y;
        driveC(st, (dx / d) * sp, (dy / d) * sp, probe);
        if (Math.hypot(st.x - bx, st.y - by) < sp * 0.05 && guard > 50) return false;
      }
    }
    return true;
  };
  // 1. up and down from every room's view (and the entry)
  const tv = UP.views && UP.views.terrace ? UP.views.terrace.pos : UP.exit_point;
  const tg = nav.nearestFree(tv[0], tv[1], 1.5, 'u');
  if (!tg) report('unreachable', 'terrace', tv[0], tv[1], 'terrace: no walkable cell near its view');
  const spots = [...(entry ? [['entry', entry]] : []), ...views.map(([id, v]) => [id, v.pos])];
  for (const [id, pos] of spots) {
    const f = nav.nearestFree(pos[0], pos[1], 1.5);
    if (!f || !tg || (id !== 'entry' && rooms[id]?.free_m2 < 0.3)) continue;
    const st = { x: f[0], y: f[1], level: 'g', onStair: false };
    const up = nav.route(st, { x: tg[0], y: tg[1], level: 'u' });
    if (!up) { report('unreachable', 'climb', f[0], f[1], `no route from ${id} up to the terrace`, `up ${id}`); continue; }
    const ok = walkRoute(st, up, `up from ${id}`);
    if (!ok || st.level !== 'u' || Math.hypot(st.x - tg[0], st.y - tg[1]) > 0.3) { report('unreachable', 'climb', st.x, st.y, `walking up from ${id} ends ${st.level}${st.onStair ? ' on the stair' : ''} ${Math.hypot(st.x - tg[0], st.y - tg[1]).toFixed(2)} m from the terrace spot`, `up ${id}`); continue; }
    climb.routes_up++;
    const down = nav.route(st, { x: f[0], y: f[1], level: 'g' });
    if (!down) { report('unreachable', 'climb', st.x, st.y, `no route from the terrace down to ${id}`, `down ${id}`); continue; }
    const ok2 = walkRoute(st, down, `down to ${id}`);
    if (!ok2 || st.level !== 'g' || st.onStair || Math.hypot(st.x - f[0], st.y - f[1]) > 0.3) { report('unreachable', 'climb', st.x, st.y, `walking down to ${id} ends ${st.level}${st.onStair ? ' on the stair' : ''} ${Math.hypot(st.x - f[0], st.y - f[1]).toFixed(2)} m from the spot`, `down ${id}`); continue; }
    climb.routes_down++;
  }
  // 2. random walkers: on the treads (both ways), at the foot, on the terrace at the door and at the view
  let r2 = (SEED * 7 + 1) >>> 0;
  const rnd2 = () => { r2 = (r2 + 0x6D2B79F5) >>> 0; let t = r2; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
  const mid = (a, b) => [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
  const starts2 = [['foot', { x: CL.E[0], y: CL.E[1], level: 'g', onStair: false }],
    ['first tread', { x: CL.walk[0][0], y: CL.walk[0][1] + 0.0, level: 'g', onStair: true }],
    ['middle', { x: CL.walk[Math.floor(CL.walk.length / 2)][0], y: CL.walk[Math.floor(CL.walk.length / 2)][1], level: 'g', onStair: true }],
    ['top tread', { x: CL.walk[CL.walk.length - 1][0], y: CL.walk[CL.walk.length - 1][1], level: 'g', onStair: true }],
    ['stair head door', { x: CL.X[0], y: CL.X[1], level: 'u', onStair: false }]];
  if (tg) starts2.push(['terrace view', { x: tg[0], y: tg[1], level: 'u', onStair: false }]);
  for (const [label, s0] of starts2) {
    for (let w = 0; w < WALKERS * 3; w++) {
      const st = { ...s0 };
      let dir = rnd2() * Math.PI * 2, left = 0, step = 0.05;
      for (let i = 0; i < FRAMES; i++) {
        if (left-- <= 0) { dir = rnd2() * Math.PI * 2; left = 20 + Math.floor(rnd2() * 120); step = STEPS[Math.floor(rnd2() * 3)]; }
        const bx = st.x, by = st.y;
        driveC(st, Math.cos(dir) * step, Math.sin(dir) * step, `random on the stair/terrace from ${label}`);
        if (Math.hypot(st.x - bx, st.y - by) < step * 0.3 && rnd2() < 0.3) dir += (rnd2() - 0.5) * 0.6;
      }
    }
  }
  // 3. pushes into the parapet and the stair head from the terrace
  for (const t of tsol) {
    const [x0, y0, x1, y1] = t.r, sidesT = [[x0, y0, x1, y0, 0, -1], [x1, y0, x1, y1, 1, 0], [x1, y1, x0, y1, 0, 1], [x0, y1, x0, y0, -1, 0]];
    const thick = Math.max(x1 - x0, y1 - y0);
    for (const [ax, ay, bx, by, nx, ny] of sidesT) {
      const L = Math.hypot(bx - ax, by - ay), n = Math.max(1, Math.round(L / 0.3));
      for (let i = 0; i <= n; i++) {
        const q = i / n, px = ax + (bx - ax) * q + nx * (R + 0.03), py = ay + (by - ay) * q + ny * (R + 0.03);
        if (!nav.U.free(px, py)) continue;                        // a start on the terrace's walkable cells only
        for (const a of [0, 35, -35]) {
          const c = Math.cos((a * Math.PI) / 180), sn = Math.sin((a * Math.PI) / 180), ux = -(nx * c - ny * sn), uy = -(nx * sn + ny * c);
          for (const step of STEPS) { const st = { x: px, y: py, level: 'u', onStair: false }; for (let k = 0; k < Math.ceil((thick + 2 * R + 0.4) / step); k++) driveC(st, ux * step, uy * step, 'push on the terrace'); }
        }
      }
    }
  }
  // 4. the terrace is one connected area, and large enough to stand on
  const U = nav.U; let free = 0;
  for (let k = 0; k < U.gw * U.gh; k++) if (!U.blocked[k]) free++;
  climb.terrace_free_m2 = Math.round(free * U.cell * U.cell * 100) / 100;
  if (climb.terrace_free_m2 < 4) report('unreachable', 'terrace', tv[0], tv[1], `terrace: only ${climb.terrace_free_m2} m2 to walk on`, 'terrace area');
  // 5. nothing solid above the treads: the slab is open over the stair box and the stair head's roof is 2 m above the top tread
  const topZ = CL.treads.reduce((m, t) => Math.max(m, t.z), 0);
  if (UP.head.z1 - topZ < 2.0) report('stair', 'headroom', box[0], box[1], `stair head: only ${(UP.head.z1 - topZ).toFixed(2)} m above the top tread`, 'headroom');
  for (const t of CL.treads) for (const p of t.poly) if (!(UP.opening[0] - 1e-3 <= p[0] && p[0] <= UP.opening[2] + 1e-3 && UP.opening[1] - 1e-3 <= p[1] && p[1] <= UP.opening[3] + 1e-3)) report('stair', 'opening', p[0], p[1], `tread ${t.n} reaches outside the stairwell opening in the roof slab`, `opening ${t.n}`);
  climb.max_jump_m = Math.round(climb.max_jump_m * 1000) / 1000;
}

// ------------------------------------------------------------------ out
const cls = ['leak', 'inside', 'ghost', 'outside', 'camera', 'spawn', 'door', 'stair', 'unreachable'];
const out = {
  plan: planPath, generic, radius: R, camera_need_m: Math.round(CAM_NEED * 1000) / 1000,
  min_eye_to_wall_m: Math.round(minWall * 1000) / 1000, min_eye_to_wall_at: minWallAt,
  probes: { ...counts, frames }, solids: solids.length, free_cells: freeCells,
  counts: Object.fromEntries(cls.map((c) => [c, findings.filter((f) => f.class === c).length])),
  rooms, doors, stairs, climb, findings, seconds: (Date.now() - t0) / 1000,
};
const txt = JSON.stringify(out, null, 1);
if (opt('--out')) fs.writeFileSync(opt('--out'), txt); else console.log(txt);
