// Smoke test of the viewer on ANY house bundle (a SaaS build job's output), at phone width (390 px):
//   page loads with no errors, every room chip jumps into its room, the walker can walk from the entry into every room
//   (route + pushing along it), a wall stops the walker, the auto tour starts, frame rate. Prints PASS/FAIL lines.
// usage: node tools/test_bundle.mjs URL PLAN_JSON [shotPrefix]     (CHROME=/path/to/chrome to pick a browser)
import fs from 'node:fs';
import { chromium } from 'playwright-core';

const [url = 'http://localhost:5199/', planFile, prefix] = process.argv.slice(2);
if (!planFile) { console.error('usage: node tools/test_bundle.mjs URL PLAN_JSON [shotPrefix]'); process.exit(2); }
const plan = JSON.parse(fs.readFileSync(planFile, 'utf8'));
const launch = { headless: true, args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-webgl', '--ignore-gpu-blocklist'] };
if (process.env.CHROME) launch.executablePath = process.env.CHROME;
const browser = await chromium.launch(launch);
const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true,
  userAgent: 'Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Mobile Safari/537.36' });
const page = await ctx.newPage();
const errors = [];
page.on('pageerror', (e) => errors.push(String(e)));
page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
page.on('requestfailed', (r) => errors.push(`request failed ${r.url()}`));
page.on('response', (r) => { if (r.status() >= 400) errors.push(`HTTP ${r.status()} ${r.url()}`); });

const results = [];
const check = (name, pass, detail) => { results.push({ name, pass }); console.log(pass ? 'PASS' : 'FAIL', name, JSON.stringify(detail ?? '')); };
const T = (fn, ...a) => page.evaluate(([f, args]) => window.__tour[f](...args), [fn, a]);

const t0 = Date.now();
await page.goto(url, { waitUntil: 'domcontentloaded' });
await page.waitForFunction(() => window.__tour && window.__tour.ready, null, { timeout: 90000 });
check('page ready', true, { ms: Date.now() - t0 });
await page.waitForTimeout(3000);
if (prefix) await page.screenshot({ path: `${prefix}-start.png` });

const chips = await page.$$eval('#rooms button', (bs) => bs.map((b) => b.dataset.room));
check('one room chip per room', JSON.stringify(chips) === JSON.stringify(plan.rooms.map((r) => r.id)), { chips });

for (const r of plan.rooms) {
  await page.click(`#rooms button[data-room="${r.id}"]`);
  await page.waitForTimeout(450);
  const at = await T('room');
  check(`jump into ${r.id}`, at === r.id, { at });
  if (prefix) await page.screenshot({ path: `${prefix}-${r.id}.png` });
}

// walk from the entry into every room: a route exists and following it (push along each leg) ends in the room
const entry = plan.meta.entry || Object.values(plan.views)[0].pos;
for (const r of plan.rooms) {
  await T('teleport', entry[0], entry[1], 0);
  const v = plan.views[r.id].pos;
  const route = await T('route', v[0], v[1]);
  let end = null;
  if (route && route.length) {
    for (const p of route) {
      const s = await page.evaluate(() => ({ x: window.__tour.state.x, y: window.__tour.state.y }));
      const d = Math.hypot(p[0] - s.x, p[1] - s.y);
      if (d > 1e-3) end = await T('push', p[0] - s.x, p[1] - s.y, d);
    }
  }
  const at = end ? await T('room') : null;
  check(`walk from the entry into ${r.id}`, at === r.id, { legs: route ? route.length : 0, end: end && [+end.x.toFixed(2), +end.y.toFixed(2)], at });
}

// a wall stops the walker: from the first room's view walk 6 m west/east/north/south; never leave the house slab
const H = plan.floor_slabs[0];
for (const [dx, dy] of [[-1, 0], [1, 0], [0, -1], [0, 1]]) {
  const v = plan.views[plan.rooms[0].id].pos;
  await T('teleport', v[0], v[1], 0);
  const e = await T('push', dx, dy, 15);
  check(`walls hold walking ${dx < 0 ? 'west' : dx > 0 ? 'east' : dy < 0 ? 'north' : 'south'}`, e.x > H[0] && e.x < H[2] && e.y > H[1] && e.y < H[3], { end: [+e.x.toFixed(2), +e.y.toFixed(2)] });
}

await page.click('#tour');
await page.waitForTimeout(1500);
const tour = await T('tourInfo');
check('auto tour starts', tour.on && tour.duration > 0, tour);
await T('tourStop');
await T('orbit', true);
await page.waitForTimeout(800);
if (prefix) await page.screenshot({ path: `${prefix}-orbit.png` });
check('outside view', (await T('orbitInfo')).on, null);
await T('orbit', false);
const fps = await T('benchmark', 60);
console.log('INFO fps (SwiftShader, software GL: not the phone)', fps.toFixed(1), JSON.stringify(await T('info')));
check('no page errors', errors.length === 0, errors.slice(0, 5));
await browser.close();
const bad = results.filter((r) => !r.pass);
console.log(`test_bundle: ${results.length - bad.length}/${results.length} pass`);
process.exit(bad.length ? 1 : 0);
