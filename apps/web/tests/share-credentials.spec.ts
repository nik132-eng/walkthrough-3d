import { expect, request as pwRequest, test, type APIRequestContext } from "@playwright/test";
import { Client } from "pg";

// Share mode CREDENTIALS ("Link with username and password"): /h/<slug> asks for the house's own username and password;
// right -> a signed httpOnly cookie for /h/<slug> and /api/h/<slug> only; wrong -> refused; 5 failures per house and IP
// in 15 minutes; other houses stay closed; a new password or another mode revokes every visitor at once.
const ADMIN = { username: "owner", password: "correct-horse-battery" };
const PIA = { username: "pia-creds", password: "pias-long-password" };
const QUIN = { username: "quin-creds", password: "quins-long-password" };
const FILES = ["assets.json", "house.glb", "plan.json", "lightmaps.json", "materials.json"];
test.describe.configure({ mode: "serial" });

let origin = "";
let admin: APIRequestContext, pia: APIRequestContext, quin: APIRequestContext;
let houseId = "", slug = "", otherId = "", otherSlug = "", password = "";

async function sql<T = Record<string, unknown>>(q: string, args: unknown[] = []) {
  const c = new Client({ connectionString: process.env.TEST_DATABASE_URL ?? "postgresql://wt@localhost:54329/wt_test" });
  await c.connect();
  try { return (await c.query(q, args)).rows as T[]; } finally { await c.end(); }
}
const signIn = async (baseURL: string, u: { username: string; password: string }) => {
  const api = await pwRequest.newContext({ baseURL });
  const r = await api.post("/api/login", { form: { ...u, next: "/" }, maxRedirects: 0 });
  expect(r.headers().location).not.toContain("error");
  return api;
};
const jsonHeaders = () => ({ Origin: origin, "Content-Type": "application/json" });
const share = (api: APIRequestContext, id: string, body: unknown) => api.put(`/api/projects/${id}/share`, { headers: jsonHeaders(), data: JSON.stringify(body) });
const asset = (s: string, f = "house.glb") => `/api/h/${s}/asset/1/${f}`;
/** A fresh browser-like visitor (own cookie jar, own IP). */
const visitor = async (baseURL: string, ip: string) => pwRequest.newContext({ baseURL, extraHTTPHeaders: { "X-Forwarded-For": ip } });
const unlock = (v: APIRequestContext, s: string, username: string, pw: string, extra: Record<string, string> = {}) =>
  v.post(`/api/h/${s}/unlock`, { form: { username, password: pw }, headers: { Origin: origin, ...extra }, maxRedirects: 0 });

async function newProject(api: APIRequestContext, name: string) {
  const r = await api.post("/api/projects", { headers: jsonHeaders(), data: JSON.stringify({ name }) });
  expect(r.status()).toBe(201);
  return (await r.json()) as { id: string; slug: string };
}
async function publish(s: string, tag: string) {
  for (const f of FILES) expect((await admin.put(`/api/admin/houses/${s}/versions/1/files/${f}`, { data: Buffer.from(`${tag}:${f}`) })).status(), f).toBe(200);
  expect((await admin.post(`/api/admin/houses/${s}/versions/1/commit`)).status()).toBe(200);
}

test.beforeAll(async ({ baseURL }) => {
  origin = new URL(baseURL!).origin;
  const signup = async (u: typeof PIA, ip: string) => (await pwRequest.newContext({ baseURL })).post("/api/signup", { form: u, headers: { "X-Forwarded-For": ip }, maxRedirects: 0 });
  expect((await signup(PIA, "10.8.0.1")).status()).toBe(303);
  expect((await signup(QUIN, "10.8.0.2")).status()).toBe(303);
  admin = await signIn(baseURL!, ADMIN);
  pia = await signIn(baseURL!, PIA);
  quin = await signIn(baseURL!, QUIN);
  ({ id: houseId, slug } = await newProject(pia, "Pia Home"));
  ({ id: otherId, slug: otherSlug } = await newProject(quin, "Quin Home"));
  await publish(slug, "pia");
  await publish(otherSlug, "quin");
});

test("turn on: owner only, rules, password returned once and stored only as a hash", async ({ baseURL }) => {
  expect((await share(quin, houseId, { mode: "CREDENTIALS", username: "guest" })).status()).toBe(403);
  expect((await (await visitor(baseURL!, "10.8.1.1")).put(`/api/projects/${houseId}/share`, { headers: jsonHeaders(), data: JSON.stringify({ mode: "CREDENTIALS", username: "guest" }) })).status()).toBe(401);
  expect((await share(pia, houseId, { mode: "CREDENTIALS" })).status()).toBe(400);                    // no username yet
  expect((await share(pia, houseId, { mode: "CREDENTIALS", username: "x" })).status()).toBe(400);
  expect((await share(pia, houseId, { mode: "CREDENTIALS", username: "guest", password: "short" })).status()).toBe(400);
  const r = await share(pia, houseId, { mode: "CREDENTIALS", username: "Family", password: "sunny-porch-42" });
  expect(r.status()).toBe(200);
  expect(await r.json()).toEqual({ ok: true, mode: "CREDENTIALS", username: "family", password: "sunny-porch-42", generated: false });
  password = "sunny-porch-42";
  const row = (await sql<{ m: string; u: string; h: string }>(`SELECT "shareMode"::text AS m, "shareUsername" AS u, "sharePasswordHash" AS h FROM "House" WHERE id = $1`, [houseId]))[0];
  expect(row.m).toBe("CREDENTIALS");
  expect(row.u).toBe("family");
  expect(row.h).toMatch(/^\$argon2id\$/);
  expect(row.h).not.toContain(password);
});

test("visitor: form, wrong password refused, right one opens the page and files (uncached), cookie scoped to this house", async ({ baseURL }) => {
  const v = await visitor(baseURL!, "10.8.2.1");
  const page = await v.get(`/h/${slug}`, { maxRedirects: 0 });
  expect(page.status()).toBe(200);
  const html = await page.text();
  expect(html).toContain('data-testid="unlock"');
  expect(html).not.toContain("data-asset-base");
  expect(page.headers()["cache-control"]).toContain("no-store");
  expect((await v.get(asset(slug))).status()).toBe(401);

  for (const [u, p] of [["family", "wrong-password"], ["nobody", password], ["", ""]]) {
    const r = await unlock(v, slug, u, p);
    expect(r.status()).toBe(303);
    expect(r.headers().location).toBe(`${baseURL}/h/${slug}?error=1`);
    expect(r.headers()["set-cookie"]).toBeUndefined();
  }
  expect((await unlock(v, slug, "family", password, { Origin: "http://evil.example" })).status()).toBe(403);
  const ok = await unlock(v, slug, "FAMILY", password);           // the username is not case-sensitive
  expect(ok.status()).toBe(303);
  expect(ok.headers().location).toBe(`${baseURL}/h/${slug}`);
  const cookies = ok.headersArray().filter((h) => h.name.toLowerCase() === "set-cookie").map((h) => h.value);
  expect(cookies).toHaveLength(2);
  for (const c of cookies) {
    expect(c).toMatch(/^wt_share=[a-z0-9]+\.\d+\.[A-Za-z0-9_-]+;/);
    expect(c).toContain("HttpOnly");
    expect(c).toContain("SameSite=Lax");
  }
  expect(cookies.some((c) => c.includes(`Path=/h/${slug};`))).toBe(true);
  expect(cookies.some((c) => c.includes(`Path=/api/h/${slug};`))).toBe(true);

  const opened = await v.get(`/h/${slug}`);
  expect(opened.status()).toBe(200);
  expect(await opened.text()).toContain(`data-asset-base="/api/h/${slug}/asset/1/"`);
  const f = await v.get(asset(slug));
  expect(f.status()).toBe(200);
  expect(await f.text()).toBe("pia:house.glb");
  expect(f.headers()["cache-control"]).toBe("private, no-store");
  expect(await (await v.get(`/api/h/${slug}/layout`)).json()).toEqual({ version: 1, items: [], updatedAt: null });
  expect((await v.put(`/api/h/${slug}/layout`, { headers: jsonHeaders(), data: JSON.stringify({ version: 1, items: [] }) })).status()).toBe(401);

  // other houses stay closed, even with this cookie copied onto their paths
  const raw = cookies[0].split(";")[0].split("=")[1];
  expect((await v.get(`/h/${otherSlug}`, { maxRedirects: 0 })).status()).toBe(307);
  expect((await v.get(asset(otherSlug))).status()).toBe(401);
  const forged = await pwRequest.newContext({ baseURL, extraHTTPHeaders: { Cookie: `wt_share=${raw}` } });
  expect((await forged.get(asset(otherSlug))).status()).toBe(401);
  expect((await forged.get(asset(slug))).status()).toBe(200);                    // (the same value on its own house works)
  const tampered = raw.replace(/\.(\d+)\./, (_m, e) => `.${Number(e) + 99999}.`);
  expect((await (await pwRequest.newContext({ baseURL, extraHTTPHeaders: { Cookie: `wt_share=${tampered}` } })).get(asset(slug))).status()).toBe(401);
  // unlocking another house's form does nothing (it is not in this mode)
  const r = await unlock(v, otherSlug, "family", password);
  expect(r.headers().location).toBe(`${baseURL}/h/${otherSlug}`);
  expect(r.headers()["set-cookie"]).toBeUndefined();
  // signed-in members need no password: the owner opens it as before
  expect(await (await pia.get(`/h/${slug}`)).text()).toContain("data-layout-url");
  expect((await sql(`SELECT count(*)::int AS n FROM "AuditLog" WHERE "houseId" = $1 AND action = 'share-unlock-fail'`, [houseId]))[0].n).toBe(3);
});

test("rate limit: 5 failures per house and IP, then even the right password waits; other IPs are not blocked", async ({ baseURL }) => {
  const v = await visitor(baseURL!, "10.8.3.1");
  for (let i = 0; i < 5; i++) expect((await unlock(v, slug, "family", `wrong-${i}-password`)).headers().location).toContain("error=1");
  const blocked = await unlock(v, slug, "family", password);
  expect(blocked.headers().location).toContain("error=2");
  expect(blocked.headers()["set-cookie"]).toBeUndefined();
  expect((await v.get(asset(slug))).status()).toBe(401);
  const other = await visitor(baseURL!, "10.8.3.2");
  expect((await unlock(other, slug, "family", password)).headers().location).toBe(`${baseURL}/h/${slug}`);
});

test("revoke: a new password signs out every visitor at once; switching mode does too", async ({ baseURL }) => {
  const v = await visitor(baseURL!, "10.8.4.1");
  expect((await unlock(v, slug, "family", password)).headers().location).toBe(`${baseURL}/h/${slug}`);
  expect((await v.get(asset(slug))).status()).toBe(200);
  const r = await share(pia, houseId, { mode: "CREDENTIALS" });              // keep the username, generate a password
  expect(r.status()).toBe(200);
  const j = await r.json();
  expect(j.username).toBe("family");
  expect(j.generated).toBe(true);
  expect(j.password).toMatch(/^[a-z2-9]{4}-[a-z2-9]{4}-[a-z2-9]{4}$/);
  expect((await v.get(asset(slug))).status()).toBe(401);                    // old cookie dead on the next request
  expect(await (await v.get(`/h/${slug}`)).text()).toContain('data-testid="unlock"');
  expect((await unlock(v, slug, "family", password)).headers().location).toContain("error=1");   // old password dead
  expect((await unlock(v, slug, "family", j.password)).headers().location).toBe(`${baseURL}/h/${slug}`);
  expect((await v.get(asset(slug))).status()).toBe(200);

  // switching to Private: the cookie stops working and the page is the old login redirect
  expect(await (await share(pia, houseId, { mode: "PRIVATE" })).json()).toEqual({ ok: true, mode: "PRIVATE" });
  expect((await v.get(asset(slug))).status()).toBe(401);
  expect((await v.get(`/h/${slug}`, { maxRedirects: 0 })).status()).toBe(307);
  const row = (await sql<{ u: string | null; h: string | null }>(`SELECT "shareUsername" AS u, "sharePasswordHash" AS h FROM "House" WHERE id = $1`, [houseId]))[0];
  expect(row).toEqual({ u: null, h: null });
  // back to the password mode with the SAME password: old cookies stay dead (new hash, new key)
  expect((await share(pia, houseId, { mode: "CREDENTIALS", username: "family", password: j.password })).status()).toBe(200);
  expect((await v.get(asset(slug))).status()).toBe(401);
  // switching to Open drops the credentials too
  expect((await share(admin, houseId, { mode: "OPEN" })).status()).toBe(200);
  expect((await sql(`SELECT "sharePasswordHash" AS h FROM "House" WHERE id = $1`, [houseId]))[0].h).toBeNull();
  expect((await share(pia, houseId, { mode: "PRIVATE" })).status()).toBe(200);
  const acts = (await sql<{ action: string }>(`SELECT action FROM "AuditLog" WHERE "houseId" = $1 AND action LIKE 'share-%' AND action NOT LIKE 'share-unlock%' ORDER BY at`, [houseId])).map((x) => x.action);
  expect(acts).toEqual(["share-credentials", "share-credentials-new-password", "share-private", "share-credentials", "share-open", "share-private"]);
});

test("owner page: choose the password mode, password shown once, copy the credentials message (390 px)", async ({ browser }) => {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, permissions: ["clipboard-read", "clipboard-write"] });
  const page = await ctx.newPage();
  await page.goto("/login");
  await page.getByLabel("Username").fill(PIA.username);
  await page.getByLabel("Password").fill(PIA.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.goto(`/projects/${houseId}`);
  await page.getByRole("radio", { name: /Link with username and password/ }).check();
  await page.getByLabel("Username for the link").fill("guests");
  await page.getByRole("button", { name: "Turn on" }).click();
  await expect(page.getByTestId("share-username")).toHaveText("guests");
  const pw = (await page.getByTestId("share-password").textContent())!;
  expect(pw).toMatch(/^[a-z2-9]{4}-[a-z2-9]{4}-[a-z2-9]{4}$/);
  await page.getByRole("button", { name: "Copy credentials message" }).click();
  await expect(page.getByRole("button", { name: "Copied" })).toBeVisible();
  const clip = await page.evaluate(() => navigator.clipboard.readText());
  expect(clip).toContain(`/h/${slug}`);
  expect(clip).toContain("Username: guests");
  expect(clip).toContain(`Password: ${pw}`);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  // after a reload the password is gone from the page (only its hash is stored); the message then has no password line
  await page.reload();
  await expect(page.getByRole("radio", { name: /Link with username and password/ })).toBeChecked();
  await expect(page.getByTestId("share-password")).toHaveCount(0);
  await page.getByRole("button", { name: "Copy credentials message" }).click();
  expect(await page.evaluate(() => navigator.clipboard.readText())).not.toContain("Password:");
  // a visitor at 390 px unlocks with the shown password
  const vctx = await browser.newContext({ viewport: { width: 390, height: 844 } });
  const v = await vctx.newPage();
  await v.goto(`/h/${slug}`);
  await v.getByLabel("Username").fill("guests");
  await v.getByLabel("Password").fill(pw);
  await v.getByRole("button", { name: "Open the walkthrough" }).click();
  await expect(v.locator(`[data-asset-base="/api/h/${slug}/asset/1/"]`)).toBeAttached();
  await share(pia, houseId, { mode: "PRIVATE" });
});
