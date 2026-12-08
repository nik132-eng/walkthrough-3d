import { db } from "@/lib/db";
import { readCapped } from "@/lib/layout";
import { RUNNING } from "@/lib/project";
import { runningJob, wjson } from "@/lib/worker";

type Ctx = { params: Promise<{ id: string }> };

/** Progress: {"status": "BUILDING" | "LIGHTING" | "PACKING", "message": "..."}. */
export async function POST(req: Request, { params }: Ctx) {
  const g = await runningJob(req, (await params).id, "BUILD");
  if (g.error) return g.error;
  const text = await readCapped(req, 16 * 1024);
  if (text === null) return wjson({ error: "Too large" }, 413);
  let body: { status?: unknown; message?: unknown };
  try { body = JSON.parse(text); } catch { return wjson({ error: "Bad JSON" }, 400); }
  if (!(RUNNING as unknown[]).includes(body?.status)) return wjson({ error: `status must be one of ${RUNNING.join(", ")}` }, 400);
  const message = typeof body.message === "string" ? body.message.slice(0, 2000) : null;
  // only while still running (a concurrent fail/done wins)
  const r = await db.buildJob.updateMany({ where: { id: g.job.id, status: { in: RUNNING } }, data: { status: body.status as (typeof RUNNING)[number], message } });
  if (r.count !== 1) return wjson({ error: "Job is no longer running" }, 409);
  return wjson({ ok: true, status: body.status });
}
