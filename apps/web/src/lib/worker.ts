import { createHash, timingSafeEqual } from "node:crypto";
import { NextResponse } from "next/server";
import { db } from "./db";
import type { JobKind } from "../generated/prisma/enums";
import { RUNNING } from "./project";

/* Build worker API (/api/worker/jobs/*): one shared bearer token, WORKER_TOKEN. No token configured = every call 401. */

const digest = (s: string) => createHash("sha256").update(s).digest();

/** Constant-time compare of the bearer token with WORKER_TOKEN (both hashed first, so the buffers are always equal length). */
export function workerAuthorized(req: Request) {
  const want = process.env.WORKER_TOKEN ?? "";
  if (want.length < 16) return false;
  const m = /^Bearer (.+)$/.exec(req.headers.get("authorization") ?? "");
  if (!m) return false;
  return timingSafeEqual(digest(m[1]), digest(want));
}

export const wjson = (body: unknown, status = 200) =>
  NextResponse.json(body, { status, headers: { "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff" } });

export const JOB_ID = /^[a-z0-9]{20,40}$/;
export const STALE_MS = 3 * 3600 * 1000;
export const MAX_ATTEMPTS = 3;
export const approvalRequired = () => process.env.APPROVAL_REQUIRED === "1";

/** Auth + a job that a worker is running now (BUILDING, LIGHTING or PACKING), or the response that refuses. With kind,
 *  the job must also be of that kind: a TRACE job never reaches the bundle upload or done (commit), a BUILD job never
 *  writes the trace. */
export async function runningJob(req: Request, id: string, kind?: JobKind) {
  if (!workerAuthorized(req)) return { error: wjson({ error: "Bad worker token" }, 401) };
  const job = JOB_ID.test(id) ? await db.buildJob.findUnique({ where: { id }, include: { house: true } }) : null;
  // no row: never existed, or its project was deleted (the jobs went with it); the worker then cleans up its copy
  if (!job) return { error: wjson({ error: "No such job", reason: "deleted" }, 409) };
  if (!(RUNNING as string[]).includes(job.status)) return { error: wjson({ error: `Job is ${job.status}, not running` }, 409) };
  if (kind && job.kind !== kind) return { error: wjson({ error: `Not a ${kind} job` }, 409) };
  return { job };
}

/** Jobs a worker claimed more than 3 h ago and never finished go back to the queue (or fail after MAX_ATTEMPTS claims). */
export async function requeueStale(now = new Date()) {
  const before = new Date(now.getTime() - STALE_MS);
  const where = { status: { in: RUNNING }, claimedAt: { lt: before } };
  const failed = await db.buildJob.updateMany({ where: { ...where, attempts: { gte: MAX_ATTEMPTS } }, data: { status: "FAILED", message: `Worker did not finish in 3 h, ${MAX_ATTEMPTS} times` } });
  const requeued = await db.buildJob.updateMany({ where, data: { status: "QUEUED", claimedAt: null, message: "Requeued: the worker did not finish in 3 h" } });
  return { requeued: requeued.count, failed: failed.count };
}

/** Atomically take the oldest QUEUED job (either kind; a TRACE job runs as BUILDING with message "Tracing"): one UPDATE with FOR UPDATE SKIP LOCKED, so two workers never get the same job.
 *  Times in UTC, as Prisma stores them in these "timestamp without time zone" columns. */
export async function claimNext(): Promise<string | null> {
  const rows = await db.$queryRaw<{ id: string }[]>`
    UPDATE "BuildJob" SET "status" = 'BUILDING', "claimedAt" = (now() AT TIME ZONE 'UTC'), "attempts" = "attempts" + 1, "updatedAt" = (now() AT TIME ZONE 'UTC'),
      "message" = CASE WHEN "kind" = 'TRACE' THEN 'Tracing' ELSE NULL END,
      "report" = CASE WHEN "kind" = 'BUILD' THEN NULL ELSE "report" END
    WHERE "id" = (SELECT "id" FROM "BuildJob" WHERE "status" = 'QUEUED' ORDER BY "createdAt" ASC LIMIT 1 FOR UPDATE SKIP LOCKED)
    RETURNING "id"`;
  return rows[0]?.id ?? null;
}
