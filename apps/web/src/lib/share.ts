import { createHash, createHmac, timingSafeEqual } from "node:crypto";
import { verify } from "@node-rs/argon2";
import { cookies } from "next/headers";

/* Share mode CREDENTIALS: a link that asks for a username and password set per house by the owner or an admin.
 * Unlocking sets a signed, httpOnly cookie "wt_share" twice, scoped to /h/<slug> and /api/h/<slug> (a cookie has one path).
 * Value: <houseId>.<expiry, unix s>.<HMAC-SHA256>; the HMAC key is derived from the house's current password hash, so a
 * new password invalidates every cookie at once, and leaving the mode clears the hash (and so the cookies) too. */

export const SHARE_COOKIE = "wt_share";
export const SHARE_DAYS = 14;
export const SHARE_USERNAME = /^[a-z0-9._-]{3,40}$/;
type House = { id: string; slug: string; shareMode: string; sharePasswordHash: string | null };

const sha = (s: string) => createHash("sha256").update(s).digest();
const keyFor = (hash: string) => sha(`wt-share-cookie|${process.env.SHARE_COOKIE_SECRET ?? ""}|${hash}`);

export function signShare(house: House, now = Date.now()) {
  if (!house.sharePasswordHash) throw new Error("no share password");
  const exp = Math.floor(now / 1000) + SHARE_DAYS * 86400;
  const payload = `${house.id}.${exp}`;
  const mac = createHmac("sha256", keyFor(house.sharePasswordHash)).update(payload).digest("base64url");
  return { value: `${payload}.${mac}`, expires: new Date(exp * 1000) };
}

export function verifyShare(house: House, value: string | undefined, now = Date.now()) {
  if (!value || house.shareMode !== "CREDENTIALS" || !house.sharePasswordHash) return false;
  const parts = value.split(".");
  if (parts.length !== 3 || parts[0] !== house.id || !/^\d{1,12}$/.test(parts[1]) || Number(parts[1]) * 1000 <= now) return false;
  const want = createHmac("sha256", keyFor(house.sharePasswordHash)).update(`${parts[0]}.${parts[1]}`).digest();
  const got = Buffer.from(parts[2], "base64url");
  return got.length === want.length && timingSafeEqual(got, want);
}

/** Does this request carry a valid unlock cookie for this house? */
export async function shareUnlocked(house: House) {
  if (house.shareMode !== "CREDENTIALS") return false;
  const jar = await cookies();
  return jar.getAll(SHARE_COOKIE).some((c) => verifyShare(house, c.value));
}

/** Username (case-insensitive) and password against the house's: constant-time on the name, argon2id on the password,
 *  and the password is always verified (a wrong name takes as long as a wrong password). */
export async function checkShareLogin(house: { shareUsername: string | null; sharePasswordHash: string | null }, username: string, password: string) {
  if (!house.shareUsername || !house.sharePasswordHash) return false;
  const nameOk = timingSafeEqual(sha(username.trim().toLowerCase()), sha(house.shareUsername));
  const passOk = await verify(house.sharePasswordHash, password).catch(() => false);
  return nameOk && passOk;
}

/** Set-Cookie header values for both paths (ResponseCookies keeps one cookie per name, so these are written by hand). */
export function shareCookieHeaders(slug: string, value: string, expires: Date) {
  const secure = process.env.NODE_ENV === "production" ? "; Secure" : "";
  return [`/h/${slug}`, `/api/h/${slug}`].map((path) =>
    `${SHARE_COOKIE}=${value}; Path=${path}; Expires=${expires.toUTCString()}; HttpOnly; SameSite=Lax${secure}`);
}
