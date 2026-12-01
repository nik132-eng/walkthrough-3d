// usage: node tools/shot.mjs URL OUT.png [x y yaw level mode]  — one phone-width screenshot at a spot (dev aid)
import { chromium } from 'playwright-core';
const [url, out, x = '5.5', y = '5.77', yaw = '0.7', level = 'g', mode = 'day'] = process.argv.slice(2);
const browser = await chromium.launch({ channel: 'chrome', headless: true, args: ['--use-angle=metal', '--enable-gpu', '--ignore-gpu-blocklist'] });
const page = await (await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 })).newPage();
await page.goto(url + (mode === 'evening' ? '#m=evening' : ''), { waitUntil: 'domcontentloaded' });
await page.waitForFunction(() => window.__tour && window.__tour.ready, null, { timeout: 90000 });
await page.waitForTimeout(7000);
await page.evaluate(([x, y, yaw, level]) => window.__tour.teleport(+x, +y, +yaw, level), [x, y, yaw, level]);
await page.waitForTimeout(800);
await page.screenshot({ path: out });
if (process.env.PICK) { const [cx, cy] = process.env.PICK.split(',').map(Number); console.log(JSON.stringify(await page.evaluate(([a, b]) => window.__tour.pickAt(a, b), [cx, cy]))); }
await browser.close();
