import { NextResponse } from "next/server";
import { db } from "@/lib/db";
import { traceWithTypes, type Intake } from "@/lib/project";
import type { PlanSrc } from "@/lib/trace/model";
import { claimNext, requeueStale, workerAuthorized, wjson } from "@/lib/worker";

/** A worker takes the oldest queued job: 204 when there is none, else the job with its kind, trace and intake. kind
 *  TRACE: draft the trace from the plan image (GET image, POST trace); BUILD: build the walkthrough (files, done). */
export async function POST(req: Request) {
  if (!workerAuthorized(req)) return wjson({ error: "Bad worker token" }, 401);
  await requeueStale();
  const id = await claimNext();
  if (!id) return new NextResponse(null, { status: 204, headers: { "Cache-Control": "no-store" } });
  const job = await db.buildJob.findUniqueOrThrow({ where: { id }, include: { house: true } });
  const trace = await db.trace.findUnique({ where: { houseId_version: { houseId: job.houseId, version: job.version } } });
  await db.auditLog.create({ data: { houseId: job.houseId, action: `job-claim ${job.kind} v${job.version} ${job.id} attempt ${job.attempts}` } });
  const intake = (job.house.intake ?? null) as Intake | null;
  return wjson({
    job: {
      id: job.id, kind: job.kind, houseId: job.houseId, slug: job.house.slug, version: job.version,
      trace: trace && job.kind === "BUILD" ? traceWithTypes(trace.data as PlanSrc, intake) : null, intake, hasImage: Boolean(trace?.imageKey),
    },
  });
}
