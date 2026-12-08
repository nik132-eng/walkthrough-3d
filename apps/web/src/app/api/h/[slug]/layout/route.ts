import { NextResponse } from "next/server";
import { canView, SLUG, viewAccess } from "@/lib/access";
import { currentUser } from "@/lib/auth";
import { db } from "@/lib/db";
import { parseLayout, planOf, readCapped } from "@/lib/layout";
import { shareUnlocked } from "@/lib/share";

type Ctx = { params: Promise<{ slug: string }> };
const json = (body: unknown, status = 200) =>
  NextResponse.json(body, { status, headers: { "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff" } });

/** The signed-in user and a house they may open as a member, or the response that refuses them (the old rules, same as
 *  the asset route before Open links; an Open link never counts here, so it cannot save layouts). */
async function guard(slug: string) {
  const user = await currentUser();
  if (!user) return { error: json({ error: "Sign in" }, 401) };
  const house = SLUG.test(slug) ? await db.house.findUnique({ where: { slug } }) : null;
  if (!house || !(await canView(user, house.id))) return { error: json({ error: "No access" }, 403) };   // missing = no access
  if (house.activeVersion < 1) return { error: json({ error: "No published version" }, 404) };
  return { user, house };
}

/** The user's own layout for the live version (empty when they never moved anything). A visitor whose only access is
 *  the Open link has no saved layout: always empty (the page gives them no layout URL; rearranging stays in the browser). */
export async function GET(_req: Request, { params }: Ctx) {
  const slug = (await params).slug;
  const g = await guard(slug);
  if (g.error) {
    const user = await currentUser();
    const house = SLUG.test(slug) ? await db.house.findUnique({ where: { slug } }) : null;
    if (house && (await viewAccess(user, house, await shareUnlocked(house))) === "link") return json({ version: house.activeVersion, items: [], updatedAt: null });
    return g.error;
  }
  const row = await db.layout.findUnique({ where: { userId_houseId_version: { userId: g.user.id, houseId: g.house.id, version: g.house.activeVersion } } });
  return json({ version: g.house.activeVersion, items: row ? row.items : [], updatedAt: row?.updatedAt ?? null });
}

/** Save the user's layout. Same-origin JSON only; ids must be movable pieces of the live version's plan.json. */
export async function PUT(req: Request, { params }: Ctx) {
  // CSRF: a browser always sends Origin on PUT; require it to match, and require a JSON body (a plain HTML form cannot send one)
  const origin = req.headers.get("origin");
  let sameHost = false;
  try { sameHost = !!origin && new URL(origin).host === req.headers.get("host"); } catch { sameHost = false; }
  if (!sameHost) return json({ error: "Bad origin" }, 403);
  if (!(req.headers.get("content-type") ?? "").toLowerCase().startsWith("application/json")) return json({ error: "JSON only" }, 415);
  const g = await guard((await params).slug);
  if (g.error) return g.error;
  const text = await readCapped(req);
  if (text === null) return json({ error: "Too large" }, 413);
  let body: unknown;
  try { body = JSON.parse(text); } catch { return json({ error: "Bad JSON" }, 400); }
  const plan = await planOf(g.house, g.house.activeVersion);
  if (!plan) return json({ error: "This version has no plan" }, 409);
  const parsed = parseLayout(plan, body);
  if (typeof parsed === "string") return json({ error: parsed }, 400);
  if (parsed.version !== g.house.activeVersion) return json({ error: "The house has a newer version; reload the page" }, 409);
  const where = { userId_houseId_version: { userId: g.user.id, houseId: g.house.id, version: parsed.version } };
  if (parsed.items.length) {
    await db.layout.upsert({ where, create: { userId: g.user.id, houseId: g.house.id, version: parsed.version, items: parsed.items }, update: { items: parsed.items } });
  } else {
    await db.layout.deleteMany({ where: { userId: g.user.id, houseId: g.house.id, version: parsed.version } });   // reset to the designer layout
  }
  await db.auditLog.create({ data: { userId: g.user.id, houseId: g.house.id, action: parsed.items.length ? "layout-save" : "layout-reset" } });
  return json({ ok: true, version: parsed.version, items: parsed.items });
}
