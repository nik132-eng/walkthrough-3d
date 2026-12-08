import { currentUser } from "./auth";
import { db } from "./db";
import { canEdit } from "./project";
import { HOUSE_ID, json, strictSameOrigin } from "./trace/server";

/** Signed-in owner (or admin) of an existing house, plus strict same-origin on writes; else the refusing response.
 *  A non-owner gets 403 whether or not the house exists, as on the trace API. */
export async function projectGuard(req: Request, houseId: string, write: boolean) {
  if (write && !strictSameOrigin(req)) return { error: json({ error: "Bad origin" }, 403) };
  const user = await currentUser();
  if (!user) return { error: json({ error: "Sign in" }, 401) };
  const house = HOUSE_ID.test(houseId) ? await db.house.findUnique({ where: { id: houseId } }) : null;
  if (!canEdit(user, house)) return { error: json({ error: house || user.role !== "ADMIN" ? "Owner only" : "No such project" }, house || user.role !== "ADMIN" ? 403 : 404) };
  return { user, house: house! };
}

export async function readJson(req: Request, max: number): Promise<{ body: unknown } | { error: Response }> {
  if (!(req.headers.get("content-type") ?? "").toLowerCase().startsWith("application/json")) return { error: json({ error: "JSON only" }, 415) };
  const { readCapped } = await import("./layout");
  const text = await readCapped(req, max);
  if (text === null) return { error: json({ error: "Too large" }, 413) };
  try { return { body: JSON.parse(text) }; } catch { return { error: json({ error: "Bad JSON" }, 400) }; }
}

/** Run fn in a transaction holding a per-house lock, so two requests cannot both pass "no active job" and queue two jobs
 *  (a build and an auto-trace racing on the same trace). Transaction-scoped Postgres advisory lock; released at commit. */
export async function withHouseLock<T>(houseId: string, fn: (tx: Parameters<Parameters<typeof db.$transaction>[0]>[0]) => Promise<T>): Promise<T> {
  return db.$transaction(async (tx) => {
    await tx.$executeRaw`SELECT pg_advisory_xact_lock(hashtext(${"house-job:" + houseId}))`;
    return fn(tx);
  });
}
