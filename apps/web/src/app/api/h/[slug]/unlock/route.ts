import { NextResponse } from "next/server";
import { SLUG, sameOrigin } from "@/lib/access";
import { db } from "@/lib/db";
import { clearFailures, recordFailure, tooMany } from "@/lib/ratelimit";
import { checkShareLogin, shareCookieHeaders, signShare } from "@/lib/share";

type Ctx = { params: Promise<{ slug: string }> };
const back = (req: Request, path: string) => {
  const r = NextResponse.redirect(new URL(path, req.url), 303);
  r.headers.set("Cache-Control", "no-store");
  return r;
};

/** A visitor of a link with username and password (form POST username, password). Right: the unlock cookie for this house
 *  (both paths) and back to /h/<slug>. Wrong: /h/<slug>?error=1. Five failures per house and IP in 15 minutes (the login
 *  limiter's table and window), then ?error=2 even for the right password. Any other house or mode: back to /h/<slug>,
 *  which applies the usual rules (so this route says nothing about houses that are not shared this way). */
export async function POST(req: Request, { params }: Ctx) {
  const slug = (await params).slug;
  if (!sameOrigin(req)) return new NextResponse("Bad origin", { status: 403, headers: { "Cache-Control": "no-store" } });
  if (!SLUG.test(slug)) return new NextResponse("Not found", { status: 404 });
  const house = await db.house.findUnique({ where: { slug } });
  const page = `/h/${slug}`;
  if (!house || house.shareMode !== "CREDENTIALS" || house.activeVersion < 1 || !house.sharePasswordHash) return back(req, page);
  const f = await req.formData().catch(() => null);
  const username = String(f?.get("username") ?? "").slice(0, 80);
  const password = String(f?.get("password") ?? "").slice(0, 200);
  const ip = req.headers.get("x-forwarded-for")?.split(",")[0]?.trim() || "local";
  const key = `share|${house.id}|${ip}`;
  if (await tooMany(key)) return back(req, `${page}?error=2`);
  if (!(await checkShareLogin(house, username, password))) {
    await recordFailure(key);
    await db.auditLog.create({ data: { houseId: house.id, action: "share-unlock-fail" } });
    return back(req, `${page}?error=1`);
  }
  await clearFailures(key);
  await db.auditLog.create({ data: { houseId: house.id, action: "share-unlock" } });
  const { value, expires } = signShare(house);
  const res = back(req, page);
  for (const c of shareCookieHeaders(slug, value, expires)) res.headers.append("Set-Cookie", c);
  return res;
}
