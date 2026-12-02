import { NextResponse } from "next/server";
import { checkPassword, COOKIE, cookieOptions, createSession, safeNext } from "@/lib/auth";
import { sameOrigin } from "@/lib/access";
import { db } from "@/lib/db";
import { attemptKey, clearFailures, recordFailure, tooMany } from "@/lib/ratelimit";

const back = (req: Request, path: string) => NextResponse.redirect(new URL(path, req.url), 303);

export async function POST(req: Request) {
  if (!sameOrigin(req)) return new NextResponse("Bad origin", { status: 403 });
  const f = await req.formData();
  const username = String(f.get("username") ?? "").trim().toLowerCase().slice(0, 80);
  const password = String(f.get("password") ?? "").slice(0, 200);
  const next = safeNext(f.get("next"));
  const ip = req.headers.get("x-forwarded-for")?.split(",")[0]?.trim() || "local";
  const key = attemptKey(username, ip);

  if (await tooMany(key)) return back(req, `/login?error=2&next=${encodeURIComponent(next)}`);
  const user = await db.user.findUnique({ where: { username } });
  if (!(await checkPassword(user, password)) || !user) {
    await recordFailure(key);
    return back(req, `/login?error=1&next=${encodeURIComponent(next)}`);
  }
  await clearFailures(key);
  const { token, expiresAt } = await createSession(user.id);
  const res = back(req, next);
  res.cookies.set(COOKIE, token, cookieOptions(expiresAt));
  return res;
}
