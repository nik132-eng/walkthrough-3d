import { expect, request as pwRequest, test, type APIRequestContext } from "@playwright/test";
import { Client } from "pg";

// Share modes on /projects/<id> "5. Share": Private link (default, the old rules) and Open link (anyone with the URL may
// view the live version, nothing else). Switching back to Private revokes anonymous access on the next request.
const ADMIN = { username: "owner", password: "correct-horse-battery" };
const OLIVE = { username: "olive-share", password: "olives-long-password" };
const NORA = { username: "nora-share", password: "noras-long-password" };
const FILES = ["assets.json", "house.glb", "plan.json", "lightmaps.json", "materials.json"];
test.describe.configure({ mode: "serial" });

let origin = "";
let admin: APIRequestContext, olive: APIRequestContext, nora: APIRequestContext, anon: APIRequestContext;
let houseId = "", slug = "", otherId = "", otherSlug = "";

async function sql<T = Record<string, unknown>>(q: string, args: unknown[] = []) {
  const c = new Client({ connectionString: process.env.TEST_DATABASE_URL ?? "postgresql://wt@localhost:54329/wt_test" });
  await c.connect();
  try { return (await c.query(q, args)).rows as T[]; } finally { await c.end(); }
}
const signIn = async (baseURL: string, u: { username: string; password: string }) => {
  const api = await pwRequest.newContext({ baseURL });
  const r = await api.post("/api/login", { form: { ...u, next: "/" }, maxRedirects: 0 });
  expect(r.status()).toBe(303);
  expect(r.headers().location).not.toContain("error");
  return api;
};
const jsonHeaders = () => ({ Origin: origin, "Content-Type": "application/json" });
const setMode = (api: APIRequestContext, id: string, mode: unknown, headers: Record<string, string> = jsonHeaders()) =>
  api.put(`/api/projects/${id}/share`, { headers, data: JSON.stringify({ mode }) });
const asset = (s: string, n = 1, f = "house.glb") => `/api/h/${s}/asset/${n}/${f}`;
const modeOf = async (id: string) => (await sql<{ m: string }>(`SELECT "shareMode"::text AS m FROM "House" WHERE id = $1`, [id]))[0].m;

/** Not storable by a shared cache (CDN) and not kept by the browser beyond this request. */
function notCacheable(cc: string | undefined) {
  expect(cc, "Cache-Control").toBeTruthy();
  expect(cc).toContain("no-store");
  expect(cc).not.toMatch(/public|s-maxage|immutable/);
}

async function newProject(api: APIRequestContext, name: string) {
  const r = await api.post("/api/projects", { headers: jsonHeaders(), data: JSON.stringify({ name }) });
  expect(r.status()).toBe(201);
  return (await r.json()) as { id: string; slug: string };
}
/** A committed, live v1 for the house (the admin file API, as tests/access.spec.ts; the worker route is in saas.spec.ts). */
async function publish(s: string, tag: string) {
  for (const f of FILES) expect((await admin.put(`/api/admin/houses/${s}/versions/1/files/${f}`, { data: Buffer.from(`${tag}:${f}`) })).status(), f).toBe(200);
  expect((await admin.post(`/api/admin/houses/${s}/versions/1/commit`)).status()).toBe(200);
}

test.beforeAll(async ({ baseURL }) => {
  origin = new URL(baseURL!).origin;
  anon = await pwRequest.newContext({ baseURL });
  // sign up from throwaway contexts: a sign-up also signs in, and `anon` must stay without a session
  const signup = async (u: typeof OLIVE, ip: string) => (await pwRequest.newContext({ baseURL })).post("/api/signup", { form: u, headers: { "X-Forwarded-For": ip }, maxRedirects: 0 });
  expect((await signup(OLIVE, "10.9.0.1")).status()).toBe(303);
  expect((await signup(NORA, "10.9.0.2")).status()).toBe(303);
  admin = await signIn(baseURL!, ADMIN);
  olive = await signIn(baseURL!, OLIVE);
  nora = await signIn(baseURL!, NORA);
  ({ id: houseId, slug } = await newProject(olive, "Olive Home"));
  ({ id: otherId, slug: otherSlug } = await newProject(nora, "Nora Home"));
  await publish(slug, "olive");
  await publish(otherSlug, "nora");
});

test("default is Private: anonymous and non-invited users are refused as before", async () => {
  expect(await modeOf(houseId)).toBe("PRIVATE");
  const page = await anon.get(`/h/${slug}`, { maxRedirects: 0 });
  expect(page.status()).toBe(307);
  expect(page.headers().location).toContain(`/login?next=%2Fh%2F${slug}`);
  expect((await anon.get(asset(slug))).status()).toBe(401);
  expect((await anon.get(`/api/h/${slug}/layout`)).status()).toBe(401);
  expect((await nora.get(`/h/${slug}`)).status()).toBe(403);
  expect((await nora.get(asset(slug))).status()).toBe(403);
  // the owner (a member) keeps the long private cache for committed files
  const own = await olive.get(asset(slug));
  expect(own.status()).toBe(200);
  expect(own.headers()["cache-control"]).toBe("private, max-age=31536000, immutable");
});

test("only the owner (or an admin) may change the mode, same-origin JSON only", async () => {
  expect((await setMode(anon, houseId, "OPEN")).status()).toBe(401);
  expect((await setMode(nora, houseId, "OPEN")).status()).toBe(403);
  expect((await setMode(nora, "c" + "x".repeat(24), "OPEN")).status()).toBe(403);    // missing house looks the same
  expect((await setMode(olive, houseId, "OPEN", { Origin: "http://evil.example", "Content-Type": "application/json" })).status()).toBe(403);
  expect((await setMode(olive, houseId, "OPEN", { "Content-Type": "application/json" })).status()).toBe(403);   // no Origin
  expect((await olive.put(`/api/projects/${houseId}/share`, { headers: { Origin: origin, "Content-Type": "text/plain" }, data: '{"mode":"OPEN"}' })).status()).toBe(415);
  for (const bad of ["open", "PUBLIC", 1, null]) expect((await setMode(olive, houseId, bad)).status()).toBe(400);
  expect(await modeOf(houseId)).toBe("PRIVATE");
});

test("owner page: mode, link with Copy (full URL), warning, Open link by the UI", async ({ browser, baseURL }) => {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 } });
  await ctx.grantPermissions(["clipboard-read", "clipboard-write"], { origin });
  await ctx.request.post("/api/login", { form: { ...OLIVE, next: "/" } });
  const page = await ctx.newPage();
  await page.goto(`/projects/${houseId}`);
  await expect(page.getByRole("heading", { name: "5. Share" })).toBeVisible();
  await expect(page.getByRole("radio", { name: /Private link/ })).toBeChecked();
  await expect(page.getByTestId("share-warning")).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Invite specific people (optional)" })).toBeVisible();
  const link = page.getByTestId("share-link");
  await expect(link).toHaveValue(`${baseURL}/h/${slug}`);
  await page.getByRole("button", { name: "Copy link" }).click();
  await expect(page.getByRole("button", { name: "Copied" })).toBeVisible();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(`${baseURL}/h/${slug}`);

  await page.getByRole("radio", { name: /Open link/ }).check();
  await expect(page.getByTestId("share-warning")).toHaveText("Anyone with this link can see inside your home. Switch to Private to stop sharing.");
  await expect.poll(() => modeOf(houseId)).toBe("OPEN");
  expect((await sql(`SELECT action FROM "AuditLog" WHERE "houseId" = $1 AND action LIKE 'share-%'`, [houseId])).map((r) => r.action)).toEqual(["share-open"]);
  // the choice survives a reload; the page does not scroll sideways at phone width
  await page.reload();
  await expect(page.getByRole("radio", { name: /Open link/ })).toBeChecked();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);

  // a project with no live version has no link yet
  const fresh = await newProject(olive, "Unbuilt");
  await page.goto(`/projects/${fresh.id}`);
  await expect(page.getByTestId("share-link-none")).toContainText("Not built yet");
  await expect(page.getByTestId("share-link")).toHaveCount(0);
  // ... and Open does not expose it: no version, nothing to see, anonymous still goes to login
  expect((await setMode(olive, fresh.id, "OPEN")).status()).toBe(200);
  expect((await anon.get(`/h/${fresh.slug}`, { maxRedirects: 0 })).status()).toBe(307);
  await ctx.close();
});

test("Open: anonymous views the page and the live files, uncached; nothing else opens", async () => {
  expect(await modeOf(houseId)).toBe("OPEN");
  const page = await anon.get(`/h/${slug}`, { maxRedirects: 0 });
  expect(page.status()).toBe(200);
  const html = await page.text();
  expect(html).toContain(`data-asset-base="/api/h/${slug}/asset/1/"`);
  expect(html).not.toContain("data-layout-url");          // rearranging stays in the visitor's browser
  notCacheable(page.headers()["cache-control"]);
  const f = await anon.get(asset(slug));
  expect(f.status()).toBe(200);
  expect(await f.text()).toBe("olive:house.glb");
  expect(f.headers()["cache-control"]).toBe("private, no-store");
  notCacheable(f.headers()["cache-control"]);
  expect((await anon.get(asset(slug, 2))).status()).toBe(404);            // live version only
  expect((await anon.get(asset(slug, 1, "..%2Fhouse.glb"))).status()).toBe(404);
  const anonLayout = await anon.get(`/api/h/${slug}/layout`);
  expect(anonLayout.status()).toBe(200);
  expect(await anonLayout.json()).toEqual({ version: 1, items: [], updatedAt: null });
  expect((await anon.put(`/api/h/${slug}/layout`, { headers: jsonHeaders(), data: JSON.stringify({ version: 1, items: [] }) })).status()).toBe(401);
  // a signed-in stranger may view through the link too, but saves nothing; a member keeps the long cache and a layout URL
  expect((await nora.get(`/h/${slug}`)).status()).toBe(200);
  expect((await nora.get(asset(slug))).headers()["cache-control"]).toBe("private, no-store");
  expect((await nora.put(`/api/h/${slug}/layout`, { headers: jsonHeaders(), data: JSON.stringify({ version: 1, items: [] }) })).status()).toBe(403);
  expect(await (await olive.get(`/h/${slug}`)).text()).toContain(`data-layout-url="/api/h/${slug}/layout"`);
  expect((await olive.get(asset(slug))).headers()["cache-control"]).toBe("private, max-age=31536000, immutable");
  expect((await sql(`SELECT count(*)::int AS n FROM "AuditLog" WHERE "houseId" = $1 AND action = 'open-link' AND "userId" IS NULL`, [houseId]))[0].n).toBeGreaterThan(0);

  // another (private) house, the owner pages and every other API stay closed to the anonymous visitor
  expect((await anon.get(`/h/${otherSlug}`, { maxRedirects: 0 })).status()).toBe(307);
  expect((await anon.get(asset(otherSlug))).status()).toBe(401);
  expect((await anon.get(`/api/h/${otherSlug}/layout`)).status()).toBe(401);
  expect((await nora.get(asset(otherSlug))).status()).toBe(200);           // (its owner still can)
  for (const p of ["/projects", `/projects/${houseId}`, "/admin", `/admin/trace/${houseId}`]) {
    const r = await anon.get(p, { maxRedirects: 0 });
    expect(r.status(), p).toBe(307);
    expect(r.headers().location, p).toContain("/login");
  }
  for (const [method, p] of [["get", `/api/projects/${houseId}/status`], ["post", `/api/projects/${houseId}/build`], ["post", `/api/projects/${houseId}/invite`],
    ["put", `/api/projects/${houseId}/share`], ["get", `/api/admin/trace/${houseId}/1`], ["get", `/api/admin/trace/${houseId}/1/image`]] as const) {
    const r = await anon[method](p, { headers: jsonHeaders(), data: method === "get" ? undefined : JSON.stringify({ mode: "OPEN", username: NORA.username }) });
    expect(r.status(), `${method} ${p}`).toBe(401);
  }
  expect((await anon.put(`/api/admin/houses/${slug}/versions/9/files/a.json`, { data: "x" })).status()).toBe(401);
  expect((await anon.post(`/api/admin/houses/${slug}/versions/1/commit`)).status()).toBe(401);
  expect((await anon.post("/api/worker/jobs/claim", { headers: jsonHeaders(), data: "{}" })).status()).toBe(401);
  // nora (signed in, not the owner) still cannot touch olive's project
  expect((await nora.get(`/projects/${houseId}`)).status()).toBe(403);
  expect((await nora.get(`/api/projects/${houseId}/status`)).status()).toBe(403);
});

test("back to Private: anonymous is refused on the very next request", async () => {
  const r = await setMode(olive, houseId, "PRIVATE");
  expect(r.status()).toBe(200);
  expect(await r.json()).toEqual({ ok: true, mode: "PRIVATE" });
  expect((await anon.get(`/h/${slug}`, { maxRedirects: 0 })).status()).toBe(307);
  expect((await anon.get(asset(slug))).status()).toBe(401);
  expect((await anon.get(`/api/h/${slug}/layout`)).status()).toBe(401);
  expect((await nora.get(`/h/${slug}`)).status()).toBe(403);
  expect((await nora.get(asset(slug))).status()).toBe(403);
  expect((await olive.get(asset(slug))).status()).toBe(200);
  // an admin may switch any project too, and each real change is audited once
  expect((await setMode(admin, houseId, "PRIVATE")).status()).toBe(200);
  expect((await sql(`SELECT action FROM "AuditLog" WHERE "houseId" = $1 AND action LIKE 'share-%' ORDER BY at`, [houseId])).map((x) => x.action)).toEqual(["share-open", "share-private"]);
});
