import { db } from "@/lib/db";
import { projectGuard, readJson } from "@/lib/project-server";
import { deletePrefixes, housePrefixes } from "@/lib/storage";
import { json } from "@/lib/trace/server";

type Ctx = { params: Promise<{ houseId: string }> };

/** Delete a project for good: {"confirmName": "<the project's exact name>"}. Owner or admin, strict same-origin, JSON.
 *  The house row goes with everything that hangs off it (versions, traces, jobs, access, layouts; Postgres cascade), then
 *  every stored file of it (built versions, plan images, exterior photo; Blob or local). A worker still on one of its jobs
 *  hears "No such job" on its next heartbeat or upload, stops the step and deletes its local copy. The audit log keeps a
 *  line (house id, slug, name, what was removed). */
export async function DELETE(req: Request, { params }: Ctx) {
  const g = await projectGuard(req, (await params).houseId, true);
  if (g.error) return g.error;
  const r = await readJson(req, 4096);
  if ("error" in r) return r.error;
  const typed = (r.body as { confirmName?: unknown })?.confirmName;
  if (typeof typed !== "string" || typed.trim() !== g.house.name.trim())
    return json({ error: `Type the project's name exactly (${g.house.name}) to delete it` }, 422);
  const house = { id: g.house.id, slug: g.house.slug };
  const jobs = await db.buildJob.findMany({ where: { houseId: house.id, status: { in: ["QUEUED", "BUILDING", "LIGHTING", "PACKING", "REVIEW"] } }, select: { id: true, status: true } });
  // the database first: once the row is gone no worker can write for it (each worker call looks its job up), and the
  // owner's intent is done even if the storage clean-up below fails half-way (then the files only take space)
  await db.$transaction([
    db.house.delete({ where: { id: house.id } }),
    db.auditLog.create({ data: { userId: g.user.id, houseId: house.id, action: `project-delete ${house.slug} "${g.house.name.slice(0, 80)}" jobs-cancelled ${jobs.map((j) => `${j.id}:${j.status}`).join(",") || "-"}` } }),
  ]);
  try {
    const gone = await deletePrefixes(housePrefixes(house));
    await db.auditLog.create({ data: { userId: g.user.id, houseId: house.id, action: `project-delete-files ${gone.files} files ${gone.bytes} bytes` } });
    return json({ ok: true, deleted: house.slug, files: gone.files, bytes: gone.bytes, jobsCancelled: jobs.length });
  } catch (e) {
    await db.auditLog.create({ data: { userId: g.user.id, houseId: house.id, action: `project-delete-files FAILED ${String(e).slice(0, 200)}` } });
    return json({ ok: true, deleted: house.slug, jobsCancelled: jobs.length, warning: "The project is deleted, but some of its stored files could not be removed; an admin can see them in the storage total" }, 200);
  }
}
