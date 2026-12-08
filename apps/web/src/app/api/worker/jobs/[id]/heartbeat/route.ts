import { db } from "@/lib/db";
import { RUNNING } from "@/lib/project";
import { runningJob, wjson } from "@/lib/worker";

type Ctx = { params: Promise<{ id: string }> };

/** The worker is still on this job (about once a minute while it runs): 200 while the job is running (touches updatedAt,
 *  which /admin shows as "last heard"), 409 when it is not any more (failed by an admin, requeued, finished): the worker
 *  then stops the job. Does not extend the 3 h claim limit. */
export async function POST(req: Request, { params }: Ctx) {
  const g = await runningJob(req, (await params).id);
  if (g.error) return g.error;
  const r = await db.buildJob.updateMany({ where: { id: g.job.id, status: { in: RUNNING } }, data: { updatedAt: new Date() } });
  if (r.count !== 1) return wjson({ error: "Job is no longer running" }, 409);
  return wjson({ ok: true, status: g.job.status });
}
