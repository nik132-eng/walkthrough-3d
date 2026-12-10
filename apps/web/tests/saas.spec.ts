import { readFileSync } from "node:fs";
import path from "node:path";
import { expect, request as pwRequest, test, type APIRequestContext, type Page } from "@playwright/test";
import { Client } from "pg";
import type { PlanSrc } from "../src/lib/trace/model";

// SaaS self-serve beta: sign-up, a project traced and built by its owner, kept from other users, and the worker API
// (claim, status, files, done, fail, stale requeue, APPROVAL_REQUIRED on a second server on port 3102).
const ADMIN = { username: "owner", password: "correct-horse-battery" };
const SAM = { username: "sam-saas", password: "sams-long-password" };
const UMA = { username: "uma-saas", password: "umas-long-password" };
const TOKEN = "test-worker-token-0123456789";
const FILES = ["assets.json", "house.glb", "plan.json", "lightmaps.json", "materials.json"];
const PNG = readFileSync(path.resolve("tests/fixtures/tiny-plan.png"));
const REVIEW_BASE = "http://localhost:3102";
test.describe.configure({ mode: "serial" });

let origin = "";
let sam: APIRequestContext, uma: APIRequestContext, anon: APIRequestContext;
let houseId = "", slug = "";

const pg = () => new Client({ connectionString: process.env.TEST_DATABASE_URL ?? "postgresql://wt@localhost:54329/wt_test" });
async function sql<T = Record<string, unknown>>(q: string, args: unknown[] = []) {
  const c = pg();
  await c.connect();
  try { return (await c.query(q, args)).rows as T[]; } finally { await c.end(); }
}
const signIn = async (baseURL: string, u: { username: string; password: string }) => {
  const api = await pwRequest.newContext({ baseURL });
  await api.post("/api/login", { form: { ...u, next: "/" }, maxRedirects: 0 });
  return api;
};
const jsonHeaders = () => ({ Origin: origin, "Content-Type": "application/json" });
const worker = (base: string, token = TOKEN) => pwRequest.newContext({ baseURL: base, extraHTTPHeaders: { Authorization: `Bearer ${token}` } });

/** A small buildable trace: scale set, four walls, one room called Kitchen. */
function traceDoc(): PlanSrc {
  return {
    format: "plan_src/1", px_per_m: 100, origin: [0, 0], slab: 3, door_head: 2.1,
    walls: [{ id: "w1", rect: [0, 0, 400, 20] }, { id: "w2", rect: [0, 280, 400, 300] }, { id: "w3", rect: [0, 0, 20, 300] }, { id: "w4", rect: [380, 0, 400, 300] }],
    headers: [], windows: [], doors: [],
    rooms: [{ id: "kitchen", name: "Kitchen", rects: [[20, 20, 380, 280]], ceiling: 3, floor: "tile", label: [200, 150] }],
    editor: { scale: { a: [0, 0], b: [400, 0], m: 4 } },
  };
}

test.beforeAll(async ({ baseURL }) => {
  origin = new URL(baseURL!).origin;
  anon = await pwRequest.newContext({ baseURL });
});

test("sign up in the UI, then the guards: bad origin, taken name, rules, rate limit per IP", async ({ page, baseURL }) => {
  await page.goto("/login");
  await page.getByRole("link", { name: "Create an account" }).click();
  await expect(page).toHaveURL("/signup");
  await page.getByLabel("Username").fill(SAM.username);
  await page.getByLabel("Password (10+ characters)").fill(SAM.password);
  await page.getByLabel("Email (optional)").fill("sam@example.com");
  await page.getByRole("button", { name: "Sign up" }).click();
  await expect(page).toHaveURL("/projects");
  await expect(page.getByRole("heading", { name: "Your projects" })).toBeVisible();
  expect((await sql(`SELECT role, email FROM "User" WHERE username = $1`, [SAM.username]))[0]).toEqual({ role: "VIEWER", email: "sam@example.com" });

  const form = (username: string, password: string, ip: string, extra: Record<string, string> = {}) =>
    anon.post("/api/signup", { form: { username, password }, headers: { "X-Forwarded-For": ip, ...extra }, maxRedirects: 0 });
  expect((await form("eve-saas", "a-long-password", "10.0.0.1", { Origin: "http://evil.example" })).status()).toBe(403);
  // a second account from another address
  const ok = await form(UMA.username, UMA.password, "10.0.0.2");
  expect(ok.status()).toBe(303);
  expect(ok.headers().location).toBe(`${baseURL}/projects`);
  expect(ok.headers()["set-cookie"]).toContain("wt_session=");
  // five attempts per IP in 15 minutes, failed or not
  const ip = "10.0.0.3";
  expect((await form(SAM.username, "a-long-password", ip)).headers().location).toContain("error=taken");
  expect((await form("x", "a-long-password", ip)).headers().location).toContain("error=username");
  expect((await form("ok-name", "short", ip)).headers().location).toContain("error=password");
  expect((await form("NO SPACES", "a-long-password", ip)).headers().location).toContain("error=username");
  expect((await form("rate-1", "a-long-password", ip)).headers().location).toBe(`${baseURL}/projects`);
  expect((await form("rate-2", "a-long-password", ip)).headers().location).toContain("error=rate");
  expect((await sql(`SELECT count(*)::int AS n FROM "User" WHERE username = 'rate-2'`))[0].n).toBe(0);
  expect((await form("rate-3", "a-long-password", "10.0.0.4")).headers().location).toBe(`${baseURL}/projects`);   // other IPs are not blocked

  sam = await signIn(baseURL!, SAM);
  uma = await signIn(baseURL!, UMA);
});

test("owner creates a project in the UI, uploads the plan, saves a trace and details, and queues a build", async ({ browser, baseURL }) => {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
  const page = await ctx.newPage();
  await page.goto("/login");
  await page.getByLabel("Username").fill(SAM.username);
  await page.getByLabel("Password").fill(SAM.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.goto("/projects");
  await page.getByLabel("Project name").fill("Sam's Home");
  await page.getByRole("button", { name: "Create project" }).click();
  await expect(page).toHaveURL(/\/projects\/[a-z0-9]{20,40}$/);
  houseId = page.url().split("/").pop()!;
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.getByLabel(/Plan image/).setInputFiles(path.resolve("tests/fixtures/tiny-plan.png"));
  await expect(page.getByTestId("msg")).toContainText("Plan image stored");
  await expect(page.getByAltText("Floor plan")).toBeVisible();
  await page.getByLabel(/Exterior photo/).setInputFiles(path.resolve("tests/fixtures/tiny-plan.png"));
  await expect(page.getByTestId("msg")).toContainText("Exterior photo stored");
  const row = (await sql<{ slug: string; ownerId: string }>(`SELECT slug, "ownerId" FROM "House" WHERE id = $1`, [houseId]))[0];
  slug = row.slug;
  expect(slug).toMatch(/^sam-s-home-[a-z0-9]{4}$/);

  // nothing traced yet: the build is refused with the reasons
  const early = await sam.post(`/api/projects/${houseId}/build`, { headers: { Origin: origin } });
  expect(early.status()).toBe(422);
  expect((await early.json()).details).toContain("Set the scale in the trace editor (Scale tool)");

  // the owner may use the trace editor page and the trace API
  expect((await sam.get(`/admin/trace/${houseId}?v=1`)).status()).toBe(200);
  const put = await sam.put(`/api/admin/trace/${houseId}/1`, { data: JSON.stringify(traceDoc()), headers: jsonHeaders() });
  expect(put.status()).toBe(200);
  expect((await sam.put(`/api/admin/trace/${houseId}/1`, { data: JSON.stringify({ ...traceDoc(), rooms: [{ ...traceDoc().rooms[0], type: "garage" }] }), headers: jsonHeaders() })).status()).toBe(400);
  // an owner writes only the working version (v1 here), not any version number
  expect((await sam.put(`/api/admin/trace/${houseId}/7`, { data: JSON.stringify(traceDoc()), headers: jsonHeaders() })).status()).toBe(403);
  const intake = (body: unknown) => sam.put(`/api/projects/${houseId}/intake`, { data: JSON.stringify(body), headers: jsonHeaders() });
  expect((await intake({ levels: 1, style: "neon", roomTypes: {} })).status()).toBe(400);
  expect((await intake({ levels: 1, style: "warm", roomTypes: { kitchen: "garage" } })).status()).toBe(400);
  expect((await intake({ levels: 1, style: "natural", roomTypes: { kitchen: "kitchen" }, notes: "Teak doors" })).status()).toBe(200);

  // the page now shows the room with its type, the preview and the walk mode
  await page.reload();
  await expect(page.getByLabel("Type of Kitchen")).toHaveValue("kitchen");
  await page.getByRole("button", { name: "Walk inside" }).click();
  await expect(page.getByTestId("preview3d")).toHaveAttribute("data-mode", "walk", { timeout: 20_000 });
  await page.getByRole("button", { name: "Step forward" }).click();

  await page.getByRole("button", { name: "Build my walkthrough" }).click();
  await expect(page.getByTestId("job-status")).toContainText("Waiting for your build machine", { timeout: 10_000 });
  const again = await sam.post(`/api/projects/${houseId}/build`, { headers: { Origin: origin } });
  expect(again.status()).toBe(409);                                         // one active build per house
  const audit = await sql<{ action: string }>(`SELECT action FROM "AuditLog" WHERE "houseId" = $1 ORDER BY at`, [houseId]);
  expect(audit.map((a) => a.action.split(" ")[0])).toEqual(expect.arrayContaining(["project-create", "trace-image", "exterior-image", "trace-save", "intake-save", "job-create"]));
  await ctx.close();
  void baseURL;
});

test("another user cannot see, trace, build or share the project", async () => {
  expect((await uma.get(`/projects/${houseId}`)).status()).toBe(403);
  expect((await uma.get(`/projects/aaaaaaaaaaaaaaaaaaaaaaaa`)).status()).toBe(403);   // same answer for a missing one
  expect((await uma.get(`/admin/trace/${houseId}`)).status()).toBe(403);
  expect((await uma.get(`/api/admin/trace/${houseId}/1`)).status()).toBe(403);
  expect((await uma.get(`/api/admin/trace/${houseId}/1/image`)).status()).toBe(403);
  expect((await uma.put(`/api/admin/trace/${houseId}/1`, { data: JSON.stringify(traceDoc()), headers: jsonHeaders() })).status()).toBe(403);
  expect((await uma.put(`/api/admin/trace/${houseId}/1/image`, { data: PNG, headers: { Origin: origin } })).status()).toBe(403);
  expect((await uma.get(`/api/projects/${houseId}/status`)).status()).toBe(403);
  expect((await uma.get(`/api/projects/${houseId}/exterior`)).status()).toBe(403);
  expect((await uma.post(`/api/projects/${houseId}/build`, { headers: { Origin: origin } })).status()).toBe(403);
  expect((await uma.post(`/api/projects/${houseId}/invite`, { data: JSON.stringify({ username: UMA.username }), headers: jsonHeaders() })).status()).toBe(403);
  expect((await uma.put(`/api/projects/${houseId}/intake`, { data: JSON.stringify({ levels: 1, style: "warm", roomTypes: {} }), headers: jsonHeaders() })).status()).toBe(403);
  expect((await uma.get(`/h/${slug}`)).status()).toBe(403);
  expect(await (await uma.get("/projects")).text()).not.toContain("Sam&#x27;s Home");
  const nobody = await pwRequest.newContext({ baseURL: origin });   // (anon holds the session of its last sign-up)
  expect((await nobody.get(`/api/projects/${houseId}/status`)).status()).toBe(401);
  expect((await nobody.get(`/projects/${houseId}`, { maxRedirects: 0 })).status()).toBe(307);
  // the owner's own writes need a same-origin request
  expect((await sam.post(`/api/projects/${houseId}/build`, { headers: { Origin: "http://evil.example" } })).status()).toBe(403);
  expect((await sam.post(`/api/projects`, { data: JSON.stringify({ name: "x" }), headers: { "Content-Type": "application/json" } })).status()).toBe(403);
});

test("worker: token, claim, image, status, files, done -> READY and viewable by the owner, then shared", async ({ baseURL }) => {
  const none = await pwRequest.newContext({ baseURL });
  expect((await none.post("/api/worker/jobs/claim")).status()).toBe(401);
  expect((await (await worker(baseURL!, "wrong-token-0123456789")).post("/api/worker/jobs/claim")).status()).toBe(401);
  expect((await sam.post("/api/worker/jobs/claim")).status()).toBe(401);            // a user session is not a worker
  const w = await worker(baseURL!);
  const claim = await w.post("/api/worker/jobs/claim");
  expect(claim.status()).toBe(200);
  const { job } = await claim.json();
  expect(job).toMatchObject({ houseId, slug, version: 1, hasImage: true, intake: { levels: 1, style: "natural", roomTypes: { kitchen: "kitchen" } } });
  expect(job.trace.rooms[0].type).toBe("kitchen");
  expect(job.trace.walls).toHaveLength(4);
  expect((await w.post("/api/worker/jobs/claim")).status()).toBe(204);              // nothing else queued
  const img = await w.get(`/api/worker/jobs/${job.id}/image`);
  expect(img.status()).toBe(200);
  expect(img.headers()["content-type"]).toBe("image/png");
  expect(Buffer.compare(await img.body(), PNG)).toBe(0);
  const st = (status: string, message = "") => w.post(`/api/worker/jobs/${job.id}/status`, { data: JSON.stringify({ status, message }) });
  expect((await st("LIGHTING", "baking day")).status()).toBe(200);
  expect((await st("READY")).status()).toBe(400);                                    // only the running states
  expect((await (await sam.get(`/api/projects/${houseId}/status`)).json()).job).toMatchObject({ status: "LIGHTING", message: "baking day" });
  expect((await st("PACKING")).status()).toBe(200);
  // files: same path rules and size cap as the admin upload; done refuses until the bundle is complete
  expect((await w.put(`/api/worker/jobs/${job.id}/files/..%2Fx.json`, { data: "x" })).status()).toBe(400);
  expect((await w.put(`/api/worker/jobs/${job.id}/files/big.bin`, { data: Buffer.alloc(4_500_000) })).status()).toBe(413);
  expect((await w.put(`/api/worker/jobs/${job.id}/files/house.glb`, { data: "glb" })).status()).toBe(200);
  const early = await w.post(`/api/worker/jobs/${job.id}/done`);
  expect(early.status()).toBe(422);
  expect((await early.json()).missing).toContain("assets.json");
  for (const f of FILES) expect((await w.put(`/api/worker/jobs/${job.id}/files/${f}`, { data: `w1:${f}` })).status()).toBe(200);
  expect((await w.put(`/api/worker/jobs/${job.id}/files/lm/a.ktx2`, { data: "ktx" })).status()).toBe(200);
  const done = await w.post(`/api/worker/jobs/${job.id}/done`);
  expect(done.status()).toBe(200);
  expect((await done.json()).status).toBe("READY");
  // finished jobs and unknown jobs are not running any more
  expect((await st("PACKING")).status()).toBe(409);
  expect((await w.post(`/api/worker/jobs/${job.id}/done`)).status()).toBe(409);
  expect((await w.post(`/api/worker/jobs/aaaaaaaaaaaaaaaaaaaaaaaa/fail`, { data: "{}" })).status()).toBe(409);

  const s = await (await sam.get(`/api/projects/${houseId}/status`)).json();
  expect(s).toMatchObject({ activeVersion: 1, houseStatus: "READY", job: { status: "READY" } });
  const page = await sam.get(`/h/${slug}`);
  expect(page.status()).toBe(200);
  expect(await page.text()).toContain(`data-asset-base="/api/h/${slug}/asset/1/"`);
  expect(await (await sam.get(`/api/h/${slug}/asset/1/house.glb`)).text()).toBe("w1:house.glb");
  // the trace of a published version is frozen
  expect((await sam.put(`/api/admin/trace/${houseId}/1`, { data: JSON.stringify(traceDoc()), headers: jsonHeaders() })).status()).toBe(409);
  // share with uma by username
  expect((await uma.get(`/h/${slug}`)).status()).toBe(403);
  expect((await sam.post(`/api/projects/${houseId}/invite`, { data: JSON.stringify({ username: "nobody-here" }), headers: jsonHeaders() })).status()).toBe(404);
  expect((await sam.post(`/api/projects/${houseId}/invite`, { data: JSON.stringify({ username: UMA.username }), headers: jsonHeaders() })).status()).toBe(200);
  expect((await uma.get(`/h/${slug}`)).status()).toBe(200);
  expect((await uma.get(`/projects/${houseId}`)).status()).toBe(403);             // a viewer, not an editor
  const actions = (await sql<{ action: string }>(`SELECT action FROM "AuditLog" WHERE "houseId" = $1`, [houseId])).map((a) => a.action.split(" ")[0]);
  expect(actions).toEqual(expect.arrayContaining(["job-claim", "job-done", "invite"]));
});

test("worker: a stale claim is requeued, a failure is recorded, an admin retries it", async ({ baseURL, browser }) => {
  const nv = await sam.post(`/api/projects/${houseId}/version`, { headers: { Origin: origin } });
  expect(nv.status()).toBe(201);
  expect((await nv.json()).version).toBe(2);
  expect((await sam.post(`/api/projects/${houseId}/build`, { headers: { Origin: origin } })).status()).toBe(201);
  const w = await worker(baseURL!);
  const first = (await (await w.post("/api/worker/jobs/claim")).json()).job;
  expect(first.version).toBe(2);
  // a worker that vanished: claimed 4 h ago -> back in the queue at the next claim
  await sql(`UPDATE "BuildJob" SET "claimedAt" = "claimedAt" - interval '4 hours' WHERE id = $1`, [first.id]);
  const second = (await (await w.post("/api/worker/jobs/claim")).json()).job;
  expect(second.id).toBe(first.id);
  expect((await sql(`SELECT attempts FROM "BuildJob" WHERE id = $1`, [first.id]))[0].attempts).toBe(2);
  const fail = await w.post(`/api/worker/jobs/${first.id}/fail`, { data: JSON.stringify({ error: "blender crashed\n" + "x".repeat(3000) }) });
  expect(fail.status()).toBe(200);
  const s = (await (await sam.get(`/api/projects/${houseId}/status`)).json()).job;
  expect(s.status).toBe("FAILED");
  expect(s.message.length).toBe(2000);
  expect(s.message.startsWith("blender crashed")).toBe(true);
  expect((await w.post(`/api/worker/jobs/${first.id}/fail`, { data: "{}" })).status()).toBe(409);

  const page = await adminPage(browser);
  await page.goto("/admin");
  await page.getByRole("button", { name: `Retry ${slug} v2` }).click();
  await expect(page.getByTestId("jobs")).toContainText("Retried by an admin");
  expect((await sql(`SELECT status FROM "BuildJob" WHERE id = $1`, [first.id]))[0].status).toBe("QUEUED");
});

test("APPROVAL_REQUIRED=1: a finished build waits in REVIEW until an admin approves it", async ({ browser }) => {
  const w = await worker(REVIEW_BASE);
  const claim = await w.post("/api/worker/jobs/claim");
  expect(claim.status()).toBe(200);
  const { job } = await claim.json();
  expect(job.version).toBe(2);
  for (const f of FILES) expect((await w.put(`/api/worker/jobs/${job.id}/files/${f}`, { data: `w2:${f}` })).status()).toBe(200);
  const done = await w.post(`/api/worker/jobs/${job.id}/done`);
  expect(done.status()).toBe(200);
  expect((await done.json()).status).toBe("REVIEW");
  let s = await (await sam.get(`/api/projects/${houseId}/status`)).json();
  expect(s).toMatchObject({ activeVersion: 1, job: { status: "REVIEW" } });         // still the old version live
  expect((await (await sam.get(`/h/${slug}`)).text())).toContain("/asset/1/");

  const page = await adminPage(browser);
  await page.goto("/admin");
  await page.getByRole("button", { name: `Approve ${slug} v2` }).click();
  await expect(page.getByRole("button", { name: `Approve ${slug} v2` })).toHaveCount(0);
  s = await (await sam.get(`/api/projects/${houseId}/status`)).json();
  expect(s).toMatchObject({ activeVersion: 2, job: { status: "READY" } });
  expect((await (await sam.get(`/h/${slug}`)).text())).toContain("/asset/2/");
  const actions = (await sql<{ action: string }>(`SELECT action FROM "AuditLog" WHERE "houseId" = $1`, [houseId])).map((a) => a.action.split(" ")[0]);
  expect(actions).toEqual(expect.arrayContaining(["job-fail", "job-retry", "job-approve"]));
});

async function adminPage(browser: import("@playwright/test").Browser): Promise<Page> {
  const page = await (await browser.newContext()).newPage();
  await page.goto("/login");
  await page.getByLabel("Username").fill(ADMIN.username);
  await page.getByLabel("Password").fill(ADMIN.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL("/");
  return page;
}
