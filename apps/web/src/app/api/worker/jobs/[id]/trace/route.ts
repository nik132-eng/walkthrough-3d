import { db } from "@/lib/db";
import { readCapped } from "@/lib/layout";
import { RUNNING, traceSummary } from "@/lib/project";
import { LIMITS, validateDoc, type PlanSrc } from "@/lib/trace/model";
import { runningJob, wjson } from "@/lib/worker";

type Ctx = { params: Promise<{ id: string }> };
const REPORT_BYTES = 64 * 1024;
class NotRunning extends Error {}

/** A TRACE job's result: {"trace": <plan_src.json>, "report": {...auto_trace report}}. The draft becomes the version's
 *  Trace.data (same 512 kB cap and schema as the trace API) and the job READY with a summary of the report. Nothing is
 *  committed or activated: the owner reviews the draft in the editor and builds as usual. Refused (409) when the version
 *  is published, or when the trace or plan image changed after the auto-trace was queued (the owner's edits win). A
 *  working image staged by PUT trace-image becomes Trace.workImageKey in the same write. */
export async function POST(req: Request, { params }: Ctx) {
  const g = await runningJob(req, (await params).id, "TRACE");
  if (g.error) return g.error;
  const { job } = g;
  if (!(req.headers.get("content-type") ?? "").toLowerCase().startsWith("application/json")) return wjson({ error: "JSON only" }, 415);
  const text = await readCapped(req, LIMITS.traceBytes + REPORT_BYTES);
  if (text === null) return wjson({ error: "Too large" }, 413);
  let body: { trace?: unknown; report?: unknown };
  try { body = JSON.parse(text); } catch { return wjson({ error: "Bad JSON" }, 400); }
  if (!body || typeof body !== "object" || Array.isArray(body)) return wjson({ error: "Body: {trace, report}" }, 400);
  if (Buffer.byteLength(JSON.stringify(body.trace ?? null)) > LIMITS.traceBytes) return wjson({ error: "Trace too large" }, 413);
  if (Buffer.byteLength(JSON.stringify(body.report ?? null)) > REPORT_BYTES) return wjson({ error: "Report too large" }, 413);
  const errs = validateDoc(body.trace);
  if (errs.length) return wjson({ error: "Not a valid plan_src.json", details: errs.slice(0, 10) }, 400);
  const doc = body.trace as PlanSrc;
  const summary = traceSummary(doc, body.report);
  const staged = (job.report ?? {}) as { traceUpdatedAt?: string; workImageKey?: string };
  const queued = staged.traceUpdatedAt;
  // the image the draft was drawn on (PUT trace-image), shown under it in the editor; none = the upload itself
  const workImageKey = typeof staged.workImageKey === "string" && staged.workImageKey.startsWith(`traces/${job.houseId}/v${job.version}/work-${job.id}.`)
    ? staged.workImageKey : null;

  const r = await db.$transaction(async (tx) => {
    const hv = await tx.houseVersion.findUnique({ where: { houseId_n: { houseId: job.houseId, n: job.version } } });
    if (hv?.committedAt) return { status: 409, error: `Version ${job.version} is already published` };
    // compare-and-set on the trace row: saved only if nobody touched it since the job was queued
    const saved = await tx.trace.updateMany({
      where: { houseId: job.houseId, version: job.version, ...(queued ? { updatedAt: new Date(queued) } : {}) },
      data: { data: doc as object, workImageKey, updatedById: job.createdById },
    });
    if (saved.count !== 1) return { status: 409, error: "The trace or plan image changed while auto-tracing; press Auto-trace again" };
    const message = `Draft: ${summary.counts.walls} walls, ${summary.counts.doors} doors, ${summary.counts.windows} windows, ${summary.counts.rooms} rooms`;
    const done = await tx.buildJob.updateMany({ where: { id: job.id, status: { in: RUNNING } }, data: { status: "READY", message, report: { ...summary, ...(workImageKey ? { workImage: true } : {}) } } });
    if (done.count !== 1) throw new NotRunning();                          // rolls the trace back (a concurrent fail won)
    return { status: 200, message };
  }).catch((e) => { if (e instanceof NotRunning) return { status: 409, error: "Job is no longer running" }; throw e; });
  if (r.status !== 200) return wjson({ error: r.error }, r.status);
  await db.auditLog.create({ data: { houseId: job.houseId, action: `autotrace-done v${job.version} ${job.id}` } });
  return wjson({ ok: true, status: "READY", summary });
}
