import { createHash, randomBytes } from "node:crypto";
import { hash, verify } from "@node-rs/argon2";
import { cookies } from "next/headers";
import { forbidden, redirect } from "next/navigation";
import { db } from "./db";

export const COOKIE = "wt_session";
const SESSION_DAYS = 14;
const ARGON = { algorithm: 2, memoryCost: 19456, timeCost: 2, parallelism: 1 } as const; // argon2id, OWASP minimum
// verified when the username does not exist, so a miss takes as long as a wrong password
let dummy: Promise<string> | undefined;

export const hashPassword = (p: string) => hash(p, ARGON);

export async function checkPassword(user: { passwordHash: string } | null, password: string) {
  dummy ??= hash("not-a-real-password", ARGON);
  const ok = await verify(user ? user.passwordHash : await dummy, password).catch(() => false);
  return Boolean(user) && ok;
}

const sha = (s: string) => createHash("sha256").update(s).digest("hex");

export async function createSession(userId: string) {
  const token = randomBytes(32).toString("base64url");
  const expiresAt = new Date(Date.now() + SESSION_DAYS * 864e5);
  await db.session.create({ data: { tokenHash: sha(token), userId, expiresAt } });
  return { token, expiresAt };
}

export const cookieOptions = (expires: Date) =>
  ({ httpOnly: true, secure: process.env.NODE_ENV === "production", sameSite: "lax", path: "/", expires }) as const;

export async function currentUser() {
  const token = (await cookies()).get(COOKIE)?.value;
  if (!token) return null;
  const s = await db.session.findUnique({ where: { tokenHash: sha(token) }, include: { user: true } });
  return s && s.expiresAt > new Date() ? s.user : null;
}

export async function destroySession() {
  const jar = await cookies();
  const token = jar.get(COOKIE)?.value;
  if (token) await db.session.deleteMany({ where: { tokenHash: sha(token) } });
  jar.delete(COOKIE);
}

export async function requireAdmin() {
  const u = await currentUser();
  if (!u) redirect("/login?next=/admin");
  if (u.role !== "ADMIN") forbidden();
  return u;
}

/** Only same-site relative paths: blocks https://evil.example and //evil.example after login. */
export const safeNext = (n: unknown) => (typeof n === "string" && /^\/(?!\/|\\)/.test(n) ? n : "/");
