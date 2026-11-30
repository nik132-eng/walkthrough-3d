// usage: node tools/audit_nav.mjs [plan.json]. Walkability audit with the viewer's own Nav: flood-fill from the living-room start, then report
// per room: isolated free pockets, corner reach, door reach on both sides, and named spots.
import fs from 'fs';
import { Nav } from '../viewer/src/nav.js';
const plan = JSON.parse(fs.readFileSync(process.argv[2] || new URL('../data/plan.json', import.meta.url)));
const nav = new Nav(plan);
const w = nav.gw, h = nav.gh;
const start = nav.nearestFree(...plan.views.living.pos);
const seen = new Uint8Array(w * h), q = [nav.cellOf(...start)];
seen[q[0]] = 1;
while (q.length) {
  const k = q.pop(), i = k % w, j = (k / w) | 0;
  for (const [di, dj] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
    const x = i + di, y = j + dj, n = y * w + x;
    if (x < 0 || y < 0 || x >= w || y >= h || seen[n] || nav.blocked[n]) continue;
    seen[n] = 1; q.push(n);
  }
}
const reach = (x, y) => { const i = Math.floor((x - nav.ox) / nav.cell), j = Math.floor((y - nav.oy) / nav.cell); return i >= 0 && j >= 0 && i < w && j < h && seen[j * w + i]; };
// distance from (x,y) to the nearest reached cell
const dist = (x, y) => { let bd = Infinity; for (let k = 0; k < w * h; k++) if (seen[k]) { const [cx, cy] = nav.cellPos(k); const d = Math.hypot(cx - x, cy - y); if (d < bd) bd = d; } return bd; };
let bad = 0;
for (const r of plan.rooms) {
  let free = 0, iso = 0;
  for (const qr of r.rects) for (let y = qr[1]; y < qr[3]; y += nav.cell) for (let x = qr[0]; x < qr[2]; x += nav.cell) {
    if (!nav.free(x, y)) continue; free++; if (!reach(x, y)) iso++;
  }
  const isoA = iso * nav.cell * nav.cell;
  const corners = r.rects.flatMap((qr) => [[qr[0], qr[1]], [qr[2], qr[1]], [qr[0], qr[3]], [qr[2], qr[3]]]).map(([x, y]) => dist(x, y).toFixed(2));
  if (isoA > 0.05) bad++;
  console.log(`${r.id.padEnd(9)} free ${(free * nav.cell ** 2).toFixed(2)} m2, isolated ${isoA.toFixed(2)} m2, corner->reach m [${corners.join(' ')}]`);
}
for (const d of plan.doors) {
  const [x0, y0, x1, y1] = d.rect, cx = (x0 + x1) / 2, cy = (y0 + y1) / 2, vert = (x1 - x0) < (y1 - y0);
  const a = vert ? [cx - 0.4, cy] : [cx, cy - 0.4], b = vert ? [cx + 0.4, cy] : [cx, cy + 0.4];
  const ok = d.state === 'closed' ? 'closed' : (reach(cx, cy) && dist(...a) < 0.15 && dist(...b) < 0.15 ? 'ok' : 'BLOCKED');
  if (ok === 'BLOCKED') bad++;
  console.log(`door ${d.id.padEnd(8)} ${ok}  mid ${reach(cx, cy)} sides ${dist(...a).toFixed(2)} ${dist(...b).toFixed(2)}`);
}
const st = plan.verandah.steps.rect;
const spots = { stair_foot: nav.center.c1, verandah_step_top: [st[0] - 0.35, (st[1] + st[3]) / 2] };
for (const [k, p] of Object.entries(spots)) { const d = dist(...p); if (d > 0.15) bad++; console.log(`spot ${k.padEnd(18)} ${d < 0.15 ? 'ok' : 'FAR'} ${d.toFixed(2)} m`); }
console.log(bad ? `FAIL ${bad}` : 'PASS');
