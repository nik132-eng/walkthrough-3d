import { db } from "@/lib/db";
import { workerAuthorized, wjson } from "@/lib/worker";

/** Worker start-up check (worker/doctor.py): 200 {ok, queued, jobs[]} with the right bearer token, else 401. Claims nothing. */
export async function GET(req: Request) {
  if (!workerAuthorized(req)) return wjson({ error: "Bad worker token" }, 401);
  const queued = await db.buildJob.count({ where: { status: "QUEUED" } });
  // the waiting jobs, in the order the worker will claim them (oldest first), so `--drain` can show the plan up front
  const rows = await db.buildJob.findMany({
    where: { status: "QUEUED" }, orderBy: { createdAt: "asc" }, take: 50,
    select: { id: true, kind: true, version: true, house: { select: { slug: true } } },
  });
  const jobs = rows.map((r) => ({ id: r.id, kind: r.kind, slug: r.house.slug, version: r.version }));
  return wjson({ ok: true, queued, jobs });
}
