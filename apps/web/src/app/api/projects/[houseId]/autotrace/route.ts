import { db } from "@/lib/db";
import { ACTIVE, hasTraceContent, TRACES_PER_DAY, workingVersion } from "@/lib/project";
import { projectGuard, readJson, withHouseLock } from "@/lib/project-server";
import { json } from "@/lib/trace/server";
import { wakeWorker } from "@/lib/dispatch";

type Ctx = { params: Promise<{ houseId: string }> };

/** "Auto-trace my plan": queue a TRACE job (tools/auto_trace.py on a worker) for the working version. Owner or admin,
 *  same-origin JSON {replace?: true}. Refused without a plan image, while any job of the house is queued or running,
 *  once the version is published, over TRACES_PER_DAY per house, and (unless replace) when the trace has content. */
export async function POST(req: Request, { params }: Ctx) {
  const g = await projectGuard(req, (await params).houseId, true);
  if (g.error) return g.error;
  const b = await readJson(req, 4096);
  if ("error" in b) return b.error;
  const body = (b.body ?? {}) as { replace?: unknown };
  if (typeof body !== "object" || Array.isArray(body) || (body.replace !== undefined && typeof body.replace !== "boolean")) return json({ error: "Body: {\"replace\": true|false}" }, 400);
  const houseId = g.house.id;
  const version = await workingVersion(houseId);
  const since = new Date(Date.now() - 24 * 3600 * 1000);
  const r = await withHouseLock(houseId, async (tx) => {
    const [trace, hv, active, today] = await Promise.all([
      tx.trace.findUnique({ where: { houseId_version: { houseId, version } } }),
      tx.houseVersion.findUnique({ where: { houseId_n: { houseId, n: version } } }),
      tx.buildJob.findFirst({ where: { houseId, status: { in: ACTIVE } } }),
      tx.buildJob.count({ where: { houseId, kind: "TRACE", createdAt: { gte: since } } }),
    ]);
    if (hv?.committedAt) return { error: json({ error: `Version ${version} is already published; start a new version first` }, 409) };
    if (!trace?.imageKey) return { error: json({ error: "Upload the plan image first" }, 422) };
    if (active) return { error: json({ error: active.kind === "TRACE" ? "An auto-trace is already running" : `A build is already ${active.status.toLowerCase()}`, job: { id: active.id, kind: active.kind, status: active.status } }, 409) };
    if (hasTraceContent(trace.data) && body.replace !== true) return { error: json({ error: "The trace already has walls or rooms; send {\"replace\": true} to replace it with an automatic draft", hasContent: true }, 409) };
    if (today >= TRACES_PER_DAY) return { error: json({ error: `At most ${TRACES_PER_DAY} auto-traces per project a day` }, 429) };
    // the trace as it is now: the worker's draft is saved only if nobody changed the trace (or the image) in between
    return { job: await tx.buildJob.create({ data: { houseId, version, kind: "TRACE", createdById: g.user.id, report: { traceUpdatedAt: trace.updatedAt.toISOString() } } }) };
  });
  if ("error" in r) return r.error;
  const { job } = r;
  await db.auditLog.create({ data: { userId: g.user.id, houseId, action: `autotrace-create v${version} ${job.id}` } });
  await wakeWorker(`trace ${job.id}`);
  return json({ ok: true, job: { id: job.id, kind: job.kind, status: job.status, version } }, 201);
}
