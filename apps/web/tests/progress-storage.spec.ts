import { existsSync, readFileSync } from "node:fs";
import path from "node:path";
import { expect, request as pwRequest, test, type APIRequestContext } from "@playwright/test";
import { Client } from "pg";
import type { PlanSrc } from "../src/lib/trace/model";

// Live build status in plain words (worker progress through the heartbeat), storage per project, "Delete old builds",
// "Delete project" (typed name; cascade; stored files; a worker on its job hears "deleted"), and the free-tier caps
// (port 3104: MAX_PROJECTS_TOTAL=1, MAX_STORAGE_MB=0.0001, both already reached).
const ADMIN = { username: "owner", password: "correct-horse-battery" };
const DEE = { username: "dee-store", password: "dees-long-password" };
const EVE = { username: "eve-store", password: "eves-long-password" };
const TOKEN = "test-worker-token-0123456789";
const FILES = ["assets.json", "house.glb", "plan.json", "lightmaps.json", "materials.json"];
const PNG = readFileSync(path.resolve("tests/fixtures/tiny-plan.png"));
const CAPS = "http://localhost:3104";
const STORE = path.resolve(".storage-test");
test.describe.configure({ mode: "serial" });

let origin = "";
let dee: APIRequestContext, eve: APIRequestContext, admin: APIRequestContext, worker: APIRequestContext;
let houseId = "", slug = "", jobId = "";
const NAME = "Dee's Store Test";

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
const traceDoc = (): PlanSrc => ({
  format: "plan_src/1", px_per_m: 100, origin: [0, 0], slab: 3, door_head: 2.1,
  walls: [{ id: "w1", rect: [0, 0, 400, 20] }, { id: "w2", rect: [0, 280, 400, 300] }, { id: "w3", rect: [0, 0, 20, 300] }, { id: "w4", rect: [380, 0, 400, 300] }],
  headers: [], windows: [], doors: [],
  rooms: [{ id: "kitchen", name: "Kitchen", rects: [[20, 20, 380, 280]], ceiling: 3, floor: "tile", label: [200, 150] }],
  editor: { scale: { a: [0, 0], b: [400, 0], m: 4 } },
});
const beat = (id: string, progress?: unknown) => worker.post(`/api/worker/jobs/${id}/heartbeat`, { data: progress === undefined ? {} : { progress } });
const utcNow = `(now() AT TIME ZONE 'UTC')`;

async function newProject(api: APIRequestContext, name: string) {
  const r = await api.post("/api/projects", { data: JSON.stringify({ name }), headers: jsonHeaders() });
  expect(r.status()).toBe(201);
  const j = await r.json();
  return { id: j.id as string, slug: j.slug as string };
}

test.beforeAll(async ({ baseURL }) => {
  origin = new URL(baseURL!).origin;
  const anon = await pwRequest.newContext({ baseURL });
  expect((await anon.post("/api/signup", { form: DEE, headers: { "X-Forwarded-For": "10.20.0.1" }, maxRedirects: 0 })).status()).toBe(303);
  expect((await anon.post("/api/signup", { form: EVE, headers: { "X-Forwarded-For": "10.20.0.2" }, maxRedirects: 0 })).status()).toBe(303);
  dee = await signIn(baseURL!, DEE);
  eve = await signIn(baseURL!, EVE);
  admin = await signIn(baseURL!, ADMIN);
  worker = await pwRequest.newContext({ baseURL, extraHTTPHeaders: { Authorization: `Bearer ${TOKEN}` } });
});

test("build status in plain words: waiting, building with the worker's progress, stopped answering, ready; also on /admin", async ({ browser }) => {
  test.setTimeout(120_000);
  ({ id: houseId, slug } = await newProject(dee, NAME));
  expect((await dee.put(`/api/admin/trace/${houseId}/1`, { data: JSON.stringify(traceDoc()), headers: jsonHeaders() })).status()).toBe(200);
  const b = await dee.post(`/api/projects/${houseId}/build`, { headers: { Origin: origin } });
  expect(b.status()).toBe(201);
  jobId = (await b.json()).job.id;

  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
  await ctx.request.post("/api/login", { form: { ...DEE, next: "/" } });
  const page = await ctx.newPage();
  await page.goto(`/projects/${houseId}`);
  const st = page.getByTestId("job-status");
  await expect(st).toContainText("Waiting for your build machine (nothing is running yet; it starts when you run worker/start.sh)");

  // a worker has it (as a claim would leave it), then reports progress with its heartbeat: the open page follows by itself
  await sql(`UPDATE "BuildJob" SET status = 'LIGHTING', "claimedAt" = ${utcNow}, "updatedAt" = ${utcNow}, attempts = 1 WHERE id = $1`, [jobId]);
  await expect(st).toContainText("Building - lighting (baking light and shadow) - updated", { timeout: 15_000 });
  expect((await beat(jobId, { percent: 42, step: 6, steps: 8, label: "baking the evening light", etaSec: 360, over: false })).status()).toBe(200);
  await expect(st).toContainText(/Building 42 % - step 6\/8 baking the evening light - about 6 min left - updated \d+ s ago/, { timeout: 15_000 });
  await expect(page.locator("[data-testid=job-status] progress")).toHaveAttribute("value", "42");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);

  // worker input is checked: 100 is capped at 99 while running, markup-ish characters dropped, junk ignored
  expect((await beat(jobId, { percent: 100, step: 9, steps: 8, label: "<b>packing</b>\u0007 for phones", etaSec: -5, over: true })).status()).toBe(200);
  const rep = (await sql<{ report: { progress: Record<string, unknown> } }>(`SELECT report FROM "BuildJob" WHERE id = $1`, [jobId]))[0].report.progress;
  expect(rep).toMatchObject({ percent: 99, step: 8, steps: 8, label: "b packing /b for phones", etaSec: 0, over: true });
  expect((await beat(jobId, { percent: "lots" })).status()).toBe(200);                       // ignored, still a heartbeat
  expect((await sql<{ report: { progress: { percent: number } } }>(`SELECT report FROM "BuildJob" WHERE id = $1`, [jobId]))[0].report.progress.percent).toBe(99);
  await expect(st).toContainText("taking longer than usual", { timeout: 15_000 });

  // nothing heard for 4 minutes while running
  await sql(`UPDATE "BuildJob" SET "updatedAt" = ${utcNow} - interval '4 minutes' WHERE id = $1`, [jobId]);
  await expect(st).toContainText("The build machine stopped answering (last heard 4 min ago)", { timeout: 15_000 });
  const ap = await (await browser.newContext()).newPage();
  await ap.request.post("/api/login", { form: { ...ADMIN, next: "/" } });
  await ap.goto("/admin");
  await expect(ap.getByTestId(`job-${jobId}`)).toContainText("The build machine stopped answering");
  expect((await beat(jobId, { percent: 42, step: 6, steps: 8, label: "baking the evening light", etaSec: 360 })).status()).toBe(200);
  await expect(ap.getByTestId(`job-${jobId}`)).toContainText(/Building 42 % - step 6\/8 baking the evening light - about 6 min left/, { timeout: 20_000 });   // /admin refreshes itself

  // a TRACE job's report (its own data) is never overwritten by progress
  const tid = "trc" + Math.random().toString(36).slice(2, 12) + "abcdefghijklmn";
  await sql(`INSERT INTO "BuildJob" (id, "houseId", version, kind, status, report, attempts, "createdAt", "updatedAt") VALUES ($1, $2, 1, 'TRACE', 'BUILDING', '{"traceUpdatedAt":"keep"}', 1, ${utcNow}, ${utcNow})`, [tid, houseId]);
  expect((await beat(tid, { percent: 50, step: 1, steps: 1, label: "x", etaSec: 3 })).status()).toBe(200);
  expect((await sql<{ report: unknown }>(`SELECT report FROM "BuildJob" WHERE id = $1`, [tid]))[0].report).toEqual({ traceUpdatedAt: "keep" });
  await sql(`DELETE FROM "BuildJob" WHERE id = $1`, [tid]);

  await sql(`UPDATE "BuildJob" SET status = 'READY', message = NULL WHERE id = $1`, [jobId]);
  await expect(st).toContainText("Build v1: Ready", { timeout: 15_000 });
  await ctx.close();
});

test("storage per project and in all; 'Delete old builds' keeps the live and working versions only", async ({ browser }) => {
  // stored: plan image, exterior photo, built v1, v2, v3 (live) and a half-uploaded v5 folder of a failed build
  expect((await dee.put(`/api/admin/trace/${houseId}/1/image`, { data: PNG, headers: { Origin: origin, "Content-Type": "image/png" } })).status()).toBe(200);
  expect((await dee.put(`/api/projects/${houseId}/exterior`, { data: PNG, headers: { Origin: origin, "Content-Type": "image/png" } })).status()).toBe(200);
  for (const n of [1, 2, 3, 5]) {
    for (const f of FILES) {
      const r = await admin.put(`/api/admin/houses/${slug}/versions/${n}/files/${f}`, { data: Buffer.alloc(1000, n), headers: { Origin: origin } });
      expect(r.status()).toBe(200);
    }
    if (n !== 5) expect((await admin.post(`/api/admin/houses/${slug}/versions/${n}/commit`, { headers: { Origin: origin } })).status()).toBe(200);
  }
  await sql(`DELETE FROM "HouseVersion" WHERE "houseId" = $1 AND n = 5`, [houseId]);      // the folder alone, no row
  const expected = 2 * PNG.length + 4 * 5 * 1000;

  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 } });
  await ctx.request.post("/api/login", { form: { ...DEE, next: "/" } });
  const page = await ctx.newPage();
  await page.goto("/projects");
  await expect(page.getByTestId("storage-total")).toContainText(`Storage used by your projects: ${(expected / 1024).toFixed(0)} kB`);
  await expect(page.getByRole("listitem").filter({ hasText: NAME })).toContainText(`${(expected / 1024).toFixed(0)} kB`);
  await page.goto(`/projects/${houseId}`);
  await expect(page.getByTestId("storage")).toContainText(`Stored for this project: ${(expected / 1024).toFixed(0)} kB`);
  await expect(page.getByTestId("storage")).toContainText("2 older builds besides the live one");
  const ap = await (await browser.newContext()).newPage();
  await ap.request.post("/api/login", { form: { ...ADMIN, next: "/" } });
  await ap.goto("/admin");
  await expect(ap.getByTestId(`storage-${slug}`)).toHaveText(`${(expected / 1024).toFixed(0)} kB`);
  await expect(ap.getByTestId("admin-storage")).toContainText("Storage used:");

  // guards: same-origin, owner or admin, explicit confirm
  expect((await dee.post(`/api/projects/${houseId}/prune`, { data: JSON.stringify({ confirm: true }), headers: { "Content-Type": "application/json" } })).status()).toBe(403);
  expect((await eve.post(`/api/projects/${houseId}/prune`, { data: JSON.stringify({ confirm: true }), headers: jsonHeaders() })).status()).toBe(403);
  expect((await dee.post(`/api/projects/${houseId}/prune`, { data: JSON.stringify({}), headers: jsonHeaders() })).status()).toBe(422);
  expect(existsSync(path.join(STORE, "houses", slug, "v2"))).toBe(true);

  page.once("dialog", (d) => d.accept());
  await page.getByRole("button", { name: "Delete old builds" }).click();
  await expect(page.getByTestId("msg")).toContainText("Deleted old builds v2, v5: 10 kB freed");
  for (const [n, there] of [[1, true], [2, false], [3, true], [5, false]] as const) expect(existsSync(path.join(STORE, "houses", slug, `v${n}`))).toBe(there);
  expect((await sql<{ n: number }>(`SELECT n FROM "HouseVersion" WHERE "houseId" = $1 ORDER BY n`, [houseId])).map((r) => r.n)).toEqual([1, 3]);
  expect((await admin.get(`/api/h/${slug}/asset/3/assets.json`)).status()).toBe(200);          // the live version still opens
  const audit = await sql<{ action: string }>(`SELECT action FROM "AuditLog" WHERE "houseId" = $1 AND action LIKE 'prune-builds%'`, [houseId]);
  expect(audit[0].action).toMatch(/^prune-builds v2,v5 10 files 10000 bytes; kept v3,v1$/);
  await ctx.close();
});

test("delete project: typed name, owner or admin, same-origin; cascade, stored files gone, a worker on its job hears 'deleted'", async ({ browser }) => {
  // a build of a new version is running on a worker when the owner deletes the project
  expect((await dee.post(`/api/projects/${houseId}/version`, { headers: { Origin: origin } })).status()).toBe(201);
  const b = await dee.post(`/api/projects/${houseId}/build`, { headers: { Origin: origin } });
  expect(b.status()).toBe(201);
  const running = (await b.json()).job.id as string;
  await sql(`UPDATE "BuildJob" SET status = 'BUILDING', "claimedAt" = ${utcNow}, "updatedAt" = ${utcNow} WHERE id = $1`, [running]);
  expect((await beat(running)).status()).toBe(200);

  const del = (api: APIRequestContext, body: unknown, headers = jsonHeaders()) => api.delete(`/api/projects/${houseId}`, { data: JSON.stringify(body), headers });
  expect((await del(eve, { confirmName: NAME })).status()).toBe(403);
  expect((await del(dee, { confirmName: NAME }, { Origin: "http://evil.example", "Content-Type": "application/json" })).status()).toBe(403);
  expect((await del(dee, { confirmName: NAME }, { "Content-Type": "application/json" } as never)).status()).toBe(403);
  const wrong = await del(dee, { confirmName: "dee's store test" });
  expect(wrong.status()).toBe(422);
  expect((await wrong.json()).error).toContain("Type the project's name exactly");
  expect((await sql(`SELECT id FROM "House" WHERE id = $1`, [houseId])).length).toBe(1);

  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
  await ctx.request.post("/api/login", { form: { ...DEE, next: "/" } });
  const page = await ctx.newPage();
  await page.goto(`/projects/${houseId}`);
  await page.getByText("Delete this project").click();
  const btn = page.getByRole("button", { name: "Delete project for good" });
  await expect(btn).toBeDisabled();
  await page.getByLabel("Type the project name to confirm").fill(NAME);
  await expect(btn).toBeEnabled();
  await btn.click();
  await expect(page).toHaveURL(/\/projects\?deleted=/);
  await expect(page.getByTestId("deleted")).toContainText(`Deleted ${NAME} and its stored files`);
  await expect(page.getByText(NAME, { exact: true })).toHaveCount(0);

  for (const t of ["House", "Trace", "HouseVersion", "BuildJob", "HouseAccess"])
    expect((await sql(`SELECT 1 FROM "${t}" WHERE "${t === "House" ? "id" : "houseId"}" = $1`, [houseId])).length, t).toBe(0);
  for (const d of [["houses", slug], ["traces", houseId], ["projects", houseId]]) expect(existsSync(path.join(STORE, ...d)), d.join("/")).toBe(false);
  const audit = await sql<{ action: string }>(`SELECT action FROM "AuditLog" WHERE "houseId" = $1 AND action LIKE 'project-delete%' ORDER BY at`, [houseId]);
  expect(audit[0].action).toContain(`project-delete ${slug} "${NAME}" jobs-cancelled ${running}:BUILDING`);
  expect(audit[1].action).toMatch(/^project-delete-files 12 files \d+ bytes$/);

  // the worker that was building it: heartbeat and uploads say the project is gone (it stops and cleans up)
  const hb = await beat(running, { percent: 50, step: 3, steps: 8, label: "x", etaSec: 100 });
  expect(hb.status()).toBe(409);
  expect(await hb.json()).toEqual({ error: "No such job", reason: "deleted" });
  expect((await worker.put(`/api/worker/jobs/${running}/files/house.glb`, { data: Buffer.from("glTF") })).status()).toBe(409);
  expect(existsSync(path.join(STORE, "houses", slug))).toBe(false);
  await ctx.close();
});

test("free-tier caps (MAX_PROJECTS_TOTAL, MAX_STORAGE_MB): friendly refusals on create, upload and build", async () => {
  const p = await newProject(dee, "Dee Caps");                 // port 3101: no caps
  expect((await dee.put(`/api/admin/trace/${p.id}/1`, { data: JSON.stringify(traceDoc()), headers: jsonHeaders() })).status()).toBe(200);
  expect((await dee.put(`/api/projects/${p.id}/exterior`, { data: PNG, headers: { Origin: origin, "Content-Type": "image/png" } })).status()).toBe(200);   // fine without caps
  const capped = await signIn(CAPS, DEE);
  const h = { Origin: CAPS, "Content-Type": "application/json" };
  const c = await capped.post("/api/projects", { data: JSON.stringify({ name: "One too many" }), headers: h });
  expect(c.status()).toBe(409);
  expect((await c.json()).error).toMatch(/This site holds its limit of 1 projects .*Delete a project you no longer need/);
  const up = await capped.put(`/api/projects/${p.id}/exterior`, { data: PNG, headers: { Origin: CAPS, "Content-Type": "image/png" } });
  expect(up.status()).toBe(507);
  expect((await up.json()).error).toMatch(/^Storage is full: .+ of the 105 B this site allows .*Delete old builds/);
  expect((await capped.put(`/api/admin/trace/${p.id}/1/image`, { data: PNG, headers: { Origin: CAPS, "Content-Type": "image/png" } })).status()).toBe(507);
  expect((await capped.post(`/api/projects/${p.id}/build`, { headers: { Origin: CAPS } })).status()).toBe(507);
  expect((await sql(`SELECT 1 FROM "BuildJob" WHERE "houseId" = $1`, [p.id])).length).toBe(0);
  expect((await dee.post(`/api/projects/${p.id}/build`, { headers: { Origin: origin } })).status()).toBe(201);   // fine without caps
  // deleting a project with a queued build takes the job with it (and keeps it from other suites' workers)
  expect((await dee.delete(`/api/projects/${p.id}`, { data: JSON.stringify({ confirmName: "Dee Caps" }), headers: jsonHeaders() })).status()).toBe(200);
  expect((await sql(`SELECT 1 FROM "BuildJob" WHERE "houseId" = $1`, [p.id])).length).toBe(0);
});
