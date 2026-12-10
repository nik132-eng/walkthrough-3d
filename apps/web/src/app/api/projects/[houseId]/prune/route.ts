import { db } from "@/lib/db";
import { ACTIVE, workingVersion } from "@/lib/project";
import { projectGuard, readJson, withHouseLock } from "@/lib/project-server";
import { deletePrefixes, listFiles } from "@/lib/storage";
import { json } from "@/lib/trace/server";

type Ctx = { params: Promise<{ houseId: string }> };

/** "Delete old builds": {"confirm": true}. Owner or admin, strict same-origin, JSON. Removes the stored files of every
 *  built version except the live one, the one being worked on and any a job is queued, running or waiting review for
 *  (also half-uploaded leftovers of failed builds), and those versions' rows (so /admin no longer offers to switch back
 *  to them) and saved furniture layouts. Traces and plan images stay: they are the source, small, and shared by versions. */
export async function POST(req: Request, { params }: Ctx) {
  const g = await projectGuard(req, (await params).houseId, true);
  if (g.error) return g.error;
  const r = await readJson(req, 1024);
  if ("error" in r) return r.error;
  if ((r.body as { confirm?: unknown })?.confirm !== true) return json({ error: "Confirm first" }, 422);
  const houseId = g.house.id;
  const working = await workingVersion(houseId);
  // under the house lock: no build can be queued for another version meanwhile
  const plan = await withHouseLock(houseId, async (tx) => {
    const house = await tx.house.findUniqueOrThrow({ where: { id: houseId } });
    const active = await tx.buildJob.findMany({ where: { houseId, status: { in: ACTIVE } }, select: { version: true } });
    const keep = new Set([house.activeVersion, working, ...active.map((j) => j.version)]);
    const rows = await tx.houseVersion.findMany({ where: { houseId }, select: { n: true } });
    const drop = rows.map((v) => v.n).filter((n) => !keep.has(n));
    if (drop.length) {
      await tx.layout.deleteMany({ where: { houseId, version: { in: drop } } });
      await tx.houseVersion.deleteMany({ where: { houseId, n: { in: drop } } });
    }
    return { keep, drop, slug: house.slug, live: house.activeVersion };
  });
  // stored version folders without a row (a failed build's partial upload) go too, unless kept
  const folders = new Set((await listFiles(`houses/${plan.slug}/`)).map((f) => f.key.split("/")[2]).filter((x) => /^v\d+$/.test(x)));
  const versions = [...new Set([...plan.drop, ...[...folders].map((x) => Number(x.slice(1)))])].filter((n) => !plan.keep.has(n)).sort((a, b) => a - b);
  const gone = await deletePrefixes(versions.map((n) => `houses/${plan.slug}/v${n}/`));
  await db.auditLog.create({ data: { userId: g.user.id, houseId, action: `prune-builds v${versions.join(",v") || "-"} ${gone.files} files ${gone.bytes} bytes; kept v${[...plan.keep].filter((n) => n > 0).join(",v")}` } });
  return json({ ok: true, removed: versions, files: gone.files, bytes: gone.bytes, live: plan.live });
}
