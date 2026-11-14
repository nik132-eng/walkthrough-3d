// Headless check of the viewer at phone width: load time, screenshots, collision, stairs, routes.
// usage: node tools/test_viewer.mjs URL [outPrefix]
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright-core';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const url = process.argv[2] || 'http://localhost:5199/';
const prefix = process.argv[3] || path.join(ROOT, 'docs/live');
const plan = JSON.parse(fs.readFileSync(path.join(ROOT, 'data/plan.json'), 'utf8'));
const R = plan.meta.radius;

const browser = await chromium.launch({ channel: 'chrome', headless: true, args: ['--use-angle=metal', '--enable-gpu', '--ignore-gpu-blocklist'] });
const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true,
  userAgent: 'Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Mobile Safari/537.36' });
const page = await ctx.newPage();
const errors = [];
page.on('pageerror', (e) => errors.push(String(e)));
page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
let bytes = 0;
page.on('response', async (r) => { try { const b = await r.body(); bytes += b.length; } catch { /* redirected or aborted */ } });

const t0 = Date.now();
await page.goto(url, { waitUntil: 'domcontentloaded' });
await page.waitForFunction(() => window.__tour && window.__tour.ready, null, { timeout: 90000 });
const tReady = Date.now() - t0;
await page.waitForTimeout(6500);                       // let full-quality lightmaps arrive, hint fade out
await page.screenshot({ path: `${prefix}-phone-390.png` });

const T = (fn, ...a) => page.evaluate(([f, args]) => window.__tour[f](...args), [fn, a]);
const results = [];
const check = (name, pass, detail) => { results.push({ name, pass, detail }); console.log(pass ? 'PASS' : 'FAIL', name, JSON.stringify(detail)); };

// 1. walk into a solid wall (bedroom/living wall, from the living room side)
const wall = plan.walls.find((w) => w.id === 'bed_liv').rect;
await T('teleport', wall[2] + 0.9, 2.2, 0);
let p = await T('push', -1, 0, 2.5);
check('wall stops the walker', p.x >= wall[2] + R - 0.02, { wallFace: wall[2], endedAt: +p.x.toFixed(3) });

// 2. walk into the closed outer door (north door D2)
const door = plan.doors.find((d) => d.id === 'd_north').rect;
await T('teleport', (door[0] + door[2]) / 2, 1.2, 0);
p = await T('push', 0, -1, 2.5);
check('closed outer door stops the walker', p.y >= door[3] + R - 0.02, { doorFace: door[3], endedAt: +p.y.toFixed(3) });

// 3. an open room door lets you through (lobby -> bedroom)
const bd = plan.doors.find((d) => d.id === 'd_bed').rect;
await T('teleport', (bd[0] + bd[2]) / 2 - 0.1, bd[3] + 0.8, 0);
p = await T('push', 0, -1, 2.0);
check('open bedroom door is a real gap', (await T('room')) === 'bedroom', { endedAt: [+p.x.toFixed(2), +p.y.toFixed(2)] });

// 4. furniture blocks (living room sofa, approached from the TV side)
const sofa = plan.furniture.find((f) => f.id === 'liv_sofa');
await T('teleport', sofa.x - sofa.w / 2 + 0.2, sofa.y - sofa.d / 2 - 0.7, 0);
p = await T('push', 0, 1, 2.0);
check('sofa stops the walker', p.y <= sofa.y - sofa.d / 2 - R + 0.02, { sofaFront: +(sofa.y - sofa.d / 2).toFixed(3), endedAt: +p.y.toFixed(3) });

// 5. sliding: pushing diagonally into a wall still moves along it
await T('teleport', wall[2] + 0.5, 1.2, 0);
p = await T('push', -1, 1, 1.5);
check('slides along a wall', p.y > 1.8 && p.x >= wall[2] + R - 0.02, { endedAt: [+p.x.toFixed(2), +p.y.toFixed(2)] });

// 6. stairs: walking onto the lower flight raises the eye height smoothly
const lo = plan.stairs[0].runs[0].rect;
await T('teleport', lo[2] + 0.5, (lo[1] + lo[3]) / 2, 0);
p = await T('push', -1, 0, 1.2);
await page.waitForTimeout(700);
const h = await page.evaluate(() => window.__tour.state.h);
check('stair works as a ramp', p.onStair && h > 0.2, { onStair: p.onStair, eyeRise: +h.toFixed(2) });
await T('push', 1, 0, 2.0);
check('can walk back off the stair', !(await page.evaluate(() => window.__tour.state.onStair)), {});

// 7. every room can be reached on foot from the living room
await T('teleport', plan.views.living.pos[0], plan.views.living.pos[1], 0);
const unreachable = [];
for (const [id, v] of Object.entries(plan.views)) {
  const r = await T('route', v.pos[0], v.pos[1]);
  if (!r) unreachable.push(id);
}
check('every room reachable on foot', unreachable.length === 0, { unreachable });

// 8. views + rough frame rate (desktop GPU in headless Chrome, so only indicative)
await page.evaluate(() => { location.hash = ''; });
for (const id of ['living', 'kitchen', 'mbed']) {
  const v = plan.views[id];
  await T('teleport', v.pos[0], v.pos[1], Math.atan2(-(v.look[0] - v.pos[0]), -(v.look[1] - v.pos[1])));
  await page.waitForTimeout(400);
  await page.screenshot({ path: `${prefix}-phone-${id}.png` });
}
const fps = await T('benchmark', 150);
const info = await T('info');
check('renders above 30 fps in this browser (desktop GPU, phone viewport at 2x)', fps > 30, { fps: Math.round(fps), ...info });
check('no page errors', errors.length === 0, { errors: errors.slice(0, 5) });

const summary = { url, viewport: '390x844 @2x', readyMs: tReady, transferredMB: +(bytes / 1048576).toFixed(2), results };
fs.writeFileSync(`${prefix}-test.json`, JSON.stringify(summary, null, 1));
console.log('ready in', tReady, 'ms; transferred', summary.transferredMB, 'MB');
await browser.close();
process.exit(results.every((r) => r.pass) ? 0 : 1);
