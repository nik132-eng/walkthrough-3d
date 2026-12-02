// M5 checks for viewer/src/layout_rules.js (pure geometry, no browser):
//  1. the JS port of the 0.68 m path rule agrees with tools/check_paths.py on the designer layout and on moved layouts,
//  2. every movable piece may stay where the designer put it (except pieces whose rule failures are waived),
//  3. a chair dropped into a doorway is refused; a small legal move is accepted; a move that cuts a room off is refused.
// usage: node tools/test_layout_rules.mjs [plan.json ...]   (default: data/plan.json and viewer/public/house/plan.json)
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { LayoutRules, pathCheck, isMovable, footprint } from '../viewer/src/layout_rules.js';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const PY = process.env.PYTHON || (fs.existsSync(path.join(ROOT, '.venv/bin/python')) ? path.join(ROOT, '.venv/bin/python') : 'python3');
const files = process.argv.slice(2).length ? process.argv.slice(2) : ['data/plan.json', 'viewer/public/house/plan.json'];
let bad = 0;
const ok = (cond, msg) => { if (!cond) bad++; console.log(`${cond ? 'ok  ' : 'FAIL'} ${msg}`); };

// python check_paths on a plan with some pieces moved (their footprints written as plain rects)
function pyPaths(plan, rules, poses) {
  const moved = rules.planWith(poses);
  const tmp = path.join(os.tmpdir(), `layout-${process.pid}.json`);
  fs.writeFileSync(tmp, JSON.stringify(moved));
  const out = execFileSync(PY, ['-c', `import json,sys; sys.path.insert(0,'tools'); import check_paths as c; c.plan=json.load(open(${JSON.stringify(tmp)})); r,_=c.check(0.68); print(json.dumps(r))`], { cwd: ROOT }).toString();
  fs.unlinkSync(tmp);
  return JSON.parse(out);
}
const same = (a, b) => Object.keys(a).every((k) => a[k] === b[k]) && Object.keys(a).length === Object.keys(b).length;

for (const file of files) {
  console.log(`-- ${file}`);
  const plan = JSON.parse(fs.readFileSync(path.join(ROOT, file), 'utf8'));
  const rules = new LayoutRules(plan);
  const none = new Map();
  const js0 = pathCheck(plan, none), py0 = pyPaths(plan, rules, none);
  ok(same(js0, py0) && Object.values(js0).every(Boolean), `path rule, designer layout: JS ${JSON.stringify(js0)} matches check_paths.py`);

  const mov = plan.furniture.filter(isMovable);
  ok(mov.length >= 20, `${mov.length} movable pieces (${[...new Set(mov.map((f) => f.type))].join(', ')})`);
  const stay = mov.map((f) => [f, rules.check(f.id, { x: f.x, z: f.y, rotationY: 0 }, none)]).filter(([f, r]) => !r.ok);
  // the waivers name items as "<rule>: <id> at (...)": those pieces were already accepted where they stand
  const waived = Object.keys(JSON.parse(fs.readFileSync(path.join(ROOT, 'data/rule_waivers.json'), 'utf8'))).map((k) => k.split(': ')[1].split(' ')[0]);
  const unexpected = stay.filter(([f]) => !waived.includes(f.id));
  ok(!unexpected.length, `designer poses allowed, except the waived D2 swing pair: ${stay.map(([f, r]) => `${f.id} (${r.reason})`).join('; ') || 'none'}`);

  const chair = mov.find((f) => f.type === 'chair');
  const door = plan.doors.find((d) => d.id === 'd_bed');
  const dc = { x: (door.rect[0] + door.rect[2]) / 2, z: (door.rect[1] + door.rect[3]) / 2, rotationY: 0 };   // in the opening itself
  const r1 = rules.check(chair.id, dc, none);
  ok(!r1.ok, `${chair.id} dropped in doorway ${door.id} at (${dc.x.toFixed(2)}, ${dc.z.toFixed(2)}) refused: ${r1.reason}`);
  // the same chair just inside the main door, in the leaf's swing
  const md = plan.doors.find((d) => d.id === 'd_main'), sw = { x: md.rect[0] - 0.35, z: (md.rect[1] + md.rect[3]) / 2, rotationY: 0 };
  const r2 = rules.check(chair.id, sw, none);
  ok(!r2.ok && /door/.test(r2.reason), `${chair.id} dropped in the swing of d_main at (${sw.x.toFixed(2)}, ${sw.z.toFixed(2)}) refused: ${r2.reason}`);
  const t0 = performance.now(); for (let i = 0; i < 10; i++) rules.check(chair.id, { x: chair.x, z: chair.y, rotationY: 0 }, none);
  console.log(`     one drop check takes ${((performance.now() - t0) / 10).toFixed(1)} ms here`);
  const legal = [[0.1, 0], [-0.1, 0], [0, 0.1], [0, -0.1], [0.05, 0.05]].map(([dx, dz]) => ({ x: chair.x + dx, z: chair.y + dz, rotationY: 0 })).find((p) => rules.check(chair.id, p, none).ok);
  ok(!!legal, `${chair.id} small move accepted ${legal ? `(${legal.x.toFixed(2)}, ${legal.z.toFixed(2)})` : ''}`);
  const turned = rules.check(chair.id, { x: chair.x, z: chair.y, rotationY: Math.PI / 2 }, none);
  console.log(`     ${chair.id} turned 90 deg in place: ${turned.ok ? 'allowed' : turned.reason}`);

  // search moves of each solid movable piece across its room: some must fail on the path rule alone; JS and python agree there
  let pathFails = 0, agreed = 0, compared = 0;
  for (const f of mov.filter((g) => g.solid)) {
    const room = plan.rooms.find((r) => r.id === f.room);
    for (const q of room.rects) for (let x = q[0] + 0.2; x < q[2]; x += 0.35) for (let z = q[1] + 0.2; z < q[3]; z += 0.35) {
      const p = { x, z, rotationY: 0 };
      const r = rules.check(f.id, p, none);
      if (r.ok || !/less than 0.68 m/.test(r.reason)) continue;
      pathFails++;
      if (compared < 6) {
        compared++;
        const js = pathCheck(plan, new Map([[f.id, p]])), py = pyPaths(plan, rules, new Map([[f.id, p]]));
        if (same(js, py)) agreed++; else console.log(`     differ for ${f.id} at (${x.toFixed(2)}, ${z.toFixed(2)}): JS ${JSON.stringify(js)} PY ${JSON.stringify(py)}`);
      }
    }
  }
  ok(pathFails > 0 && agreed === compared, `path rule refuses ${pathFails} sampled drops; JS = check_paths.py on ${agreed}/${compared} of them`);
  const fp = footprint({ w: 2, d: 1 }, { x: 0, z: 0, rotationY: Math.PI / 2 });
  ok(Math.abs(fp[2] - fp[0] - 1) < 1e-9 && Math.abs(fp[3] - fp[1] - 2) < 1e-9, 'footprint of a turned piece swaps w and d');
}
console.log(bad ? `test_layout_rules: ${bad} FAILED` : 'test_layout_rules: ALL PASS');
process.exit(bad ? 1 : 0);
