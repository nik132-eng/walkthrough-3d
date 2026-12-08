import { db } from "@/lib/db";
import { workerAuthorized, wjson } from "@/lib/worker";

/** Worker start-up check (worker/doctor.py): 200 {ok, queued} with the right bearer token, else 401. Claims nothing. */
export async function GET(req: Request) {
  if (!workerAuthorized(req)) return wjson({ error: "Bad worker token" }, 401);
  const queued = await db.buildJob.count({ where: { status: "QUEUED" } });
  return wjson({ ok: true, queued });
}
