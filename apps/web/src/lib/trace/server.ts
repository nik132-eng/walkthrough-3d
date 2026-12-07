import { NextResponse } from "next/server";
import { currentUser } from "@/lib/auth";
import { db } from "@/lib/db";
import { emptyDoc } from "./model";

/** House ids are cuids; trace versions are house version numbers 1..9999. */
export const HOUSE_ID = /^[a-z0-9]{20,40}$/;
export const VERSION = /^[1-9]\d{0,3}$/;

export const json = (body: unknown, status = 200) =>
  NextResponse.json(body, { status, headers: { "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff" } });

/** CSRF for writes: a browser always sends Origin on PUT, so require it and require it to name this host. */
export function strictSameOrigin(req: Request) {
  const origin = req.headers.get("origin");
  try { return !!origin && new URL(origin).host === req.headers.get("host"); } catch { return false; }
}

/** Admin or the house's owner (House.ownerId) + existing house + sane version, or the response that refuses. write: also same-origin, and the version must not
 *  be committed yet (a committed version's files never change, so neither does the trace it was built from). */
export async function guard(req: Request, houseId: string, v: string, write: boolean) {
  if (write && !strictSameOrigin(req)) return { error: json({ error: "Bad origin" }, 403) };
  const user = await currentUser();
  if (!user) return { error: json({ error: "Sign in" }, 401) };
  if (user.role !== "ADMIN") {
    // the house owner may trace it too; anyone else gets the same 403 whether or not the house exists (no probing)
    const own = HOUSE_ID.test(houseId) ? await db.house.findUnique({ where: { id: houseId }, select: { ownerId: true } }) : null;
    if (!own || own.ownerId !== user.id) return { error: json({ error: "Admin or owner only" }, 403) };
  }
  if (!HOUSE_ID.test(houseId) || !VERSION.test(v)) return { error: json({ error: "Bad path" }, 400) };
  const house = await db.house.findUnique({ where: { id: houseId } });
  if (!house) return { error: json({ error: "No such house" }, 404) };
  const version = Number(v);
  if (write && user.role !== "ADMIN") {
    // an owner writes only the version they work on (the newest trace), so a project cannot fan out to 9999 stored traces
    const newest = await db.trace.findFirst({ where: { houseId }, orderBy: { version: "desc" }, select: { version: true } });
    if (version !== (newest?.version ?? 1)) return { error: json({ error: `Trace v${newest?.version ?? 1}; new versions start from the project page` }, 403) };
  }
  if (write) {
    const hv = await db.houseVersion.findUnique({ where: { houseId_n: { houseId, n: version } } });
    if (hv?.committedAt) return { error: json({ error: `Version ${version} is published; trace a new version number` }, 409) };
  }
  return { user, house, version };
}

/** The trace row, created with an empty document when the first upload is an image or lines. */
export const ensureTrace = (houseId: string, version: number, userId: string) =>
  db.trace.upsert({ where: { houseId_version: { houseId, version } }, create: { houseId, version, data: emptyDoc() as object, updatedById: userId }, update: {} });
