import { db } from "@/lib/db";
import { readCapped } from "@/lib/layout";
import { RUNNING } from "@/lib/project";
import { runningJob, wjson } from "@/lib/worker";

type Ctx = { params: Promise<{ id: string }> };

/** {"error": "..."} -> FAILED with that message (at most 2000 characters). Both kinds (BUILD and TRACE). */
export async function POST(req: Request, { params }: Ctx) {
  const g = await runningJob(req, (await params).id);
  if (g.error) return g.error;
  const text = await readCapped(req, 64 * 1024);
  if (text === null) return wjson({ error: "Too large" }, 413);
  let body: { error?: unknown } = {};
  try { body = JSON.parse(text || "{}"); } catch { return wjson({ error: "Bad JSON" }, 400); }
  const message = (typeof body?.error === "string" && body.error.trim() ? body.error.trim() : g.job.kind === "TRACE" ? "Auto-trace failed" : "Build failed").slice(0, 2000);
  const r = await db.buildJob.updateMany({ where: { id: g.job.id, status: { in: RUNNING } }, data: { status: "FAILED", message } });
  if (r.count !== 1) return wjson({ error: "Job is no longer running" }, 409);
  // a failed auto-trace leaves the house as it was (its status follows builds only)
  if (g.job.kind === "BUILD") await db.house.update({ where: { id: g.job.houseId }, data: { status: g.job.house.activeVersion > 0 ? "READY" : "DRAFT" } });
  await db.auditLog.create({ data: { houseId: g.job.houseId, action: `job-fail v${g.job.version} ${g.job.id}` } });
  return wjson({ ok: true, status: "FAILED" });
}
