import { db } from "./db";

type U = { id: string; role: "ADMIN" | "VIEWER" };

/** May this user open this house? Admins see every house; others need a non-expired grant. */
export async function canView(user: U | null, houseId: string) {
  if (!user) return false;
  if (user.role === "ADMIN") return true;
  const g = await db.houseAccess.findUnique({ where: { userId_houseId: { userId: user.id, houseId } } });
  return Boolean(g && (!g.expiresAt || g.expiresAt > new Date()));
}

/** Same-origin check for state-changing requests (cookies are SameSite=Lax as well). */
export function sameOrigin(req: Request) {
  const o = req.headers.get("origin");
  if (!o) return true;
  try { return new URL(o).host === req.headers.get("host"); } catch { return false; }   // Origin "null" must be refused, not crash
}

export const SLUG = /^[a-z0-9]+(-[a-z0-9]+)*$/;
/** One path segment of a house file: no dots-only names, no slashes, no odd characters. */
export const SEGMENT = /^(?!\.+$)[A-Za-z0-9._-]{1,120}$/;
export const safePath = (parts: string[]) => parts.length > 0 && parts.length <= 4 && parts.every((p) => SEGMENT.test(p));
