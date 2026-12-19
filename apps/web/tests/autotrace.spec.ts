import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { expect, request as pwRequest, test, type APIRequestContext } from "@playwright/test";
import { Client } from "pg";

// Auto-trace: the owner presses "Auto-trace my plan", a worker (played here over the worker API, as worker/run.py does
// it) claims the TRACE job, fetches the plan image and posts tools/auto_trace.py's draft (tests/fixtures/
// floor-plan.autotrace.json: its output for plan/floor-plan.png); the project page shows the counts, scale and warnings,
// the editor opens with the walls. Guards: owner only, plan image needed, one active job per house, user content kept
// unless replace, a trace changed meanwhile wins, published versions are frozen, a TRACE job never builds or commits.
const ANA = { username: "ana-auto", password: "anas-long-password" };
const BO = { username: "bo-auto", password: "bos-long-password" };
const ADMIN = { username: "owner", password: "correct-horse-battery" };
const TOKEN = "test-worker-token-0123456789";
const PLAN = readFileSync(path.resolve("../../plan/floor-plan.png"));
const DRAFT = JSON.parse(readFileSync(path.resolve("tests/fixtures/floor-plan.autotrace.json"), "utf8")) as { trace: Record<string, unknown> & { walls: unknown[] }; report: Record<string, unknown> };
const WARN = "scale guessed from the wall thickness (0.23 m walls, often 5-10 % off): set it with the editor's Scale tool";
test.describe.configure({ mode: "serial" });

let origin = "", houseId = "";
let ana: APIRequestContext, bo: APIRequestContext, w: APIRequestContext;

const pg = () => new Client({ connectionString: process.env.TEST_DATABASE_URL ?? "postgresql://wt@localhost:54329/wt_test" });
async function sql<T = Record<string, unknown>>(q: string, args: unknown[] = []) {
  const c = pg();
  await c.connect();
  try { return (await c.query(q, args)).rows as T[]; } finally { await c.end(); }
}
const H = () => ({ Origin: origin, "Content-Type": "application/json" });
const autotrace = (who: APIRequestContext, body: unknown = {}, headers = H()) =>
  who.post(`/api/projects/${houseId}/autotrace`, { data: JSON.stringify(body), headers });
const claimTrace = async () => {
  const r = await w.post("/api/worker/jobs/claim");
  expect(r.status()).toBe(200);
  const { job } = await r.json();
  expect(job).toMatchObject({ kind: "TRACE", houseId, version: 1, hasImage: true, trace: null });
  return job as { id: string };
};
const post = (id: string, body: unknown) => w.post(`/api/worker/jobs/${id}/trace`, { data: JSON.stringify(body), headers: { "Content-Type": "application/json" } });

test.beforeAll(async ({ baseURL }) => {
  origin = new URL(baseURL!).origin;
  const signup = async (u: typeof ANA, ip: string) => {
    const api = await pwRequest.newContext({ baseURL });
    const r = await api.post("/api/signup", { form: u, headers: { "X-Forwarded-For": ip }, maxRedirects: 0 });
    expect(r.status()).toBe(303);
    return api;
  };
  ana = await signup(ANA, "10.9.0.1");
  bo = await signup(BO, "10.9.0.2");
  w = await pwRequest.newContext({ baseURL, extraHTTPHeaders: { Authorization: `Bearer ${TOKEN}` } });
  const r = await ana.post("/api/projects", { data: JSON.stringify({ name: "Ana Auto" }), headers: H() });
  expect(r.status()).toBe(201);
  houseId = (await r.json()).id;
});

test("guards before tracing: sign-in, owner, origin, a plan image", async ({ baseURL }) => {
  const nobody = await pwRequest.newContext({ baseURL });
  expect((await autotrace(nobody)).status()).toBe(401);
  expect((await autotrace(bo)).status()).toBe(403);                                     // not the owner
  expect((await autotrace(ana, {}, { Origin: "http://evil.example", "Content-Type": "application/json" })).status()).toBe(403);
  expect((await autotrace(ana, { replace: "yes" })).status()).toBe(400);
  const noImage = await autotrace(ana);
  expect(noImage.status()).toBe(422);
  expect((await noImage.json()).error).toContain("plan image");
  expect((await sql(`SELECT count(*)::int AS n FROM "BuildJob" WHERE "houseId" = $1`, [houseId]))[0].n).toBe(0);
});

test("owner presses Auto-trace; the worker drafts the trace; the page shows counts, scale, warnings; the editor has the walls", async ({ browser }) => {
  expect((await ana.put(`/api/admin/trace/${houseId}/1/image`, { data: PLAN, headers: { Origin: origin, "Content-Type": "image/png" } })).status()).toBe(200);
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
  const page = await ctx.newPage();
  await page.goto("/login");
  await page.getByLabel("Username").fill(ANA.username);
  await page.getByLabel("Password").fill(ANA.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.goto(`/projects/${houseId}`);
  await expect(page.getByText("A draft is never finished")).toBeVisible();
  await expect(page.getByRole("link", { name: "Open the trace editor" })).toBeVisible();    // manual tracing stays
  await page.getByRole("button", { name: "Auto-trace my plan" }).click();
  await expect(page.getByTestId("trace-status")).toContainText("Queued", { timeout: 10_000 });
  await expect(page.getByRole("button", { name: "Auto-trace my plan" })).toBeDisabled();
  await expect(page.getByRole("button", { name: "Build my walkthrough" })).toBeDisabled();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);

  // one active job per house, either kind
  const again = await autotrace(ana, { replace: true });
  expect(again.status()).toBe(409);
  expect((await again.json()).error).toContain("already running");
  const build = await ana.post(`/api/projects/${houseId}/build`, { headers: { Origin: origin } });
  expect(build.status()).toBe(409);
  expect((await build.json()).error).toContain("auto-trace is running");

  // the worker: claim (kind TRACE, no trace sent), image, then only the trace route
  const job = await claimTrace();
  await expect(page.getByTestId("trace-status")).toContainText("Tracing your plan", { timeout: 10_000 });
  const img = await w.get(`/api/worker/jobs/${job.id}/image`);
  expect(img.status()).toBe(200);
  expect(Buffer.compare(await img.body(), PLAN)).toBe(0);
  expect((await w.post(`/api/worker/jobs/${job.id}/done`)).status()).toBe(409);         // a TRACE job never commits
  expect((await w.put(`/api/worker/jobs/${job.id}/files/house.glb`, { data: "x" })).status()).toBe(409);
  expect((await w.post(`/api/worker/jobs/${job.id}/status`, { data: JSON.stringify({ status: "LIGHTING" }) })).status()).toBe(409);
  expect((await post(job.id, { trace: { ...DRAFT.trace, walls: [{ id: "w1", rect: [5, 0, 1, 1] }] }, report: {} })).status()).toBe(400);
  expect((await post(job.id, { trace: { ...DRAFT.trace, pad: "x".repeat(600_000) }, report: {} })).status()).toBe(413);
  expect((await post(job.id, { trace: DRAFT.trace, report: { notes: "x".repeat(70_000) } })).status()).toBe(413);
  expect((await post(job.id, { trace: { format: "plan_src/1" }, report: {} })).status()).toBe(400);
  const conf = { score: 0.42, level: "needs manual", needs_manual: true, reasons: ["only 2 room names read"], parts: { walls: 1 } };
  const captured = [{ item: "Stair flights", found: 2, low: 0, status: "captured" }, { item: "Wardrobes", found: 0, low: 0, status: "not found" },
    { item: "Fridges", found: 0, low: 1, status: "unsure" }, { item: "\u0007Beds", found: 3, low: 0, status: "captured", note: "2 pillows" }];
  const ok = await post(job.id, { trace: DRAFT.trace, report: { ...DRAFT.report, warnings: [WARN, "\u0007bell"], confidence: conf, photo: { mode: "photo" }, captured } });
  expect(ok.status()).toBe(200);
  expect((await ok.json()).summary).toMatchObject({ counts: { walls: 27, doors: 8, windows: 10, rooms: 9 }, scale: "room sizes", warnings: [WARN, "bell"],
    confidence: { score: 0.42, level: "needs manual", needsManual: true, reasons: ["only 2 room names read"] }, photo: true,
    captured: [{ item: "Stair flights", found: 2, status: "captured", note: "" }, { item: "Wardrobes", found: 0, status: "not found", note: "" },
      { item: "Fridges", found: 0, status: "unsure", note: "" }, { item: "Beds", found: 3, status: "captured", note: "2 pillows" }] });
  expect((await post(job.id, { trace: DRAFT.trace, report: {} })).status()).toBe(409);  // finished

  const row = (await sql<{ status: string; kind: string }>(`SELECT status, kind FROM "BuildJob" WHERE id = $1`, [job.id]))[0];
  expect(row).toEqual({ status: "READY", kind: "TRACE" });
  const house = (await sql<{ status: string; activeVersion: number }>(`SELECT status, "activeVersion" FROM "House" WHERE id = $1`, [houseId]))[0];
  expect(house).toEqual({ status: "DRAFT", activeVersion: 0 });                          // nothing built, committed or live
  expect((await sql(`SELECT count(*)::int AS n FROM "HouseVersion" WHERE "houseId" = $1`, [houseId]))[0].n).toBe(0);
  const saved = await (await ana.get(`/api/admin/trace/${houseId}/1`)).json();
  expect(saved.data.walls).toHaveLength(DRAFT.trace.walls.length);
  expect(saved.frozen).toBe(false);

  // the page (polling every 5 s) shows the result and refreshes the trace counts
  await expect(page.getByTestId("trace-status")).toContainText("Draft ready", { timeout: 15_000 });
  await expect(page.getByTestId("trace-counts")).toContainText("Found 27 walls, 8 doors, 10 windows and 9 rooms.");
  await expect(page.getByTestId("trace-counts")).toContainText("from the room sizes written on the plan");
  await expect(page.getByTestId("trace-status")).toContainText(WARN);
  await expect(page.getByTestId("trace-confidence")).toContainText("Confidence 42 % (from a photo): low. Review carefully, or trace this plan by hand");
  await expect(page.getByTestId("trace-confidence")).toContainText("only 2 room names read");
  await expect(page.getByTestId("trace-captured")).toContainText("Captured from your drawing: 2 of 4 kinds; not found: 2");
  await expect(page.getByTestId("trace-captured")).toContainText("Stair flights: 2");
  await expect(page.getByTestId("trace-captured")).toContainText("Wardrobes: not found");
  await expect(page.getByTestId("trace-captured")).toContainText("Fridges: seen but unsure");
  await expect(page.getByText(/27 walls · 8 doors · 10 windows · 9 rooms/)).toBeVisible({ timeout: 10_000 });
  await expect(page.getByLabel("Type of Kitchen / Dining")).toBeVisible();              // step 3 lists the drafted rooms
  await expect(page.getByRole("button", { name: "Build my walkthrough" })).toBeEnabled();
  await page.getByRole("link", { name: "Review and fix in the editor" }).click();
  await expect(page).toHaveURL(new RegExp(`/admin/trace/${houseId}\\?v=1$`));
  await expect(page.getByTestId("last")).toContainText("27 walls · 10 beams · 8 doors · 10 windows · 9 rooms", { timeout: 15_000 });
  await expect(page.getByTestId("last")).toContainText("Scale 91.75 px/m");
  await ctx.close();
  const audit = (await sql<{ action: string }>(`SELECT action FROM "AuditLog" WHERE "houseId" = $1`, [houseId])).map((a) => a.action.split(" ")[0]);
  expect(audit).toEqual(expect.arrayContaining(["autotrace-create", "job-claim", "autotrace-done"]));
});

test("a drafted trace is kept unless replace; an edit during tracing wins; a failure leaves the house as it was", async () => {
  const keep = await autotrace(ana);
  expect(keep.status()).toBe(409);
  expect((await keep.json()).hasContent).toBe(true);
  expect((await autotrace(ana, { replace: true })).status()).toBe(201);
  const job = await claimTrace();
  // the owner saves the trace in the editor while the worker runs: the worker's draft must not overwrite it
  const mine = { ...DRAFT.trace, walls: DRAFT.trace.walls.slice(0, 3) };
  expect((await ana.put(`/api/admin/trace/${houseId}/1`, { data: JSON.stringify(mine), headers: H() })).status()).toBe(200);
  const late = await post(job.id, { trace: DRAFT.trace, report: DRAFT.report });
  expect(late.status()).toBe(409);
  expect((await late.json()).error).toContain("changed while auto-tracing");
  expect((await (await ana.get(`/api/admin/trace/${houseId}/1`)).json()).data.walls).toHaveLength(3);
  expect((await w.post(`/api/worker/jobs/${job.id}/fail`, { data: JSON.stringify({ error: (await late.json()).error }) })).status()).toBe(200);
  const s = await (await ana.get(`/api/projects/${houseId}/status`)).json();
  expect(s.trace).toMatchObject({ status: "FAILED", summary: null });
  expect(s.trace.message).toContain("changed while auto-tracing");
  expect(s.job).toBeNull();                                                              // the build status line is not about traces
  expect(s.houseStatus).toBe("DRAFT");
  // the admin job list shows it as an auto-trace with its own retry button
  const admin = await pwRequest.newContext({ baseURL: origin });
  await admin.post("/api/login", { form: { ...ADMIN, next: "/" }, maxRedirects: 0 });
  const html = await (await admin.get("/admin")).text();
  expect(/Auto-trace (<!-- -->)?FAILED/.test(html), "admin job list: Auto-trace FAILED").toBe(true);
  expect(/Retry auto-trace ana-auto-[a-z0-9]{4} v1/.test(html), "admin job list: retry button of the auto-trace").toBe(true);
});

test("rate limit per project, and a published version is never traced", async () => {
  await sql(`INSERT INTO "BuildJob" (id, "houseId", version, kind, status, "updatedAt") SELECT 'rate' || g || 'xxxxxxxxxxxxxxxxxxxx', $1, 1, 'TRACE', 'FAILED', now() FROM generate_series(1, 9) g`, [houseId]);
  const many = await autotrace(ana, { replace: true });
  expect(many.status()).toBe(429);
  await sql(`DELETE FROM "BuildJob" WHERE id LIKE 'rate%'`);

  // queued, then the version gets published before the draft arrives: refused, nothing written
  expect((await autotrace(ana, { replace: true })).status()).toBe(201);
  const job = await claimTrace();
  await sql(`INSERT INTO "HouseVersion" ("houseId", n, "committedAt") VALUES ($1, 1, now())`, [houseId]);
  const late = await post(job.id, { trace: DRAFT.trace, report: DRAFT.report });
  expect(late.status()).toBe(409);
  expect((await late.json()).error).toContain("already published");
  expect((await (await ana.get(`/api/admin/trace/${houseId}/1`)).json()).data.walls).toHaveLength(3);
  expect((await w.post(`/api/worker/jobs/${job.id}/fail`, { data: "{}" })).status()).toBe(200);
  expect((await sql(`SELECT message FROM "BuildJob" WHERE id = $1`, [job.id]))[0].message).toBe("Auto-trace failed");
  const pub = await autotrace(ana, { replace: true });
  expect(pub.status()).toBe(409);
  expect((await pub.json()).error).toContain("published");
  expect((await w.post("/api/worker/jobs/claim")).status()).toBe(204);                  // nothing left in the queue
});

test("a DXF or PDF plan: stored as sent, drawn by the worker, the drawn image shown in the editor; a new upload drops it", async ({ browser }) => {
  const r = await ana.post("/api/projects", { data: JSON.stringify({ name: "Ana CAD" }), headers: H() });
  expect(r.status()).toBe(201);
  const hid = (await r.json()).id as string;
  const api = `/api/admin/trace/${hid}/1`;
  const put = (body: Buffer | string, type: string) => ana.put(`${api}/image`, { data: body, headers: { Origin: origin, "Content-Type": type } });
  const DXF = "0\nSECTION\n2\nHEADER\n9\n$INSUNITS\n70\n4\n0\nENDSEC\n0\nSECTION\n2\nENTITIES\n0\nLINE\n8\nA-WALL\n10\n0\n20\n0\n11\n5000\n21\n0\n0\nENDSEC\n0\nEOF\n";
  expect((await put("0\nSECTIONX", "application/dxf")).status()).toBe(415);                  // by content, not by name
  const up = await put(DXF, "application/dxf");
  expect(up.status()).toBe(200);
  expect(await up.json()).toMatchObject({ kind: "dxf", shown: false });
  expect(await (await ana.get(api)).json()).toMatchObject({ hasImage: true, planKind: "dxf", imageShown: false });
  const none = await ana.get(`${api}/image`);
  expect(none.status()).toBe(409);
  expect((await none.json()).error).toContain("press Auto-trace");
  const pdf = await put(Buffer.from("%PDF-1.4\n%\u00e2\u00e3\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n", "latin1"), "application/pdf");
  expect(await pdf.json()).toMatchObject({ kind: "pdf", shown: false });
  expect((await put(DXF, "application/dxf")).status()).toBe(200);
  const files = (dir: string) => { try { return readdirSync(dir); } catch { return []; } };
  const store = path.resolve(`.storage-test/traces/${hid}/v1`);
  expect(files(store).sort()).toEqual(["plan.dxf"]);                                     // the replaced plan.pdf is gone

  // the page says what happens next, and offers Auto-trace
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 } });
  const page = await ctx.newPage();
  await page.goto("/login");
  await page.getByLabel("Username").fill(ANA.username);
  await page.getByLabel("Password").fill(ANA.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.goto(`/projects/${hid}`);
  await expect(page.getByTestId("plan-file")).toContainText("Press Auto-trace");
  await page.getByRole("button", { name: "Auto-trace my plan" }).click();
  await expect(page.getByTestId("trace-status")).toContainText("Queued", { timeout: 10_000 });

  // the worker: the DXF as sent, then the drawn PNG, then the draft
  const c = await w.post("/api/worker/jobs/claim");
  const { job } = await c.json();
  expect(job).toMatchObject({ kind: "TRACE", houseId: hid });
  const got = await w.get(`/api/worker/jobs/${job.id}/image`);
  expect(got.headers()["content-type"]).toBe("application/dxf");
  expect((await got.body()).toString()).toBe(DXF);
  const stage = (body: Buffer, type = "image/png") => w.put(`/api/worker/jobs/${job.id}/trace-image`, { data: body, headers: { "Content-Type": type } });
  expect((await stage(Buffer.from("<svg/>"))).status()).toBe(415);
  expect((await stage(Buffer.alloc(4_500_000, 1))).status()).toBe(413);
  expect((await ana.put(`/api/worker/jobs/${job.id}/trace-image`, { data: PLAN, headers: { "Content-Type": "image/png" } })).status()).toBe(401);
  expect((await stage(PLAN)).status()).toBe(200);
  expect((await ana.get(`${api}/image`)).status()).toBe(409);                            // staged only: the draft is not in yet
  expect((await post(job.id, { trace: DRAFT.trace, report: DRAFT.report })).status()).toBe(200);
  expect(await (await ana.get(api)).json()).toMatchObject({ planKind: "dxf", imageShown: true });
  const shown = await ana.get(`${api}/image`);
  expect(shown.status()).toBe(200);
  expect(shown.headers()["content-type"]).toBe("image/png");
  expect(Buffer.compare(await shown.body(), PLAN)).toBe(0);
  const again = await w.get(`/api/worker/jobs/${job.id}/image`);
  expect(again.status()).toBe(409);                                                        // the job is finished
  await expect(page.getByTestId("trace-status")).toContainText("Draft ready", { timeout: 15_000 });
  await expect(page.locator("img[alt='Floor plan']")).toBeVisible({ timeout: 10_000 });
  await expect(page.getByTestId("plan-file")).toHaveCount(0);
  await ctx.close();

  // a new upload (an image) replaces both files: the editor shows the new image, the drawn one is deleted
  expect((await put(PLAN, "image/png")).status()).toBe(200);
  expect(await (await ana.get(api)).json()).toMatchObject({ planKind: "png", imageShown: true });
  expect(files(store).sort()).toEqual(["plan.png"]);
});
