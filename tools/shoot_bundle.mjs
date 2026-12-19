// Look at a built bundle the way a phone does, without the web app: serves viewer/dist with BUNDLE as /house/, opens it
// at 390 x 844, stands at every room's view (and the terrace's, and at the foot and head of every climbable stair), takes a
// screenshot each and reports, per shot, how dark it
// is and how much detail it has (a black, blank or one-colour frame is a failure), plus every page error.
//
// usage: node tools/shoot_bundle.mjs BUNDLE_DIR OUT_DIR [--dist viewer/dist] [--mode day|evening]
// Exit 1 when a page error happens, the house never becomes ready, or a view is black/blank. Writes OUT_DIR/report.json.
import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const require = createRequire(path.join(ROOT, 'tools/package.json'));
const { chromium } = require('playwright-core');
const sharp = require('sharp');

const args = process.argv.slice(2);
const opt = (k, d) => { const i = args.indexOf(k); return i >= 0 ? args.splice(i, 2)[1] : d; };
const dist = path.resolve(opt('--dist', path.join(ROOT, 'viewer/dist')));
const mode = opt('--mode', 'day');
const [bundle, out] = args.map((a) => path.resolve(a));
if (!bundle || !out) { console.error('usage: node tools/shoot_bundle.mjs BUNDLE_DIR OUT_DIR [--dist DIR] [--mode day|evening]'); process.exit(2); }
fs.mkdirSync(out, { recursive: true });

const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.json': 'application/json', '.glb': 'model/gltf-binary', '.ktx2': 'image/ktx2',
  '.webp': 'image/webp', '.png': 'image/png', '.wasm': 'application/wasm', '.css': 'text/css', '.svg': 'image/svg+xml' };
const server = http.createServer((req, res) => {
  const u = decodeURIComponent(new URL(req.url, 'http://x').pathname);
  const base = u.startsWith('/house/') ? bundle : dist;
  const rel = u.startsWith('/house/') ? u.slice(7) : u.slice(1) || 'index.html';
  const f = path.resolve(base, rel);
  if (!f.startsWith(base) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404); res.end(); return; }
  res.writeHead(200, { 'Content-Type': TYPES[path.extname(f)] || 'application/octet-stream' });
  fs.createReadStream(f).pipe(res);
});
await new Promise((r) => server.listen(0, '127.0.0.1', r));
const url = `http://127.0.0.1:${server.address().port}/`;

const browser = await chromium.launch({ args: ['--use-gl=angle', '--use-angle=swiftshader', '--ignore-gpu-blocklist'] });
const page = await browser.newPage({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 1 });
const errors = [];
page.on('pageerror', (e) => errors.push(String(e)));
page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
const report = { bundle, mode, shots: [], errors };
let fail = false;
try {
  await page.goto(url + (mode === 'evening' ? '#m=evening' : ''));
  await page.waitForFunction(() => window.__tour && window.__tour.ready, null, { timeout: 120000 });
  const plan = JSON.parse(fs.readFileSync(path.join(bundle, 'plan.json'), 'utf8'));
  const views = Object.entries(plan.views || {}).map(([k, v]) => [k, v]);
  for (const [k, v] of Object.entries((plan.upper && plan.upper.views) || {})) views.push([k, v]);
  // a climbable stair: at its foot looking up the flight, and at its head (terrace level) looking out of the stair head
  for (const st of plan.stairs || []) {
    const c = st.climb;
    if (!c || !c.E || !c.walk || c.walk.length < 2) continue;
    views.push([`${st.id}_foot`, { pos: c.E, look: c.walk[1].slice(0, 2), level: 'g' }]);
    if (c.X && c.exit_dir) views.push([`${st.id}_head`, { pos: c.X, look: [c.X[0] + c.exit_dir[0] * 3, c.X[1] + c.exit_dir[1] * 3], level: 'u' }]);
  }
  for (const [room, v] of views) {
    const level = v.level || 'g';
    await page.evaluate(([x, y, lx, ly, lv]) => {
      const T = window.__tour, yaw = Math.atan2(-(lx - x), -(ly - y));
      T.teleport(x, y, yaw, lv);
    }, [v.pos[0], v.pos[1], v.look[0], v.look[1], level]);
    await page.waitForTimeout(700);
    const file = path.join(out, `${room}.png`);
    await page.locator('canvas').first().screenshot({ path: file });
    const st = await sharp(file).stats();
    const mean = st.channels.slice(0, 3).reduce((a, c) => a + c.mean, 0) / 3;
    const sd = st.channels.slice(0, 3).reduce((a, c) => a + c.stdev, 0) / 3;
    const ok = mean > 25 && sd > 12;
    if (!ok) fail = true;
    report.shots.push({ room, level, file, mean: Math.round(mean), detail: Math.round(sd), ok });
    console.log(`${ok ? 'ok  ' : 'FAIL'} ${room.padEnd(14)} level ${level}  brightness ${Math.round(mean)}  detail ${Math.round(sd)}`);
  }
} catch (e) {
  fail = true; errors.push(String(e));
}
if (errors.length) { fail = true; console.log('page errors:\n  ' + errors.slice(0, 10).join('\n  ')); }
fs.writeFileSync(path.join(out, 'report.json'), JSON.stringify(report, null, 1));
await browser.close();
server.close();
console.log(`shoot_bundle: ${report.shots.length} views, ${fail ? 'FAIL' : 'PASS'} (${out})`);
process.exit(fail ? 1 : 0);
