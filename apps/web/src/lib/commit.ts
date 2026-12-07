import { db } from "./db";
import { getFile } from "./storage";

export const REQUIRED = ["assets.json", "house.glb", "plan.json", "lightmaps.json", "materials.json"];

export type CommitResult =
  | { ok: true }
  | { ok: false; status: 404 | 409 | 422; error: string; missing?: string[] };

/** Freeze version n of a house (its files never change after this) once the files the viewer loads are there; with
 *  activate, also make it the live version. Shared by the admin commit route and the worker's done route. */
export async function commitVersion(house: { id: string; slug: string }, n: number, activate: boolean): Promise<CommitResult> {
  const v = await db.houseVersion.findUnique({ where: { houseId_n: { houseId: house.id, n } } });
  if (!v) return { ok: false, status: 404, error: "Nothing uploaded for this version" };
  if (v.committedAt) return { ok: false, status: 409, error: "Already committed" };
  const missing: string[] = [];
  for (const f of REQUIRED) {
    const got = await getFile(`houses/${house.slug}/v${n}/${f}`);
    if (!got) missing.push(f);
    else await got.stream.cancel();
  }
  if (missing.length) return { ok: false, status: 422, error: "Missing files", missing };
  // one transaction; only the first of two racing commits sets committedAt
  return db.$transaction(async (tx) => {
    const frozen = await tx.houseVersion.updateMany({ where: { houseId: house.id, n, committedAt: null }, data: { committedAt: new Date() } });
    if (frozen.count !== 1) return { ok: false, status: 409, error: "Already committed" } as const;
    if (activate) await tx.house.update({ where: { id: house.id }, data: { activeVersion: n, status: "READY" } });
    return { ok: true } as const;
  });
}
