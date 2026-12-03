// usage: node tools/audit_nav.mjs [plan.json]. Walkability audit with the viewer's own Nav, both levels:
//  1. ground floor: flood-fill from the living-room start; per room isolated free pockets, corner reach, door reach on both sides.
//  2. named spots on the ground level (verandah steps, forecourt, plot corners) and the basement level (hall, stair, ramp, road).
//  3. routes between levels, walked step by step the way the viewer does: arrival, no stuck, no height jump over 0.25 m.
//  4. the auto tour (viewer/src/tour.js): starts at the main door, visits the views in order, ~30 s, every centimetre on walkable
//     cells and 0.34 m (half of the 0.68 m rule) from every collision segment, and Nav.move never pushes the walker back.
import fs from 'fs';
import { Nav } from '../viewer/src/nav.js';
import { planTour, clearance, TOUR } from '../viewer/src/tour.js';
const plan = JSON.parse(fs.readFileSync(process.argv[2] || new URL('../data/plan.json', import.meta.url)));
const nav = new Nav(plan);
let bad = 0;
const fail = (m) => { bad++; console.log(`FAIL ${m}`); };

// ---- ground floor rooms (G grid is already limited to what connects to the living room)
const G = nav.G;
const reach = (x, y) => G.free(x, y);
const dist = (x, y) => { let bd = Infinity; for (let k = 0; k < G.gw * G.gh; k++) if (!G.blocked[k]) { const [cx, cy] = G.cellPos(k); const d = Math.hypot(cx - x, cy - y); if (d < bd) bd = d; } return bd; };
for (const r of plan.rooms) {
  let free = 0;
  for (const qr of r.rects) for (let y = qr[1]; y < qr[3]; y += G.cell) for (let x = qr[0]; x < qr[2]; x += G.cell) if (G.free(x, y)) free++;
  const corners = r.rects.flatMap((qr) => [[qr[0], qr[1]], [qr[2], qr[1]], [qr[0], qr[3]], [qr[2], qr[3]]]).map(([x, y]) => dist(x, y).toFixed(2));
  console.log(`${r.id.padEnd(9)} free ${(free * G.cell ** 2).toFixed(2)} m2, corner->reach m [${corners.join(' ')}]`);
  if (free * G.cell ** 2 < 0.5) fail(`room ${r.id} has almost no reachable floor`);
}
for (const d of plan.doors) {
  const [x0, y0, x1, y1] = d.rect, cx = (x0 + x1) / 2, cy = (y0 + y1) / 2, vert = (x1 - x0) < (y1 - y0);
  const a = vert ? [cx - 0.4, cy] : [cx, cy - 0.4], b = vert ? [cx + 0.4, cy] : [cx, cy + 0.4];
  const ok = d.id === 'd_north' ? 'portal to the basement stair (checked by the walks below)' : d.state === 'closed' ? 'closed' : (reach(cx, cy) && dist(...a) < 0.15 && dist(...b) < 0.15 ? 'ok' : 'BLOCKED');
  if (ok === 'BLOCKED') bad++;
  console.log(`door ${d.id.padEnd(8)} ${ok}  mid ${reach(cx, cy)} sides ${dist(...a).toFixed(2)} ${dist(...b).toFixed(2)}`);
}

// ---- spots
const st = plan.verandah.steps.rect, b = plan.basement;
const gSpots = {
  stair_foot: nav.center.c1, verandah_step_top: [st[0] - 0.35, (st[1] + st[3]) / 2], step_bottom: [st[2] + 0.5, (st[1] + st[3]) / 2],
  forecourt: [15.3, 5.0], plot_east_north: [16.2, -1.5], plot_west: [-3.5, 6.0], plot_south: [7.0, 13.3], plot_north_west: [-3.5, -1.8],
  north_door_inside: [(nav.d2[0] + nav.d2[2]) / 2, nav.gEnter + 0.1],
};
const bSpots = {
  hall_corner_sw: [0.8, 10.4], hall_corner_se: [9.3, 10.6], car_side: [5.0, 8.4], tank_cover: [7.6, 2.9], stair_south_foot: [0.7, 1.2],
  stair_landing: [0.7, -0.5], stair_flight: [2.6, -0.45], platform: [5.0, -0.45], platform_door: [(nav.d2[0] + nav.d2[2]) / 2, nav.bEnter],
  ramp_mid: [8.2, -1.3], ramp_top: [8.2, -2.4], road: [8.2, -4.2], road_west: [-3.0, -4.2], road_east: [21.0, -4.2],
};
for (const [k, p] of Object.entries(gSpots)) { const d = dist(...p); if (d > 0.15) bad++; console.log(`g spot ${k.padEnd(18)} ${d < 0.15 ? 'ok' : 'FAR'} ${d.toFixed(2)} m`); }
const B = nav.B;
for (const [k, p] of Object.entries(bSpots)) { const ok = B.free(...p); if (!ok) bad++; console.log(`b spot ${k.padEnd(18)} ${ok ? 'ok' : 'BLOCKED'}`); }

// ---- walking the viewer's way
function walk(state, route, label) {
  if (!route || !route.length) { fail(`${label}: no route`); return null; }
  let at = '', prevH = nav.height(state.x, state.y, state), maxJump = 0, steps = 0, levels = new Set([state.level]);
  for (const t of route) {
    let guard = 0;
    while (Math.hypot(t[0] - state.x, t[1] - state.y) >= 0.12 && guard++ < 1500) {
      const dx = t[0] - state.x, dy = t[1] - state.y, d = Math.hypot(dx, dy), sp = Math.min(d, 0.04);
      const bx = state.x, by = state.y, bl = state.level;
      nav.move(state, (dx / d) * sp, (dy / d) * sp);
      const h = nav.height(state.x, state.y, state);
      if (bl === state.level && Math.abs(h - prevH) > maxJump) { maxJump = Math.abs(h - prevH); at = `(${state.x.toFixed(2)}, ${state.y.toFixed(2)}) ${state.level}`; }
      prevH = h; steps++; levels.add(state.level);   // the door switch changes level and floor in one step; prevH follows it
      if (Math.hypot(state.x - bx, state.y - by) < sp * 0.25 && bl === state.level) { guard += 40; }
    }
    if (guard >= 1500) { fail(`${label}: stuck at (${state.x.toFixed(2)}, ${state.y.toFixed(2)}) level ${state.level} heading to (${t[0].toFixed(2)}, ${t[1].toFixed(2)})`); return null; }
  }
  const ok = maxJump < 0.12;
  console.log(`walk ${label.padEnd(30)} ${ok ? 'ok' : 'JUMP'} steps ${steps} max height step ${maxJump.toFixed(3)} m at ${at}, ends ${state.level} (${state.x.toFixed(2)}, ${state.y.toFixed(2)}) h ${nav.height(state.x, state.y, state).toFixed(2)}`);
  if (!ok) bad++;
  return state;
}
const living = plan.views.living.pos;
const go = (from, target, label) => { const s = { x: from[0], y: from[1], level: from[2] || 'g', onStair: false }; const end = walk(s, nav.route(s, target), label); if (end && Math.hypot(end.x - target.x, end.y - target.y) > 0.4) fail(`${label}: ended ${Math.hypot(end.x - target.x, end.y - target.y).toFixed(2)} m from the target`); return end; };
go([...living], { x: 15.3, y: 5.0, level: 'g' }, 'living -> forecourt (steps)');
go([15.3, 5.0, 'g'], { x: living[0], y: living[1], level: 'g' }, 'forecourt -> living');
go([...living], { x: 3.0, y: 8.0, level: 'b' }, 'living -> basement hall');
go([3.0, 8.0, 'b'], { x: living[0], y: living[1], level: 'g' }, 'basement hall -> living');
go([3.0, 8.0, 'b'], { x: 8.2, y: -4.2, level: 'b' }, 'hall -> ramp -> road');
go([8.2, -4.2, 'b'], { x: 5.0, y: -0.45, level: 'b' }, 'road -> platform (via hall, stair)');
go([15.3, 5.0, 'g'], { x: 8.2, y: -4.2, level: 'b' }, 'forecourt -> road (through the house)');

// ---- the auto tour
{
  const tour = planTour(plan, nav);
  if (!tour) fail('tour: no route through the rooms');
  else {
    const ids = Object.keys(plan.views), door = plan.doors.find((d) => d.id === 'd_main').rect, cx = (door[0] + door[2]) / 2, cy = (door[1] + door[3]) / 2;
    const st = tour.stops;
    console.log(`tour ${st.length - 1} rooms, ${tour.length.toFixed(1)} m in ${tour.duration.toFixed(1)} s, cruise ${tour.speed.toFixed(2)} m/s: ${st.map((s) => `${s.id} ${s.t.toFixed(1)}s`).join(', ')}`);
    if (tour.skipped.length) fail(`tour: cannot reach the view of ${tour.skipped.join(', ')}`);
    if (!tour.strict) fail('tour: the relaxed path was refused, the plain route is flown');
    if (Math.hypot(st[0].x - cx, st[0].y - cy) > 0.1) fail(`tour: starts ${Math.hypot(st[0].x - cx, st[0].y - cy).toFixed(2)} m from the main door`);
    if (st.slice(1).map((s) => s.id).join() !== ids.join()) fail(`tour: rooms ${st.slice(1).map((s) => s.id).join()} are not the views in order ${ids.join()}`);
    for (const s of st.slice(1)) {
      const v = plan.views[s.id], off = Math.hypot(s.x - v.pos[0], s.y - v.pos[1]), r = nav.roomAt(s.x, s.y, 'g');
      if (off > 0.5 || !r || r.id !== s.id) fail(`tour: stop ${s.id} is ${off.toFixed(2)} m from its view, in ${r ? r.id : 'no room'}`);
    }
    if (Math.abs(tour.duration - TOUR.seconds) > 2) fail(`tour: lasts ${tour.duration.toFixed(1)} s, not about ${TOUR.seconds} s`);
    // every centimetre of the path: walkable cell, and the 0.68 m rule with exact distances
    const P = tour.path;
    let n = 0, minC = Infinity, at = null, blocked = 0, below = 0;
    for (let i = 1; i < P.x.length; i++) {
      const m = Math.max(1, Math.ceil((P.s[i] - P.s[i - 1]) / 0.01));
      for (let j = 1; j <= m; j++) {
        const x = P.x[i - 1] + ((P.x[i] - P.x[i - 1]) * j) / m, y = P.y[i - 1] + ((P.y[i] - P.y[i - 1]) * j) / m, c = clearance(nav, x, y);
        n++;
        if (c < minC) { minC = c; at = [x, y]; }
        if (c < TOUR.rule) below++;
        if (!nav.free(x, y)) blocked++;
      }
    }
    console.log(`tour path ${n} points at 1 cm: ${blocked} off the walkable cells, ${below} closer than ${TOUR.rule} m to a wall or furniture, nearest ${minC.toFixed(3)} m at (${at[0].toFixed(2)}, ${at[1].toFixed(2)})`);
    if (blocked) fail(`tour: ${blocked} points are not on walkable cells`);
    if (below) fail(`tour: ${below} points break the 0.68 m rule, nearest ${minC.toFixed(3)} m`);
    // flown the viewer's way: the camera at 25 ms steps, each one a Nav.move from the last; a wall or piece of furniture would push the walker back
    const w = { x: st[0].x, y: st[0].y, level: 'g', onStair: false };
    let dev = 0, vmax = 0, turn = 0, prev = tour.at(0), labels = [], last = null;
    for (let t = 0.025; t < tour.duration + 0.025; t += 0.025) {
      const c = tour.at(Math.min(t, tour.duration));
      nav.move(w, c.x - w.x, c.y - w.y);
      dev = Math.max(dev, Math.hypot(w.x - c.x, w.y - c.y));
      vmax = Math.max(vmax, Math.hypot(c.x - prev.x, c.y - prev.y) / 0.025);
      turn = Math.max(turn, Math.abs(Math.atan2(Math.sin(c.yaw - prev.yaw), Math.cos(c.yaw - prev.yaw))) / 0.025);
      const r = nav.roomAt(c.x, c.y, 'g');
      if (r && r.id !== last) { last = r.id; labels.push(r.id); }
      prev = c;
    }
    console.log(`tour walk (Nav.move, 25 ms steps): pushed back by at most ${dev.toFixed(4)} m, level ${w.level}, peak speed ${vmax.toFixed(2)} m/s, fastest turn ${turn.toFixed(1)} rad/s, ${labels.length} room labels: ${labels.join(' > ')}`);
    if (dev > 1e-6 || w.level !== 'g' || w.onStair) fail(`tour: the walker was pushed back by ${dev.toFixed(4)} m or left the ground floor`);
    if (vmax > TOUR.vmax + 0.05) fail(`tour: peak speed ${vmax.toFixed(2)} m/s is over ${TOUR.vmax}`);
    if (turn > TOUR.turn + 0.1) fail(`tour: the camera turns ${turn.toFixed(1)} rad/s, over ${TOUR.turn}`);
    for (const s of st) {                                            // resting in a stop, the camera looks along the stop's view
      const c = tour.at(Math.min(tour.duration, s.t + TOUR.pause / 2)), e = Math.abs(Math.atan2(Math.sin(c.yaw - s.yaw), Math.cos(c.yaw - s.yaw)));
      if (e > 0.2) fail(`tour: in ${s.id} the camera is ${(e * 57.3).toFixed(0)} degrees off its view`);
    }
    if (labels.length < 5) fail(`tour: the room label changes only ${labels.length} times`);
    if (last !== st[st.length - 1].id) fail(`tour: ends in ${last}, not in ${st[st.length - 1].id}`);
  }
}
console.log(bad ? `FAIL ${bad}` : 'PASS');
process.exit(bad ? 1 : 0);
