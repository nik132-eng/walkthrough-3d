import { NextResponse } from "next/server";
import { db } from "@/lib/db";
import { getFile } from "@/lib/storage";
import { PLAN_TYPE, keyKind } from "@/lib/upload";
import { runningJob, wjson } from "@/lib/worker";

type Ctx = { params: Promise<{ id: string }> };

/** The plan file of the job's trace as uploaded (an image, a PDF or a DXF): the worker draws PDF and DXF itself. */
export async function GET(req: Request, { params }: Ctx) {
  const g = await runningJob(req, (await params).id);
  if (g.error) return g.error;
  const t = await db.trace.findUnique({ where: { houseId_version: { houseId: g.job.houseId, version: g.job.version } } });
  const f = t?.imageKey ? await getFile(t.imageKey) : null;
  if (!t?.imageKey || !f) return wjson({ error: "No image" }, 404);
  const ext = keyKind(t.imageKey);
  return new NextResponse(f.stream, {
    headers: { "Content-Type": ext ? PLAN_TYPE[ext] : "application/octet-stream", "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
      ...(f.size ? { "Content-Length": String(f.size) } : {}) },
  });
}
