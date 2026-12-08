import { readFileSync } from "node:fs";
import path from "node:path";
import { expect, request as pwRequest, test, type Page } from "@playwright/test";
import { Client } from "pg";
import { validateDoc, type PlanSrc } from "../src/lib/trace/model";

// M3: trace a tiny synthetic plan end to end on a phone-width touch screen (upload image + snap lines, scale, wall
// corners, a door, a room name, export) and check the exported plan_src.json; then the 3D preview and the API's guards.
const ADMIN = { username: "owner", password: "correct-horse-battery" };
const FIX = path.resolve("tests/fixtures");
const SLUG = "tiny-trace";
test.describe.configure({ mode: "serial" });

let houseId = "";

async function login(page: Page, u = ADMIN.username, p = ADMIN.password) {
  await page.goto("/login");
  await page.getByLabel("Username").fill(u);
  await page.getByLabel("Password").fill(p);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL("/");
}

/** Screen position of an image pixel on the editor canvas (the canvas publishes its view transform). */
async function at(page: Page, x: number, y: number) {
  const c = page.getByTestId("plan-canvas");
  const b = (await c.boundingBox())!;
  const d = await c.evaluate((el) => ({ zoom: Number(el.dataset.zoom), tx: Number(el.dataset.tx), ty: Number(el.dataset.ty) }));
  return { x: b.x + d.tx + x * d.zoom, y: b.y + d.ty + y * d.zoom };
}

test.beforeAll(async ({ browser }) => {
  const page = await (await browser.newContext()).newPage();
  await login(page);
  await page.goto("/admin");
  await page.getByLabel("Name", { exact: true }).fill("Trace House");
  await page.getByLabel("Link name (slug)").fill(SLUG);
  await page.getByRole("button", { name: "Create house" }).click();
  const link = page.locator("tr", { hasText: `${SLUG} · DRAFT` }).getByRole("link", { name: "Trace plan" });
  houseId = (await link.getAttribute("href"))!.split("/").pop()!;
  expect(houseId).toMatch(/^[a-z0-9]{20,40}$/);
});

test("trace a tiny plan at 390 px with taps: scale, walls, door, room, export", async ({ browser }) => {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, deviceScaleFactor: 2 });
  const page = await ctx.newPage();
  await login(page);
  await page.goto(`/admin/trace/${houseId}?v=1`);
  await expect(page.getByTestId("status")).toContainText("New trace for v1");
  // no horizontal scrolling at phone width
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);

  await page.getByLabel(/Plan image/).setInputFiles(path.join(FIX, "tiny-plan.png"));
  await expect(page.getByTestId("status")).toContainText("Plan image stored");
  await page.getByLabel(/Snap lines/).setInputFiles(path.join(FIX, "tiny-plan.lines.json"));
  await expect(page.getByTestId("status")).toContainText("Snap lines stored: 5 horizontal, 8 vertical");

  // A tap is sent only once the canvas has stopped moving (a scroll or layout shift after fill() or a status change
  // would put it off the canvas on a slow CI runner), and it is confirmed by the "last point" line changing; a lost
  // tap is sent again, because a lost first corner turns the second corner into the first.
  const lastLine = page.getByTestId("last");
  const tap = async (x: number, y: number) => {
    for (let attempt = 0; attempt < 3; attempt++) {
      const before = await lastLine.textContent();
      let p = await at(page, x, y);
      for (let i = 0; i < 20; i++) {
        await page.waitForTimeout(50);
        const q = await at(page, x, y);
        const still = Math.abs(q.x - p.x) < 0.01 && Math.abs(q.y - p.y) < 0.01;
        p = q;
        if (still) break;
      }
      // a point below the fold is not tappable: scroll it into the middle of the viewport first (CI fonts and
      // wrapping make the page taller than on a laptop)
      const vh = page.viewportSize()!.height;
      if (p.y < 8 || p.y > vh - 8) {
        await page.evaluate((dy) => window.scrollBy(0, dy), p.y - vh / 2);
        await page.waitForTimeout(100);
        p = await at(page, x, y);
      }
      await page.touchscreen.tap(p.x, p.y);
      try { await expect(lastLine).not.toHaveText(before ?? "", { timeout: 1500 }); return; } catch { /* lost: try again */ }
    }
    throw new Error(`tap at ${x},${y} was not registered by the editor`);
  };
  // scale: the drawn dimension line is 320 px for 3.20 m; taps land a pixel or two off and snap onto the wall faces
  await expect(page.getByRole("button", { name: "Scale", exact: true })).toHaveAttribute("aria-pressed", "true");
  await tap(41.5, 45); await tap(358.6, 45);
  await page.getByLabel("Length between the points").fill("3.2");
  await page.getByRole("button", { name: "Set scale" }).click();
  await expect(page.getByTestId("status")).toContainText("Scale set: 100.00 px per metre");

  // walls: two opposite corners each, tapped up to 1.5 px off
  await page.getByRole("button", { name: "Wall", exact: true }).click();
  const walls: [number, number, number, number][] = [[40, 40, 360, 50], [40, 250, 360, 260], [40, 40, 50, 260], [350, 40, 360, 260], [200, 50, 210, 120], [200, 170, 210, 250]];
  for (const [i, r] of walls.entries()) {
    const j = i % 2 ? 1.4 : -1.2;
    await tap(r[0] + j, r[1] - j); await tap(r[2] - j, r[3] + j);
  }
  await expect(page.getByTestId("last")).toContainText("6 walls");
  // a door in the gap of the inner wall: its corners are the ends of the two wall pieces
  await page.getByRole("button", { name: "Door", exact: true }).click();
  await tap(201, 121); await tap(209, 169);
  await expect(page.getByTestId("status")).toContainText("Door d1 added");
  await page.getByRole("button", { name: "Swing side" }).click();   // open into the west room
  // a room by name
  await page.getByRole("button", { name: "Room", exact: true }).click();
  await page.getByLabel("Room name").fill("Living Room");
  await tap(52, 52); await tap(198, 248);
  await expect(page.getByTestId("status")).toContainText("Room Living Room (living_room) added");

  await page.getByRole("button", { name: /^Save/ }).click();
  await expect(page.getByTestId("status")).toContainText("Saved v1");

  await page.getByTestId("plan-canvas").screenshot({ path: "test-results/trace-390-canvas.png" });
  const [dl] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Export plan_src.json" }).click()]);
  expect(dl.suggestedFilename()).toBe("plan_src.json");
  const doc = JSON.parse(readFileSync((await dl.path())!, "utf8")) as PlanSrc;
  expect(validateDoc(doc)).toEqual([]);
  expect(doc.format).toBe("plan_src/1");
  expect(doc.px_per_m).toBeCloseTo(100, 1);
  expect(doc.origin).toEqual([40, 40]);
  expect(doc.walls.map((w) => w.rect)).toEqual(walls);              // every corner snapped back onto the drawn faces
  expect(doc.doors).toHaveLength(1);
  const d = doc.doors[0];
  expect(d).toMatchObject({ id: "d1", rect: [200, 120, 210, 170], state: "open", head: 2.1 });
  expect(d.hinge).toEqual([200, 120]);                              // hinge at the north end, on the west face
  expect(d.leaf_end).toEqual([150, 120]);                           // 0.5 m leaf swung west
  expect(doc.headers).toEqual([{ id: "hd_d1", rect: [200, 120, 210, 170], z0: 2.1, z1: 3 }]);
  expect(doc.rooms).toEqual([{ id: "living_room", name: "Living Room", written_size: "", rects: [[50, 50, 200, 250]], ceiling: 2.7, floor: "floor_main", label: [125, 150] }]);
  expect(doc.windows).toEqual([]);

  // the saved trace comes back after a reload
  await page.reload();
  await expect(page.getByTestId("status")).toContainText("Loaded the saved trace of v1");
  await expect(page.getByTestId("last")).toContainText("Scale 100.00 px/m · 6 walls · 0 beams · 1 doors · 0 windows · 1 rooms");

  // 3D preview: opens at phone width, has the walls (door opening cut), turns with a one-finger drag
  await page.getByRole("button", { name: "Show 3D preview" }).click();
  const pv = page.getByTestId("preview3d");
  await expect(pv).toHaveAttribute("data-ready", "1", { timeout: 20_000 });
  expect(Number(await pv.getAttribute("data-boxes"))).toBeGreaterThanOrEqual(9);   // 6 walls + header + leaf + floor
  expect((await pv.boundingBox())!.width).toBeLessThanOrEqual(390);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await pv.scrollIntoViewIfNeeded();
  const shot1 = await pv.screenshot({ path: "test-results/trace-390-preview.png" });
  const b = (await pv.boundingBox())!;
  await page.mouse.move(b.x + b.width / 2, b.y + b.height / 2);
  await page.mouse.down(); await page.mouse.move(b.x + b.width / 2 + 80, b.y + b.height / 2, { steps: 5 }); await page.mouse.up();
  expect((await pv.screenshot()).equals(shot1)).toBe(false);       // the view turned
  await ctx.close();
});

test("trace API: admin only, same-origin JSON, size caps, schema, images by content, frozen when published, audited", async ({ baseURL, browser }) => {
  const origin = new URL(baseURL!).origin;
  const api = `/api/admin/trace/${houseId}/1`;
  const anon = await pwRequest.newContext({ baseURL });
  expect((await anon.get(api)).status()).toBe(401);
  // a viewer account cannot read or write traces, nor open the page
  const admin = await pwRequest.newContext({ baseURL });
  await admin.post("/api/login", { form: { username: ADMIN.username, password: ADMIN.password, next: "/" }, maxRedirects: 0 });
  const viewer = await pwRequest.newContext({ baseURL });
  const page = await (await browser.newContext()).newPage();
  await login(page);
  await page.goto("/admin");
  await page.getByLabel("Username").fill("tina");
  await page.getByLabel("Password (optional, 10+)").fill("a-long-password-3");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("option", { name: "tina" }).first()).toBeAttached();
  await viewer.post("/api/login", { form: { username: "tina", password: "a-long-password-3", next: "/" }, maxRedirects: 0 });
  expect((await viewer.get(api)).status()).toBe(403);
  expect((await viewer.get(`/admin/trace/${houseId}`)).status()).toBe(403);
  const good = (await (await admin.get(api)).json()).data as PlanSrc;
  expect(good.walls).toHaveLength(6);
  const put = (ctx: typeof admin, body: string, headers: Record<string, string> = {}) =>
    ctx.put(api, { data: body, headers: { Origin: origin, "Content-Type": "application/json", ...headers } });
  expect((await put(viewer, JSON.stringify(good))).status()).toBe(403);
  expect((await put(anon, JSON.stringify(good))).status()).toBe(401);
  // CSRF: missing, foreign or "null" Origin
  expect((await admin.put(api, { data: JSON.stringify(good), headers: { "Content-Type": "application/json" } })).status()).toBe(403);
  expect((await put(admin, JSON.stringify(good), { Origin: "http://evil.example" })).status()).toBe(403);
  expect((await put(admin, JSON.stringify(good), { Origin: "null" })).status()).toBe(403);
  expect((await put(admin, JSON.stringify(good), { "Content-Type": "text/plain" })).status()).toBe(415);
  expect((await put(admin, "{nope")).status()).toBe(400);
  expect((await put(admin, JSON.stringify({ ...good, walls: Array.from({ length: 1999 }, (_, i) => ({ id: `w${i}`, rect: [0, 0, 1, 1] })), pad: "x".repeat(600_000) }))).status()).toBe(413);
  for (const bad of [
    { ...good, walls: [{ id: "w1", rect: [5, 0, 1, 1] }] },                       // swapped rect
    { ...good, walls: [{ id: "<script>", rect: [0, 0, 1, 1] }] },                  // bad id
    { ...good, walls: [{ id: "w1", rect: [0, 0, 1, 1] }, { id: "w1", rect: [0, 0, 2, 2] }] },
    { ...good, extra: 1 },
    { ...good, px_per_m: -1 },
    { ...good, doors: [{ ...good.doors[0], state: "ajar" }] },
    { ...good, format: "plan_src/2" },
    [good],
  ]) expect((await put(admin, JSON.stringify(bad))).status(), JSON.stringify(bad).slice(0, 60)).toBe(400);
  expect((await (await admin.get(api)).json()).data.walls).toHaveLength(6);      // nothing bad was stored
  // bad paths
  expect((await admin.get(`/api/admin/trace/not-a-house!/1`)).status()).toBe(400);
  expect((await admin.get(`/api/admin/trace/${houseId}/0`)).status()).toBe(400);
  expect((await admin.get(`/api/admin/trace/aaaaaaaaaaaaaaaaaaaaaaaaa/1`)).status()).toBe(404);
  // images: by content, not by name or header; at most 4 MB
  const img = (body: Buffer, type = "image/png") => admin.put(`${api}/image`, { data: body, headers: { Origin: origin, "Content-Type": type } });
  expect((await img(Buffer.from("<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>"), "image/png")).status()).toBe(415);
  expect((await img(Buffer.from("<html>"), "text/html")).status()).toBe(415);
  expect((await img(Buffer.alloc(4_100_000, 1))).status()).toBe(413);
  const got = await admin.get(`${api}/image`);
  expect(got.status()).toBe(200);
  expect(got.headers()["content-type"]).toBe("image/png");
  expect(got.headers()["x-content-type-options"]).toBe("nosniff");
  expect(got.headers()["cache-control"]).toContain("no-store");
  expect((await viewer.get(`${api}/image`)).status()).toBe(403);
  // snap lines are checked and capped too
  const lines = (body: string) => admin.put(`${api}/lines`, { data: body, headers: { Origin: origin, "Content-Type": "application/json" } });
  expect((await lines(JSON.stringify({ format: "scan_lines/1", h: [[1, 2]], v: [] }))).status()).toBe(400);
  expect((await lines(JSON.stringify({ format: "other", h: [], v: [] }))).status()).toBe(400);
  expect((await lines("x".repeat(1_100_000))).status()).toBe(413);
  // publishing version 1 freezes its trace
  for (const [f, body] of [["plan.json", "{}"], ["house.glb", "glb"], ["assets.json", "{}"], ["lightmaps.json", "{}"], ["materials.json", "{}"]] as const) {
    expect((await admin.put(`/api/admin/houses/${SLUG}/versions/1/files/${f}`, { data: Buffer.from(body), headers: { Origin: origin } })).status()).toBe(200);
  }
  expect((await admin.post(`/api/admin/houses/${SLUG}/versions/1/commit`, { headers: { Origin: origin } })).status()).toBe(200);
  expect((await put(admin, JSON.stringify(good))).status()).toBe(409);
  expect((await img(readFileSync(path.join(FIX, "tiny-plan.png")))).status()).toBe(409);
  expect((await (await admin.get(api)).json()).frozen).toBe(true);
  // a new version number is open for tracing
  expect((await admin.put(`/api/admin/trace/${houseId}/2`, { data: JSON.stringify(good), headers: { Origin: origin, "Content-Type": "application/json" } })).status()).toBe(200);
  // every write is in the audit log
  const pg = new Client({ connectionString: process.env.TEST_DATABASE_URL ?? "postgresql://wt@localhost:54329/wt_test" });
  await pg.connect();
  const rows = (await pg.query(`select action from "AuditLog" where "houseId" = $1 and action like 'trace-%' order by at`, [houseId])).rows.map((r) => r.action);
  await pg.end();
  expect(rows).toEqual(expect.arrayContaining(["trace-image v1", "trace-lines v1", "trace-save v1", "trace-save v2"]));
  await page.context().close();
});
