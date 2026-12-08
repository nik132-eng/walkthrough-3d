import { expect, request as pwRequest, test, type APIRequestContext, type Page } from "@playwright/test";

const ADMIN = { username: "owner", password: "correct-horse-battery" };
const PW = "a-long-password-1";
const FILES = ["assets.json", "house.glb", "plan.json", "lightmaps.json", "materials.json"];
test.describe.configure({ mode: "serial" });

async function login(api: APIRequestContext, username: string, password: string, next = "/") {
  return api.post("/api/login", { form: { username, password, next }, maxRedirects: 0 });
}
const asUser = async (baseURL: string, u: string, p: string) => {
  const api = await pwRequest.newContext({ baseURL });
  await login(api, u, p);
  return api;
};
async function upload(admin: APIRequestContext, n: number, tag: string) {
  for (const f of FILES) {
    const r = await admin.put(`/api/admin/houses/test-house/versions/${n}/files/${f}`, { data: Buffer.from(`${tag}:${f}`) });
    expect(r.status(), f).toBe(200);
  }
  const c = await admin.post(`/api/admin/houses/test-house/versions/${n}/commit`);
  expect(c.status()).toBe(200);
}
const asset = (n: number, f = "house.glb") => `/api/h/test-house/asset/${n}/${f}`;

let adminPage: Page;
test.beforeAll(async ({ browser }) => {
  adminPage = await (await browser.newContext()).newPage();
  await adminPage.goto("/login");
  await adminPage.getByLabel("Username").fill(ADMIN.username);
  await adminPage.getByLabel("Password").fill(ADMIN.password);
  await adminPage.getByRole("button", { name: "Sign in" }).click();
  await expect(adminPage).toHaveURL("/");
});

test("admin creates a house and two users in the admin UI, grants one", async () => {
  await adminPage.goto("/admin");
  await adminPage.getByLabel("Name", { exact: true }).fill("Test House");
  await adminPage.getByLabel("Link name (slug)").fill("test-house");
  await adminPage.getByRole("button", { name: "Create house" }).click();
  await expect(adminPage.getByText("test-house · DRAFT")).toBeVisible();
  for (const u of ["alice", "bob"]) {
    await adminPage.getByLabel("Username").fill(u);
    await adminPage.getByLabel("Password (optional, 10+)").fill(PW);
    await adminPage.getByRole("button", { name: "Create account" }).click();
    await expect(adminPage.getByRole("option", { name: u }).first()).toBeAttached();
  }
  await adminPage.locator('select[name="userId"]').selectOption({ label: "alice" });
  await adminPage.locator('select[name="houseId"]').selectOption({ label: "test-house" });
  await adminPage.getByRole("button", { name: "Grant" }).click();
  await expect(adminPage.getByRole("button", { name: "Remove" })).toHaveCount(1);
});

test("access: anonymous, no-access user, granted user", async ({ baseURL }) => {
  await upload(adminPage.request, 1, "v1");
  const anon = await pwRequest.newContext({ baseURL: baseURL! });
  const page = await anon.get("/h/test-house", { maxRedirects: 0 });
  expect(page.status()).toBe(307);
  expect(page.headers().location).toContain("/login?next=%2Fh%2Ftest-house");
  expect((await anon.get(asset(1), { maxRedirects: 0 })).status()).toBe(401);

  const bob = await asUser(baseURL!, "bob", PW);
  expect((await bob.get("/h/test-house")).status()).toBe(403);
  expect((await bob.get(asset(1))).status()).toBe(403);       // a direct file URL is checked too
  expect((await bob.get("/h/no-such-house")).status()).toBe(403);   // a missing house looks the same: slugs cannot be probed
  expect((await bob.get("/admin")).status()).toBe(403);
  expect((await bob.put("/api/admin/houses/test-house/versions/9/files/a.json", { data: "x" })).status()).toBe(403);

  const alice = await asUser(baseURL!, "alice", PW);
  const html = await alice.get("/h/test-house");
  expect(html.status()).toBe(200);
  expect(await html.text()).toContain('data-asset-base="/api/h/test-house/asset/1/"');
  const f = await alice.get(asset(1));
  expect(f.status()).toBe(200);
  expect(await f.text()).toBe("v1:house.glb");
  expect(f.headers()["cache-control"]).toContain("private");
  expect((await alice.get(asset(1, "..%2Fhouse.glb"))).status()).toBe(404);   // traversal
  expect((await alice.get(asset(1, "missing.glb"))).status()).toBe(404);
});

test("a new version goes live, the old one stops serving, rollback restores it", async ({ baseURL }) => {
  await upload(adminPage.request, 2, "v2");
  const alice = await asUser(baseURL!, "alice", PW);
  expect(await (await alice.get("/h/test-house")).text()).toContain("/asset/2/");
  expect((await alice.get(asset(2))).status()).toBe(200);
  expect((await alice.get(asset(1))).status()).toBe(404);          // viewers only get the live version
  const again = await adminPage.request.put("/api/admin/houses/test-house/versions/2/files/house.glb", { data: "tamper" });
  expect(again.status()).toBe(409);                                  // committed versions never change

  await adminPage.goto("/admin");
  await adminPage.getByRole("button", { name: "Switch to v1" }).click();
  await expect(adminPage.getByRole("button", { name: "Switch to v2" })).toBeVisible();   // v1 is live again
  expect(await (await alice.get("/h/test-house")).text()).toContain("/asset/1/");
  expect((await alice.get(asset(1))).status()).toBe(200);
});

test("an expired grant stops working", async ({ baseURL }) => {
  await adminPage.goto("/admin");
  await adminPage.locator('select[name="userId"]').selectOption({ label: "bob" });
  await adminPage.locator('select[name="houseId"]').selectOption({ label: "test-house" });
  await adminPage.getByLabel("Expires (optional)").fill("2020-01-01");
  await adminPage.getByRole("button", { name: "Grant" }).click();
  await expect(adminPage.getByText("bob until 2020-01-01")).toBeVisible();
  const bob = await asUser(baseURL!, "bob", PW);
  expect((await bob.get(asset(1))).status()).toBe(403);
});

test("login: open redirect blocked, bad origin blocked, rate limit, logout", async ({ baseURL }) => {
  const api = await pwRequest.newContext({ baseURL: baseURL! });
  const ok = await login(api, "alice", PW, "//evil.example");
  expect(ok.headers().location).toBe(`${baseURL}/`);
  const forged = await api.post("/api/login", { form: { username: "alice", password: PW }, headers: { Origin: "http://evil.example" }, maxRedirects: 0 });
  expect(forged.status()).toBe(403);
  expect((await api.post("/api/logout", { maxRedirects: 0 })).status()).toBe(303);
  expect((await api.get("/h/test-house", { maxRedirects: 0 })).status()).toBe(307);   // session is gone

  const victim = await pwRequest.newContext({ baseURL: baseURL! });
  for (let i = 0; i < 5; i++) expect((await login(victim, "carol", "wrong-password")).headers().location).toContain("error=1");
  expect((await login(victim, "carol", "wrong-password")).headers().location).toContain("error=2");   // locked out
  const sameName = await pwRequest.newContext({ baseURL: baseURL! });
  expect((await login(sameName, "alice", "wrong-password")).headers().location).toContain("error=1");  // other names unaffected
});

test("the viewer page renders and starts loading its files through the guarded route", async ({ browser, baseURL }) => {
  const ctx = await browser.newContext();
  const alice = await ctx.newPage();
  await alice.goto(`${baseURL}/login?next=/h/test-house`);
  await alice.getByLabel("Username").fill("alice");
  await alice.getByLabel("Password").fill(PW);
  const asked: string[] = [];
  alice.on("request", (r) => { if (r.url().includes("/asset/")) asked.push(new URL(r.url()).pathname); });
  await alice.getByRole("button", { name: "Sign in" }).click();
  await expect(alice.locator("#view")).toBeAttached();
  await expect.poll(() => asked.length, { timeout: 15_000 }).toBeGreaterThan(0);
  expect(asked[0]).toMatch(/^\/api\/h\/test-house\/asset\/1\//);
});
