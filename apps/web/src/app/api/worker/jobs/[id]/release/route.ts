import { db } from "@/lib/db";
import { readCapped } from "@/lib/layout";
import { RUNNING } from "@/lib/project";
import { runningJob, wjson } from "@/lib/worker";

type Ctx = { params: Promise<{ id: string }> };

/** The worker was stopped (Ctrl-C) before finishing: the job goes back to the queue (QUEUED, unclaimed), so this or
 *  another worker picks it up again. Files already uploaded for the uncommitted version are overwritten by the next
 *  attempt. Both kinds. {"reason": "..."} optional. */
export async function POST(req: Request, { params }: Ctx) {
  const g = await runningJob(req, (await params).id);
  if (g.error) return g.error;
  const text = await readCapped(req, 4096);
  let reason = "";
  try {
    reason = String((JSON.parse(text || "{}") as { reason?: unknown }).reason ?? "").replace(/[\u0000-\u001f]+/g, " ").trim().slice(0, 200);
  } catch { /* the reason is optional */ }
  const r = await db.buildJob.updateMany({
    where: { id: g.job.id, status: { in: RUNNING } },
    data: { status: "QUEUED", claimedAt: null, message: `Requeued: ${reason || "the build machine was stopped"}` },
  });
  if (r.count !== 1) return wjson({ error: "Job is no longer running" }, 409);
  await db.auditLog.create({ data: { houseId: g.job.houseId, action: `job-release ${g.job.kind} v${g.job.version} ${g.job.id}` } });
  return wjson({ ok: true, status: "QUEUED" });
}
