import path from "node:path";
import { expect, request as pwRequest, test, type APIRequestContext } from "@playwright/test";
import { Client } from "pg";

// The admin-run flow on the production default (port 3103: ALLOW_SIGNUP unset = sign-up closed): no public sign-up, the
// admin makes client accounts (password shown once), resets passwords, makes a project for a client and works on it;
// admin login and its rate limit unchanged. Also the worker's ping / heartbeat / release routes.
const BASE = "http://localhost:3103";
const ADMIN = { username: "owner", password: "correct-horse-battery" };
const TOKEN = "test-worker-token-0123456789";
test.describe.configure({ mode: "serial" });
test.use({ baseURL: BASE });

const origin = BASE;
let admin: APIRequestContext;
let clientId = "", clientPw = "", projectId = "";

async function sql<T = Record<string, unknown>>(q: string, args: unknown[] = []) {
  const c = new Client({ connectionString: process.env.TEST_DATABASE_URL ?? "postgresql://wt@localhost:54329/wt_test" });
  await c.connect();
  try { return (await c.query(q, args)).rows as T[]; } finally { await c.end(); }
}
const login = async (u: string, p: string, ip = "10.7.0.1") => {
  const api = await pwRequest.newContext({ baseURL: BASE, extraHTTPHeaders: { "X-Forwarded-For": ip } });
  const r = await api.post("/api/login", { form: { username: u, password: p, next: "/" }, maxRedirects: 0 });
  return { api, location: r.headers().location ?? "" };
};
const jsonHeaders = { Origin: origin, "Content-Type": "application/json" };

test.beforeAll(async () => {
  ({ api: admin } = await login(ADMIN.username, ADMIN.password));
});

test("sign-up is closed by default: friendly page, no link on sign-in, the API creates nothing", async ({ page }) => {
  await page.goto("/login");
  await expect(page.getByRole("link", { name: "Create an account" })).toHaveCount(0);
  await expect(page.getByTestId("no-signup")).toBeVisible();
  await page.goto("/signup");
  await expect(page.getByRole("heading", { name: "Ask your admin" })).toBeVisible();
  await expect(page.getByTestId("signup-closed")).toContainText("ask the person who sent you the link");
  await expect(page.locator('form[action="/api/signup"]')).toHaveCount(0);
  await page.goto("/");
  await expect(page.getByRole("link", { name: "create an account" })).toHaveCount(0);
  const anon = await pwRequest.newContext({ baseURL: BASE });
  const r = await anon.post("/api/signup", { form: { username: "sneaky-user", password: "a-long-password" }, headers: { Origin: origin, "X-Forwarded-For": "10.7.9.9" }, maxRedirects: 0 });
  expect(r.status()).toBe(303);
  expect(r.headers().location).toBe(`${BASE}/signup?error=closed`);
  expect(r.headers()["set-cookie"]).toBeUndefined();
  expect((await sql(`SELECT count(*)::int AS n FROM "User" WHERE username = 'sneaky-user'`))[0].n).toBe(0);
});

test("admin login keeps its rate limit (5 failures per name and IP)", async () => {
  for (let i = 0; i < 5; i++) expect((await login(ADMIN.username, `wrong-${i}`, "10.7.5.5")).location).toContain("error=1");
  expect((await login(ADMIN.username, ADMIN.password, "10.7.5.5")).location).toContain("error=2");
  expect((await login(ADMIN.username, ADMIN.password, "10.7.5.6")).location).not.toContain("error");
});

test("admin creates a client account in the UI: generated password shown once, it signs in", async ({ browser }) => {
  const page = await (await browser.newContext({ viewport: { width: 390, height: 844 } })).newPage();
  await page.goto("/login");
  await page.getByLabel("Username").fill(ADMIN.username);
  await page.getByLabel("Password").fill(ADMIN.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.goto("/admin");
  const form = page.getByTestId("new-account");
  await form.getByLabel("Username").fill("client-ravi");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByTestId("shown-password")).toContainText("New account for client-ravi");
  clientPw = (await page.getByTestId("the-password").textContent())!;
  expect(clientPw).toMatch(/^[a-z2-9]{4}-[a-z2-9]{4}-[a-z2-9]{4}$/);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  const row = (await sql<{ id: string; role: string; passwordHash: string }>(`SELECT id, role, "passwordHash" FROM "User" WHERE username = 'client-ravi'`))[0];
  clientId = row.id;
  expect(row.role).toBe("VIEWER");
  expect(row.passwordHash).toMatch(/^\$argon2id\$/);
  expect((await login("client-ravi", clientPw, "10.7.1.1")).location).toBe(`${BASE}/`);
  // after a reload the password is gone (only the hash is kept)
  await page.reload();
  await expect(page.getByTestId("shown-password")).toHaveCount(0);
});

test("admin user API: admin only, same-origin JSON, rules, typed password, taken names", async () => {
  const { api: ravi } = await login("client-ravi", clientPw, "10.7.1.2");
  expect((await ravi.post("/api/admin/users", { headers: jsonHeaders, data: JSON.stringify({ username: "x-new" }) })).status()).toBe(403);
  expect((await (await pwRequest.newContext({ baseURL: BASE })).post("/api/admin/users", { headers: jsonHeaders, data: "{}" })).status()).toBe(401);
  expect((await admin.post("/api/admin/users", { headers: { ...jsonHeaders, Origin: "http://evil.example" }, data: JSON.stringify({ username: "evil-one" }) })).status()).toBe(403);
  expect((await admin.post("/api/admin/users", { headers: { Origin: origin, "Content-Type": "application/x-www-form-urlencoded" }, data: "username=formy" })).status()).toBe(415);
  expect((await admin.post("/api/admin/users", { headers: jsonHeaders, data: JSON.stringify({ username: "a" }) })).status()).toBe(400);
  expect((await admin.post("/api/admin/users", { headers: jsonHeaders, data: JSON.stringify({ username: "shorty", password: "short" }) })).status()).toBe(400);
  expect((await admin.post("/api/admin/users", { headers: jsonHeaders, data: JSON.stringify({ username: "client-ravi" }) })).status()).toBe(409);
  const r = await admin.post("/api/admin/users", { headers: jsonHeaders, data: JSON.stringify({ username: "Client-Mina", password: "minas-own-password" }) });
  expect(r.status()).toBe(201);
  expect(await r.json()).toMatchObject({ username: "client-mina", role: "VIEWER", password: "minas-own-password", generated: false });
  expect((await login("client-mina", "minas-own-password", "10.7.1.3")).location).toBe(`${BASE}/`);
});

test("reset password: new one works, the old one does not, the client is signed out everywhere", async ({ browser }) => {
  const { api: ravi } = await login("client-ravi", clientPw, "10.7.2.1");
  expect((await ravi.get("/projects")).status()).toBe(200);
  const page = await (await browser.newContext()).newPage();
  await page.goto("/login");
  await page.getByLabel("Username").fill(ADMIN.username);
  await page.getByLabel("Password").fill(ADMIN.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.goto("/admin");
  page.once("dialog", (d) => d.accept());
  await page.getByRole("button", { name: "Reset password for client-ravi" }).click();
  await expect(page.getByTestId("shown-password")).toContainText("New password for client-ravi");
  const fresh = (await page.getByTestId("the-password").textContent())!;
  expect(fresh).not.toBe(clientPw);
  expect((await ravi.get("/projects", { maxRedirects: 0 })).status()).toBe(307);          // old session gone
  expect((await login("client-ravi", clientPw, "10.7.2.2")).location).toContain("error=1");
  expect((await login("client-ravi", fresh, "10.7.2.3")).location).toBe(`${BASE}/`);
  clientPw = fresh;
  expect((await admin.post("/api/admin/users/cnotarealuserid000000000/password", { headers: jsonHeaders, data: "{}" })).status()).toBe(404);
  const { api: mina } = await login("client-mina", "minas-own-password", "10.7.2.4");
  expect((await mina.post(`/api/admin/users/${clientId}/password`, { headers: jsonHeaders, data: "{}" })).status()).toBe(403);
  expect((await sql(`SELECT count(*)::int AS n FROM "AuditLog" WHERE action = 'user-password client-ravi'`))[0].n).toBe(1);
});

test("project for a client: admin makes it, uploads the plan on their behalf; the client views it but cannot edit", async ({ browser }) => {
  const page = await (await browser.newContext({ viewport: { width: 390, height: 844 } })).newPage();
  await page.goto("/login");
  await page.getByLabel("Username").fill(ADMIN.username);
  await page.getByLabel("Password").fill(ADMIN.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.goto("/admin");
  const form = page.getByTestId("new-client-project");
  await form.getByLabel("Project name").fill("Ravi House");
  await form.getByLabel("Client (optional)").selectOption({ label: "client-ravi" });
  await page.getByRole("button", { name: "Create project" }).click();
  await expect(page).toHaveURL(/\/projects\/[a-z0-9]{20,40}$/);
  projectId = page.url().split("/").pop()!;
  await page.getByLabel(/Plan image/).setInputFiles(path.resolve("tests/fixtures/tiny-plan.png"));
  await expect(page.getByTestId("msg")).toContainText("Plan image stored");
  const h = (await sql<{ ownerId: string | null; slug: string }>(`SELECT "ownerId", slug FROM "House" WHERE id = $1`, [projectId]))[0];
  expect(h.ownerId).toBeNull();
  expect(h.slug).toMatch(/^ravi-house-[a-z0-9]{4}$/);
  expect((await sql(`SELECT count(*)::int AS n FROM "HouseAccess" WHERE "houseId" = $1 AND "userId" = $2`, [projectId, clientId]))[0].n).toBe(1);
  expect((await sql<{ k: string }>(`SELECT "imageKey" AS k FROM "Trace" WHERE "houseId" = $1 AND version = 1`, [projectId]))[0].k).toContain(projectId);
  // the client sees the house in their list but may not edit the project
  const { api: ravi } = await login("client-ravi", clientPw, "10.7.3.1");
  expect(await (await ravi.get("/")).text()).toContain("Ravi House");
  expect((await ravi.get(`/projects/${projectId}`)).status()).toBe(403);
  expect((await ravi.put(`/api/projects/${projectId}/share`, { headers: jsonHeaders, data: JSON.stringify({ mode: "OPEN" }) })).status()).toBe(403);
  // with "client may also edit": the client is the owner
  const r = await admin.post("/api/admin/projects", { headers: jsonHeaders, data: JSON.stringify({ name: "Ravi Flat", clientId, clientCanEdit: true }) });
  expect(r.status()).toBe(201);
  const flat = (await r.json()).id as string;
  expect((await sql<{ o: string }>(`SELECT "ownerId" AS o FROM "House" WHERE id = $1`, [flat]))[0].o).toBe(clientId);
  expect((await ravi.get(`/projects/${flat}`)).status()).toBe(200);
  // no client: admin only
  const solo = await admin.post("/api/admin/projects", { headers: jsonHeaders, data: JSON.stringify({ name: "Walk-in" }) });
  expect(solo.status()).toBe(201);
  expect((await sql(`SELECT count(*)::int AS n FROM "HouseAccess" WHERE "houseId" = $1`, [(await solo.json()).id]))[0].n).toBe(0);
  expect((await admin.post("/api/admin/projects", { headers: jsonHeaders, data: JSON.stringify({ name: "x", clientId: "cnotarealuserid000000000" }) })).status()).toBe(400);
  expect((await ravi.post("/api/admin/projects", { headers: jsonHeaders, data: JSON.stringify({ name: "mine" }) })).status()).toBe(403);
});

test("worker routes: ping checks the token; heartbeat and release only for running jobs", async () => {
  const w = await pwRequest.newContext({ baseURL: BASE, extraHTTPHeaders: { Authorization: `Bearer ${TOKEN}` } });
  const bad = await pwRequest.newContext({ baseURL: BASE, extraHTTPHeaders: { Authorization: "Bearer wrong-token-0123456789" } });
  expect((await bad.get("/api/worker/ping")).status()).toBe(401);
  const ping = await w.get("/api/worker/ping");
  expect(ping.status()).toBe(200);
  expect(ping.headers()["cache-control"]).toBe("no-store");
  const pj = await ping.json();
  expect(typeof pj.queued).toBe("number");
  expect(Array.isArray(pj.jobs)).toBe(true);
  for (const j of pj.jobs) expect(Object.keys(j).sort()).toEqual(["id", "kind", "slug", "version"]);
  // a TRACE job for the admin's project, claimed by "a worker"
  await sql(`UPDATE "BuildJob" SET status = 'FAILED' WHERE status IN ('QUEUED','BUILDING','LIGHTING','PACKING')`);
  const id = "ctestjobrelease0000000001";
  await sql(`INSERT INTO "BuildJob" (id, "houseId", version, kind, status, "updatedAt") VALUES ($1, $2, 1, 'TRACE', 'QUEUED', now() - interval '1 hour')`, [id, projectId]);
  expect((await w.post(`/api/worker/jobs/${id}/heartbeat`, { data: {} })).status()).toBe(409);      // not claimed yet
  const claim = await w.post("/api/worker/jobs/claim", { data: {} });
  expect((await claim.json()).job.id).toBe(id);
  expect((await bad.post(`/api/worker/jobs/${id}/heartbeat`, { data: {} })).status()).toBe(401);
  const before = (await sql<{ u: Date }>(`SELECT "updatedAt" AS u FROM "BuildJob" WHERE id = $1`, [id]))[0].u;
  await new Promise((r) => setTimeout(r, 50));
  const hb = await w.post(`/api/worker/jobs/${id}/heartbeat`, { data: {} });
  expect(hb.status()).toBe(200);
  const after = (await sql<{ u: Date; c: Date }>(`SELECT "updatedAt" AS u, "claimedAt" AS c FROM "BuildJob" WHERE id = $1`, [id]))[0];
  expect(after.u.getTime()).toBeGreaterThan(before.getTime());
  // release: back to the queue, unclaimed, with the reason; a second release or heartbeat is refused
  const rel = await w.post(`/api/worker/jobs/${id}/release`, { data: { reason: "Ctrl-C on the admin laptop" } });
  expect(rel.status()).toBe(200);
  const row = (await sql<{ status: string; claimedAt: Date | null; message: string }>(`SELECT status::text, "claimedAt", message FROM "BuildJob" WHERE id = $1`, [id]))[0];
  expect(row).toEqual({ status: "QUEUED", claimedAt: null, message: "Requeued: Ctrl-C on the admin laptop" });
  expect((await w.post(`/api/worker/jobs/${id}/release`, { data: {} })).status()).toBe(409);
  expect((await w.post(`/api/worker/jobs/${id}/heartbeat`, { data: {} })).status()).toBe(409);
  // claimed again by the next worker
  expect((await (await w.post("/api/worker/jobs/claim", { data: {} })).json()).job.id).toBe(id);
  expect((await w.post(`/api/worker/jobs/${id}/fail`, { data: { error: "test over" } })).status()).toBe(200);
});
