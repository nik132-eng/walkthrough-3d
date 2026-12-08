import { randomInt } from "node:crypto";
import { currentUser } from "./auth";
import { json, strictSameOrigin } from "./trace/server";

/** Admin JSON API guard: strict same-origin (writes), signed in, role ADMIN; else the refusing response. */
export async function adminGuard(req: Request) {
  if (!strictSameOrigin(req)) return { error: json({ error: "Bad origin" }, 403) };
  if (!(req.headers.get("content-type") ?? "").toLowerCase().startsWith("application/json")) return { error: json({ error: "JSON only" }, 415) };
  const user = await currentUser();
  if (!user) return { error: json({ error: "Sign in" }, 401) };
  if (user.role !== "ADMIN") return { error: json({ error: "Admin only" }, 403) };
  return { user };
}

/** Easy to read out or type on a phone: 3 groups of 4 from 31 letters/digits without look-alikes (~59 bits). */
const ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789";
export function generatePassword(groups = 3) {
  return Array.from({ length: groups }, () => Array.from({ length: 4 }, () => ALPHABET[randomInt(ALPHABET.length)]).join("")).join("-");
}

export const USERNAME = /^[a-z0-9._-]{3,40}$/;
export const USERNAME_RULE = "Username: 3 to 40 of a-z 0-9 . _ -";
