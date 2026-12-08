import { NextResponse } from "next/server";
import { sameOrigin } from "@/lib/access";
import { COOKIE, cookieOptions, createSession, hashPassword } from "@/lib/auth";
import { db } from "@/lib/db";
import { recordFailure, tooMany } from "@/lib/ratelimit";
import { signupAllowed } from "@/lib/signup";

const back = (req: Request, path: string) => NextResponse.redirect(new URL(path, req.url), 303);
export const USERNAME = /^[a-z0-9._-]{3,40}$/;   // same rules as the admin's createUser
const EMAIL = /^[^\s@]{1,64}@[^\s@]{1,190}\.[^\s@]{2,}$/;

/** Public sign-up: a VIEWER account that can create its own projects. Every attempt counts against the IP
 *  (5 per 15 minutes, the login limiter's table and window), so accounts cannot be mass-created from one address. */
export async function POST(req: Request) {
  if (!sameOrigin(req)) return new NextResponse("Bad origin", { status: 403 });
  if (!signupAllowed()) return back(req, "/signup?error=closed");   // closed (default): nothing is created, nothing counted
  const f = await req.formData();
  const username = String(f.get("username") ?? "").trim().toLowerCase().slice(0, 80);
  const password = String(f.get("password") ?? "").slice(0, 200);
  const email = String(f.get("email") ?? "").trim().slice(0, 254);
  const ip = req.headers.get("x-forwarded-for")?.split(",")[0]?.trim() || "local";
  const key = `signup|${ip}`;

  if (await tooMany(key)) return back(req, "/signup?error=rate");
  await recordFailure(key);
  if (!USERNAME.test(username)) return back(req, "/signup?error=username");
  if (password.length < 10) return back(req, "/signup?error=password");
  if (email && !EMAIL.test(email)) return back(req, "/signup?error=email");
  if (await db.user.findUnique({ where: { username } })) return back(req, "/signup?error=taken");
  const user = await db.user.create({ data: { username, passwordHash: await hashPassword(password), role: "VIEWER", email: email || null } })
    .catch(() => null);   // a parallel sign-up took the name between the check and the insert
  if (!user) return back(req, "/signup?error=taken");
  await db.auditLog.create({ data: { userId: user.id, action: "signup" } });
  const { token, expiresAt } = await createSession(user.id);
  const res = back(req, "/projects");
  res.cookies.set(COOKIE, token, cookieOptions(expiresAt));
  return res;
}
