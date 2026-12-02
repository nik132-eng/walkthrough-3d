// Headless check of the viewer at phone width: load time, screenshots, collision, stairs, routes.
// usage: node tools/test_viewer.mjs URL [outPrefix]   (behind a login: WT_USER=... WT_PASS=... node tools/test_viewer.mjs http://host/h/house-1)
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright-core';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const url = process.argv[2] || 'http://localhost:5199/';
const prefix = process.argv[3] || path.join(ROOT, 'docs/live');
const plan = JSON.parse(fs.readFileSync(path.join(ROOT, 'data/plan.json'), 'utf8'));
const R = plan.meta.radius;

const isMac = process.platform === 'darwin';
const browser = await chromium.launch(
  isMac
    ? { channel: 'chrome', headless: true, args: ['--use-angle=metal', '--enable-gpu', '--ignore-gpu-blocklist'] }
    : { headless: true, args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-webgl', '--ignore-gpu-blocklist'] },
);
const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true,
  userAgent: 'Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Mobile Safari/537.36' });
// optional login for the multi-house app: WT_USER and WT_PASS sign in once and reuse the session cookie
if (process.env.WT_USER) {
  const o = new URL(url).origin;
  const r = await fetch(`${o}/api/login`, { method: 'POST', redirect: 'manual', headers: { Origin: o },
    body: new URLSearchParams({ username: process.env.WT_USER, password: process.env.WT_PASS || '', next: '/' }) });
  const c = r.headers.getSetCookie().map((x) => x.split(';')[0]).find((x) => x.startsWith('wt_session='));
  if (!c) throw new Error(`login failed (${r.status})`);
  await ctx.addCookies([{ name: 'wt_session', value: c.slice('wt_session='.length), url: o }]);
}
const page = await ctx.newPage();
const errors = [];
page.on('pageerror', (e) => errors.push(String(e)));
page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
const lmResp = [];
let bytes = 0;
page.on('response', async (r) => { if (/\/lm\//.test(r.url())) lmResp.push({ url: r.url().split('/lm/')[1], status: r.status() }); try { const b = await r.body(); bytes += b.length; } catch { /* redirected or aborted */ } });

const t0 = Date.now();
await page.goto(url, { waitUntil: 'domcontentloaded' });
await page.waitForFunction(() => window.__tour && window.__tour.ready, null, { timeout: 90000 });
const tReady = Date.now() - t0;
await page.waitForTimeout(6500);                       // let full-quality lightmaps arrive, hint fade out
await page.screenshot({ path: `${prefix}-phone-390.png` });

const T = (fn, ...a) => page.evaluate(([f, args]) => window.__tour[f](...args), [fn, a]);
const waitHeight = (fn, arg, timeout = 10000) => page.waitForFunction(fn, arg, { timeout }).catch(() => {});
const results = [];
const check = (name, pass, detail) => { results.push({ name, pass, detail }); console.log(pass ? 'PASS' : 'FAIL', name, JSON.stringify(detail)); };

// 1. walk into a solid wall (bedroom/living wall, from the living room side)
const wall = plan.walls.find((w) => w.id === 'bed_liv').rect;
await T('teleport', wall[2] + 0.9, 2.2, 0);
let p = await T('push', -1, 0, 2.5);
check('wall stops the walker', p.x >= wall[2] + R - 0.02, { wallFace: wall[2], endedAt: +p.x.toFixed(3) });

// 2. the north door D2 (living alcove) is open and leads down to the basement stair
const door = plan.doors.find((d) => d.id === 'd_north').rect;
await T('teleport', (door[0] + door[2]) / 2 + 0.1, 1.2, 0);
p = await T('push', 0, -1, 2.5);
check('north door leads to the basement stair', p.level === 'b' && (await T('room')) === 'bstair', { level: p.level, room: await T('room'), endedAt: [+p.x.toFixed(2), +p.y.toFixed(2)] });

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

// 8. outside: down the verandah steps, the plot wall, the forecourt
const vs = plan.verandah.steps.rect, pl = plan.site.plot;
await T('teleport', vs[0] - 0.8, (vs[1] + vs[3]) / 2, 0);
p = await T('push', 1, 0, 3.0);
await waitHeight(() => Math.abs(window.__tour.state.h + 0.6) < 0.03);
let st = await page.evaluate(() => window.__tour.state);
check('verandah steps lead down to the forecourt', p.x > vs[2] + 0.5 && Math.abs(st.h + 0.6) < 0.03 && (await T('room')) === 'outside', { x: +p.x.toFixed(2), floor: +st.h.toFixed(2), room: await T('room') });
p = await T('push', 1, 0, 8.0);
check('plot wall stops the walker', p.x <= pl[2] - plan.site.wall_side - R + 0.02, { wall: pl[2] - plan.site.wall_side, endedAt: +p.x.toFixed(2) });
await T('teleport', 8.2, -2.0, 0);
p = await T('push', 0, -1, 2.0);
check('road retaining wall stops the walker', p.y >= pl[1] + plan.site.wall_road + R - 0.02, { endedAt: +p.y.toFixed(2) });

// 9. basement: hall, stair up to the platform, the vehicle ramp to the road
const bst = plan.basement.stair;
await T('teleport', 8.5, 1.2, 0, 'b');
p = await T('push', 0, -1, 5.0);
await waitHeight(() => window.__tour.state.h > -2.75);
st = await page.evaluate(() => window.__tour.state);
check('vehicle ramp leads up to the road', p.level === 'b' && p.y < plan.basement.ramp.rect[1] + 0.2 && st.h > -2.75, { y: +p.y.toFixed(2), floor: +st.h.toFixed(2), room: await T('room') });
await T('teleport', 0.65, 2.0, 0, 'b');
p = await T('push', 0, -1, 2.6);
await T('push', 1, 0, 3.4);
await waitHeight((pz) => window.__tour.state.h > pz - 0.35 && window.__tour.state.h < pz + 0.1, bst.platform_z);
st = await page.evaluate(() => window.__tour.state);
check('basement stair climbs to the platform', p.level === 'b' && st.h > bst.platform_z - 0.35 && st.h < bst.platform_z + 0.1, { floor: +st.h.toFixed(2), platform: bst.platform_z, at: [+st.x.toFixed(2), +st.y.toFixed(2)] });
const car = plan.basement.furniture.find((f) => f.id === 'b_car');
await T('teleport', car.x - car.w / 2 - 1.5, car.y, 0, 'b');
p = await T('push', 1, 0, 3.0);
check('parked car blocks the bay', p.x <= car.x - car.w / 2 - R + 0.02, { carWest: +(car.x - car.w / 2).toFixed(2), endedAt: +p.x.toFixed(2) });
await T('teleport', 3.0, 8.0, 0, 'b');
const up = await T('route', plan.views.living.pos[0], plan.views.living.pos[1], 'g');
check('basement hall connects to the living room', !!up && up.length > 0, { waypoints: up ? up.length : 0 });
await T('teleport', plan.views.living.pos[0], plan.views.living.pos[1], 0);
const down = await T('route', 3.0, 8.0, 'b');
check('living room connects to the basement hall', !!down && down.length > 0, { waypoints: down ? down.length : 0 });
for (const [name, x, y] of [['basement', 2.6, 3.4], ['bstair', 0.7, 0.4]]) {
  await T('teleport', x, y, name === 'basement' ? -0.6 : -1.57, 'b');
  await page.waitForTimeout(500);
  await page.screenshot({ path: `${prefix}-phone-${name}.png` });
}
await T('teleport', 15.2, 3.4, 1.57);
await page.waitForTimeout(500);
await page.screenshot({ path: `${prefix}-phone-outside.png` });

// 10. outside (orbit) view: enter, drag, limits, leave, position restored
await T('teleport', plan.views.living.pos[0], plan.views.living.pos[1], 0.7);
const before = await page.evaluate(() => ({ x: window.__tour.state.x, y: window.__tour.state.y, yaw: window.__tour.state.yaw, level: window.__tour.state.level }));
await page.click('#orbit');
await page.waitForTimeout(500);
let o0 = await T('orbitInfo');
await page.mouse.move(195, 420); await page.mouse.down(); await page.mouse.move(120, 380, { steps: 8 }); await page.mouse.up();
await page.waitForTimeout(600);
let o1 = await T('orbitInfo');
check('orbit view: drag rotates the camera', o0.on && Math.hypot(o1.cam[0] - o0.cam[0], o1.cam[2] - o0.cam[2]) > 1.0, { moved: +Math.hypot(o1.cam[0] - o0.cam[0], o1.cam[2] - o0.cam[2]).toFixed(2) });
await page.mouse.move(195, 420); await page.mouse.down(); await page.mouse.move(195, 820, { steps: 8 }); await page.mouse.up();
await page.mouse.move(195, 420); await page.mouse.down(); await page.mouse.move(195, 10, { steps: 8 }); await page.mouse.up();
await page.waitForTimeout(600);
o1 = await T('orbitInfo');
check('orbit view: camera stays above ground and within 8-35 m', o1.cam[1] > 0.5 && o1.dist >= 7.9 && o1.dist <= 35.1 && o1.polar >= 0.19 && o1.polar <= 1.46, { y: +o1.cam[1].toFixed(2), dist: +o1.dist.toFixed(1), polar: +o1.polar.toFixed(2) });
check('orbit view: room label and share link', (await page.textContent('#roomname')) === 'Outside view' && /o=/.test(o1.hash), { label: await page.textContent('#roomname'), hash: o1.hash.slice(0, 60) });
await page.screenshot({ path: `${prefix}-phone-orbit.png` });
await page.click('#orbit');
await page.waitForTimeout(400);
const after = await page.evaluate(() => ({ x: window.__tour.state.x, y: window.__tour.state.y, yaw: window.__tour.state.yaw, level: window.__tour.state.level, orbit: window.__tour.state.orbit }));
check('leaving the outside view restores the walker', !after.orbit && Math.abs(after.x - before.x) < 1e-6 && Math.abs(after.y - before.y) < 1e-6 && Math.abs(after.yaw - before.yaw) < 1e-6 && after.level === before.level, { before, after });

// 10b. day and evening: both lightmap sets load, every file HTTP 200
await page.click('#mode');
await page.waitForTimeout(2500);
await page.click('#mode');
await page.waitForTimeout(500);
const groups = ['fc', 'walls', 'bsmt', 'furn', 'site'];
const want = ['day', 'evening'].flatMap((m) => groups.map((g) => `${g}_${m}.ktx2`));
const got = new Set(lmResp.filter((r) => r.status === 200).map((r) => r.url));
check('day and evening lightmaps all load (HTTP 200)', want.every((f) => got.has(f)) && lmResp.every((r) => r.status === 200), { missing: want.filter((f) => !got.has(f)), bad: lmResp.filter((r) => r.status !== 200) });

// 11. views + rough frame rate (desktop GPU in headless Chrome, so only indicative)
await page.evaluate(() => { location.hash = ''; });
for (const id of ['living', 'kitchen', 'mbed']) {
  const v = plan.views[id];
  await T('teleport', v.pos[0], v.pos[1], Math.atan2(-(v.look[0] - v.pos[0]), -(v.look[1] - v.pos[1])));
  await page.waitForTimeout(400);
  await page.screenshot({ path: `${prefix}-phone-${id}.png` });
}
const fps = await T('benchmark', process.env.CI ? 10 : 150);
const info = await T('info');
const minFps = process.env.CI ? 1 : 30;
check(`renders above ${minFps} fps in this browser (${process.env.CI ? 'CI software WebGL' : 'desktop GPU'}, phone viewport at 2x)`, fps > minFps, { fps: Math.round(fps), ...info });
check('no page errors', errors.length === 0, { errors: errors.slice(0, 5) });

const summary = { url, viewport: '390x844 @2x', readyMs: tReady, transferredMB: +(bytes / 1048576).toFixed(2), results };
fs.writeFileSync(`${prefix}-test.json`, JSON.stringify(summary, null, 1));
console.log('ready in', tReady, 'ms; transferred', summary.transferredMB, 'MB');
await browser.close();
process.exit(results.every((r) => r.pass) ? 0 : 1);
