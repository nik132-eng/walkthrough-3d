import { commitVersion } from "@/lib/commit";
import { db } from "@/lib/db";
import { RUNNING } from "@/lib/project";
import { approvalRequired, runningJob, wjson } from "@/lib/worker";

type Ctx = { params: Promise<{ id: string }> };

/** The worker uploaded the bundle: commit (freeze) the version; then READY and live, or REVIEW when APPROVAL_REQUIRED=1
 *  (an admin activates it from /admin). */
export async function POST(req: Request, { params }: Ctx) {
  const g = await runningJob(req, (await params).id, "BUILD");
  if (g.error) return g.error;
  const { job } = g;
  const review = approvalRequired();
  const c = await commitVersion(job.house, job.version, !review);
  // 409 = already committed: a retried "done" (the first answer was lost) still finishes the job
  if (!c.ok && c.status !== 409) return wjson({ error: c.error, ...(c.missing ? { missing: c.missing } : {}) }, c.status);
  const status = review ? "REVIEW" : "READY";
  await db.buildJob.updateMany({ where: { id: job.id, status: { in: RUNNING } }, data: { status, message: review ? "Waiting for approval" : null } });
  await db.auditLog.create({ data: { houseId: job.houseId, action: `job-done v${job.version} ${job.id} ${status}` } });
  return wjson({ ok: true, status });
}
