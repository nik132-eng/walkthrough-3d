import { db } from "@/lib/db";
import { parseProgress } from "@/lib/jobstatus";
import { readCapped } from "@/lib/layout";
import { RUNNING } from "@/lib/project";
import { runningJob, wjson } from "@/lib/worker";

type Ctx = { params: Promise<{ id: string }> };

/** The worker is still on this job (every 30-60 s while it runs, and when a step starts): 200 while the job is running
 *  (touches updatedAt, which the project page and /admin show as "updated N s ago"), 409 when it is not any more (failed
 *  by an admin, requeued, finished; {"reason": "deleted"} when its project was deleted): the worker then stops the job.
 *  Optional body {"progress": {percent, step, steps, label, etaSec, over}}: a BUILD job keeps it in report.progress
 *  (checked and trimmed; a TRACE job's report is its own and is never touched). Does not extend the 3 h claim limit. */
export async function POST(req: Request, { params }: Ctx) {
  const g = await runningJob(req, (await params).id);
  if (g.error) return g.error;
  const text = await readCapped(req, 4096);
  let progress = null;
  try { progress = text ? parseProgress((JSON.parse(text) as { progress?: unknown })?.progress) : null; } catch { /* old workers send {} or nothing */ }
  const data = progress && g.job.kind === "BUILD" ? { updatedAt: new Date(), report: { progress } } : { updatedAt: new Date() };
  const r = await db.buildJob.updateMany({ where: { id: g.job.id, status: { in: RUNNING } }, data });
  if (r.count !== 1) return wjson({ error: "Job is no longer running" }, 409);
  return wjson({ ok: true, status: g.job.status });
}
