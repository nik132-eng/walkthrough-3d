import { readFileSync } from "node:fs";
import path from "node:path";
import { expect, request as pwRequest, test, type APIRequestContext, type Page } from "@playwright/test";

// M5: GET/PUT /api/h/<slug>/layout. Access checks as for the house files, same-origin JSON writes, ids checked against the
// version's plan.json (movable pieces only), one layout per user, house and version.
const ADMIN = { username: "owner", password: "correct-horse-battery" };
const PW = "a-long-password-2";
const SLUG = "layout-house";
const PLAN = readFileSync(path.resolve("../../viewer/public/house/plan.json"));
test.describe.configure({ mode: "serial" });

let adminPage: Page;
let origin = "";
const asUser = async (baseURL: string, u: string, p: string) => {
  const api = await pwRequest.newContext({ baseURL });
  await api.post("/api/login", { form: { username: u, password: p, next: "/" }, maxRedirects: 0 });
  return api;
};
const url = `/api/h/${SLUG}/layout`;
const put = (api: APIRequestContext, body: unknown, headers: Record<string, string> = {}) =>
  api.put(url, { data: typeof body === "string" ? body : JSON.stringify(body), headers: { Origin: origin, "Content-Type": "application/json", ...headers } });
const chair = { id: "dn_chair_w0", x: 6.3, z: 7.35, rotationY: 0 };

test.beforeAll(async ({ browser, baseURL }) => {
  origin = new URL(baseURL!).origin;
  adminPage = await (await browser.newContext()).newPage();
  await adminPage.goto("/login");
  await adminPage.getByLabel("Username").fill(ADMIN.username);
  await adminPage.getByLabel("Password").fill(ADMIN.password);
  await adminPage.getByRole("button", { name: "Sign in" }).click();
  await expect(adminPage).toHaveURL("/");
  await adminPage.goto("/admin");
  await adminPage.getByLabel("Name", { exact: true }).fill("Layout House");
  await adminPage.getByLabel("Link name (slug)").fill(SLUG);
  await adminPage.getByRole("button", { name: "Create house" }).click();
  await expect(adminPage.getByText(`${SLUG} · DRAFT`)).toBeVisible();
  for (const u of ["dora", "eve"]) {
    await adminPage.getByLabel("Username").fill(u);
    await adminPage.getByLabel("Password (optional, 10+)").fill(PW);
    await adminPage.getByRole("button", { name: "Create account" }).click();
    await expect(adminPage.getByRole("option", { name: u }).first()).toBeAttached();
  }
  await adminPage.locator('select[name="userId"]').selectOption({ label: "dora" });
  await adminPage.locator('select[name="houseId"]').selectOption({ label: SLUG });
  await adminPage.getByRole("button", { name: "Grant" }).click();
  for (const [f, body] of [["plan.json", PLAN], ["house.glb", Buffer.from("glb")], ["assets.json", Buffer.from("{}")], ["lightmaps.json", Buffer.from("{}")], ["materials.json", Buffer.from("{}")]] as const) {
    expect((await adminPage.request.put(`/api/admin/houses/${SLUG}/versions/1/files/${f}`, { data: body })).status(), f).toBe(200);
  }
  expect((await adminPage.request.post(`/api/admin/houses/${SLUG}/versions/1/commit`)).status()).toBe(200);
});

test("layout: anonymous and no-access users are refused, reads and writes alike", async ({ baseURL }) => {
  const anon = await pwRequest.newContext({ baseURL: baseURL! });
  expect((await anon.get(url)).status()).toBe(401);
  expect((await put(anon, { version: 1, items: [chair] })).status()).toBe(401);
  const eve = await asUser(baseURL!, "eve", PW);
  expect((await eve.get(url)).status()).toBe(403);
  expect((await put(eve, { version: 1, items: [chair] })).status()).toBe(403);
  expect((await eve.get("/api/h/no-such-house/layout")).status()).toBe(403);   // a missing house looks the same
});

test("layout: a granted user saves, reads back, resets; other users do not see it", async ({ baseURL }) => {
  const dora = await asUser(baseURL!, "dora", PW);
  const page = await dora.get(`/h/${SLUG}`);
  expect(await page.text()).toContain(`data-layout-url="/api/h/${SLUG}/layout"`);
  let r = await dora.get(url);
  expect(r.status()).toBe(200);
  expect(r.headers()["cache-control"]).toContain("no-store");
  expect(await r.json()).toMatchObject({ version: 1, items: [] });
  r = await put(dora, { version: 1, items: [chair] });
  expect(r.status()).toBe(200);
  expect((await (await dora.get(url)).json()).items).toEqual([chair]);
  // the admin has their own (empty) layout for the same house
  expect((await (await adminPage.request.get(url)).json()).items).toEqual([]);
  r = await put(dora, { version: 1, items: [] });
  expect(r.status()).toBe(200);
  expect((await (await dora.get(url)).json()).items).toEqual([]);
});

test("layout: cross-site, non-JSON, oversized and malformed writes are refused", async ({ baseURL }) => {
  const dora = await asUser(baseURL!, "dora", PW);
  const ok = { version: 1, items: [chair] };
  expect((await dora.put(url, { data: JSON.stringify(ok), headers: { "Content-Type": "application/json" } })).status()).toBe(403);   // no Origin
  expect((await put(dora, ok, { Origin: "http://evil.example" })).status()).toBe(403);
  expect((await put(dora, ok, { Origin: "null" })).status()).toBe(403);
  expect((await put(dora, ok, { "Content-Type": "text/plain" })).status()).toBe(415);
  expect((await put(dora, "{not json")).status()).toBe(400);
  expect((await put(dora, { version: 1, items: [{ ...chair, pad: "x".repeat(40_000) }] })).status()).toBe(413);
  const bad = [
    { version: 1, items: [{ ...chair, id: "bd_wardrobe" }] },            // fixed piece
    { version: 1, items: [{ ...chair, id: "no_such_piece" }] },
    { version: 1, items: [{ ...chair, id: "__proto__" }] },
    { version: 1, items: [{ ...chair, x: "6.3" }] },
    { version: 1, items: [{ ...chair, x: 1e9 }] },                        // outside the plot
    { version: 1, items: [chair, chair] },                                // duplicate
    { version: 1, items: [{ ...chair, extra: 1 }] },
    { version: 1, items: {} },
    { version: "1", items: [chair] },
    { items: [chair] },
    [chair],
  ];
  for (const b of bad) expect((await put(dora, b)).status(), JSON.stringify(b).slice(0, 80)).toBe(400);
  expect((await put(dora, { version: 2, items: [chair] })).status()).toBe(409);   // not the live version
  expect((await (await dora.get(url)).json()).items).toEqual([]);              // nothing was stored
});
