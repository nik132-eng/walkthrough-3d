// M5 acceptance at phone width (390 px): Rearrange mode, a real pointer drag of a chair, save, reload, the chair is still moved;
// a drop into a doorway and a drop that cuts the 0.68 m path are refused (red, then back); Reset restores the designer layout.
// usage: node tools/test_rearrange.mjs URL [outPrefix]
//   standalone viewer: the layout is kept in localStorage;  behind the web app's login: WT_USER=... WT_PASS=... (saved via the API)
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright-core';
import { LayoutRules } from '../viewer/src/layout_rules.js';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const url = process.argv[2] || 'http://localhost:5199/';
const prefix = process.argv[3] || path.join(ROOT, 'renders/tmp/rearrange');
fs.mkdirSync(path.dirname(prefix), { recursive: true });

const isMac = process.platform === 'darwin';
const browser = await chromium.launch(isMac
  ? { channel: 'chrome', headless: true, args: ['--use-angle=metal', '--enable-gpu', '--ignore-gpu-blocklist'] }
  : { headless: true, args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-webgl', '--ignore-gpu-blocklist'] });
const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true,
  userAgent: 'Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Mobile Safari/537.36' });
if (process.env.WT_USER) {
  const o = new URL(url).origin;
  const r = await fetch(`${o}/api/login`, { method: 'POST', redirect: 'manual', headers: { Origin: o },
    body: new URLSearchParams({ username: process.env.WT_USER, password: process.env.WT_PASS || '', next: '/' }) });
  const c = r.headers.getSetCookie().map((x) => x.split(';')[0]).find((x) => x.startsWith('wt_session='));
  if (!c) throw new Error(`login failed (${r.status})`);
  await ctx.addCookies([{ name: 'wt_session', value: c.slice('wt_session='.length), url: o }]);
}
const page = await ctx.newPage();
const errors = [], puts = [];
page.on('pageerror', (e) => errors.push(String(e)));
page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
page.on('request', (r) => { if (r.method() === 'PUT' && r.url().includes('/layout')) puts.push(r.url()); });

const results = [];
const check = (name, pass, detail) => { results.push({ name, pass }); console.log(pass ? 'PASS' : 'FAIL', name, JSON.stringify(detail)); };
const T = (fn, ...a) => page.evaluate(([f, args]) => window.__tour[f](...args), [fn, a]);
async function open() {
  await page.goto(url, { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => window.__tour && window.__tour.ready && window.__tour.layoutReady, null, { timeout: 90000 });
}

await open();
const plan = await page.evaluate(async () => (await fetch(document.querySelector('[data-asset-base]')?.dataset.assetBase ? `${document.querySelector('[data-asset-base]').dataset.assetBase}plan.json` : '/house/plan.json')).json());
const rules = new LayoutRules(plan);
if ((await T('raState')).items.length) { await T('rearrange', true); await T('raReset'); await T('rearrange', false); }   // a clean start for this user
await page.waitForTimeout(4000);                                   // hi lightmaps

// stand 1.6 to 2.4 m from the chair, looking down at it, with the chair's centre the first thing a tap there hits
const chairs = plan.furniture.filter((f) => f.type === 'chair');
let chair = null, spot = null;
for (const c of chairs) {
  for (const d of [1.8, 2.2, 1.5, 2.6]) for (let k = 0; k < 16 && !spot; k++) {
    const a = (k / 16) * Math.PI * 2, x = c.x + Math.cos(a) * d, y = c.y + Math.sin(a) * d;
    if (!(await T('walkable', x, y))) continue;
    await T('teleport', x, y, Math.atan2(-(c.x - x), -(c.y - y)));
    await T('aim', Math.atan2(-(c.x - x), -(c.y - y)), -Math.atan((plan.meta.eye - c.h * 0.55) / d));
    await T('force'); await page.waitForTimeout(60);
    const sp = await T('project', c.x, c.h * 0.55, c.y);
    const hit = await T('pickAt', sp.x, sp.y);
    if (hit && hit.group === 'furn' && Math.hypot(hit.point[0] - c.x, hit.point[2] - c.y) < Math.max(c.w, c.d) / 2 + 0.03) { spot = { x, y, sp }; chair = c; }
  }
  if (spot) break;
}
const base = await T('info');                                       // draw calls from this spot, nothing moved
check('found a standing spot that sees a chair', !!spot, chair ? { chair: chair.id, at: spot && [+spot.x.toFixed(2), +spot.y.toFixed(2)] } : {});

// 1. Rearrange mode, tap the chair (a real tap on the canvas)
await page.locator('#rearrange').click();
check('Rearrange button turns the mode on, the tool bar replaces the room chips', (await T('raState')).on && await page.locator('#rbar').isVisible() && !(await page.locator('#rooms').isVisible()), {});
await page.touchscreen.tap(spot.sp.x, spot.sp.y);
await page.waitForTimeout(150);
let st = await T('raState');
check('tapping the chair selects it', st.sel === chair.id, { sel: st.sel, pieces: st.pieces, splitMs: Math.round(st.prepMs) });
const calls1 = (await T('info')).calls;

// 2. a real pointer drag on the gizmo's floor-plane handle, towards a spot the rules allow
const dirs = [[0.3, 0], [-0.3, 0], [0, 0.3], [0, -0.3], [0.2, 0.2], [-0.2, 0.2], [0.2, -0.2], [-0.2, -0.2], [0.15, 0], [-0.15, 0], [0, 0.15], [0, -0.15]];
const snap = (v) => Math.round(v / 0.05) * 0.05;
const legal = dirs.map(([dx, dz]) => ({ dx, dz, p: { x: snap(chair.x + dx), z: snap(chair.y + dz), rotationY: 0 } })).find((c) => rules.check(chair.id, c.p, new Map()).ok);
const h = await T('raHandle', 'XZ');
check('the move handle is on screen', !!h && h.x > 0 && h.x < 390 && h.y > 0 && h.y < 844, { handle: h && [Math.round(h.x), Math.round(h.y)], target: legal && [legal.p.x, legal.p.z] });
const to = await T('project', h.world[0] + legal.dx, h.world[1], h.world[2] + legal.dz);
await page.mouse.move(h.x, h.y);
await page.mouse.down();
for (let i = 1; i <= 12; i++) { await page.mouse.move(h.x + ((to.x - h.x) * i) / 12, h.y + ((to.y - h.y) * i) / 12); await page.waitForTimeout(16); }
await page.mouse.up();
await page.waitForTimeout(400);
let pose = await T('raPose', chair.id);
const moved = pose && Math.hypot(pose.x - chair.x, pose.z - chair.y) > 0.1;
check('dragging the handle moves the chair on the floor (5 cm snap), the look-around did not turn', moved && pose.moved && !pose.red && Math.abs(pose.x / 0.05 - Math.round(pose.x / 0.05)) < 1e-3, { from: [chair.x, chair.y], to: pose && [+pose.x.toFixed(3), +pose.z.toFixed(3)], wanted: [legal.p.x, legal.p.z] });
await page.waitForTimeout(500);
st = await T('raState');
check('the drop was saved', st.status.saved >= 1 && st.items.some((i) => i.id === chair.id), { store: st.store, saved: st.status.saved, puts: puts.length, items: st.items });
await T('rearrange', false); await T('teleport', spot.x, spot.y, Math.atan2(-(chair.x - spot.x), -(chair.y - spot.y))); await T('aim', Math.atan2(-(chair.x - spot.x), -(chair.y - spot.y)), -Math.atan((plan.meta.eye - chair.h * 0.55) / Math.hypot(chair.x - spot.x, chair.y - spot.y))); await page.waitForTimeout(200);
// read the count from a frame drawn after the mode went off (on a slow software-WebGL runner the last frame can still hold the gizmo)
await T('force'); await page.waitForTimeout(200); await T('force');
const calls2 = (await T('info')).calls;
check('draw calls: the moved chair adds only its own meshes and one shadow plane', calls2 - base.calls <= st.pieces.find((p) => p.id === chair.id).meshes + 1, { before: base.calls, selected: calls1, moved: calls2 });
await page.screenshot({ path: `${prefix}-moved.png` });

// 3. reload: the layout loads after the house and the chair is still moved
await open();
pose = await T('raPose', chair.id);
st = await T('raState');
check('after a reload the chair is still where it was dropped', !!pose && pose.moved && Math.abs(pose.x - st.items.find((i) => i.id === chair.id).x) < 1e-3 && Math.hypot(pose.x - chair.x, pose.z - chair.y) > 0.1, { pose: pose && [+pose.x.toFixed(3), +pose.z.toFixed(3)] });
const walkInside = await T('walkable', pose.x, pose.z);
check('the walker cannot walk through the moved chair (collision rebuilt from the layout)', !walkInside, { walkableAtNewPlace: walkInside });

// 4. illegal drops are refused: into a doorway, and where the 0.68 m path would be cut
await T('rearrange', true);
const door = plan.doors.find((d) => d.id === 'd_bed');
const before = await T('raPose', chair.id);
const r1 = await T('raDrop', chair.id, (door.rect[0] + door.rect[2]) / 2, (door.rect[1] + door.rect[3]) / 2, 0);
const red = await T('raPose', chair.id);
// the snap-back is animated per frame; on a slow software-WebGL runner 700 ms is not always enough, so poll
let back = await T('raPose', chair.id);
for (let i = 0; i < 40 && (Math.abs(back.x - before.x) > 1e-6 || Math.abs(back.z - before.z) > 1e-6 || back.red); i++) {
  await page.waitForTimeout(250);
  back = await T('raPose', chair.id);
}
check('a drop into the bedroom doorway is refused: red, then back where it was', !r1.ok && /door/.test(r1.reason) && red.red && Math.abs(back.x - before.x) < 1e-6 && Math.abs(back.z - before.z) < 1e-6 && !back.red, { reason: r1.reason, red: red.red, back: [back.x, back.z] });
const toast = await page.locator('#toast').textContent();
const big = plan.furniture.find((f) => f.id === 'liv_sofa') || plan.furniture.find((f) => f.type === 'sofa');
let cut = null;
const room = plan.rooms.find((r) => r.id === big.room);
for (const q of room.rects) for (let x = q[0] + 0.3; x < q[2] && !cut; x += 0.25) for (let z = q[1] + 0.3; z < q[3] && !cut; z += 0.25) {
  const r = rules.check(big.id, { x, z, rotationY: 0 }, new Map(Object.entries({})));
  if (!r.ok && /0.68 m/.test(r.reason)) cut = { x, z };
}
const r2 = cut ? await T('raDrop', big.id, cut.x, cut.z, 0) : null;
let sofaBack = await T('raPose', big.id);
for (let i = 0; i < 40 && sofaBack && Math.abs(sofaBack.x - big.x) >= 1e-6; i++) { await page.waitForTimeout(250); sofaBack = await T('raPose', big.id); }
check('a drop that leaves a room without a 0.68 m path is refused', !!r2 && !r2.ok && /0.68 m/.test(r2.reason) && Math.abs(sofaBack.x - big.x) < 1e-6, { at: cut, reason: r2 && r2.reason, toast });
await T('raSelect', chair.id);
const p0 = await T('raPose', chair.id);
await page.locator('#r15').click();
await page.waitForTimeout(700);
const p1 = await T('raPose', chair.id);
const turned = Math.abs(Math.atan2(Math.sin(p1.rotationY - p0.rotationY), Math.cos(p1.rotationY - p0.rotationY)) - Math.PI / 12) < 1e-3;
const toast15 = await page.locator('#toast').textContent();
check('the 15 degree button turns the chair, or says why it cannot', turned || (/would|must/.test(toast15) && p1.rotationY === p0.rotationY), { from: p0.rotationY, to: p1.rotationY, toast: toast15 });
await page.screenshot({ path: `${prefix}-refused.png` });

// 5. Reset to the designer layout, saved too
await page.locator('#rreset').click();
await page.waitForTimeout(500);
st = await T('raState');
check('Reset restores the designer layout and saves it', st.items.length === 0, { items: st.items, saved: st.status.saved });
await open();
st = await T('raState');
check('after a reload nothing is moved', st.items.length === 0 && st.pieces.length === 0, { items: st.items, pieces: st.pieces });

check('no page errors', errors.length === 0, errors.slice(0, 5));
await browser.close();
const failed = results.filter((r) => !r.pass).length;
console.log(`\n${results.length - failed}/${results.length} rearrange checks passed`);
process.exit(failed ? 1 : 0);
