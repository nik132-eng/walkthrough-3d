import { db } from "@/lib/db";
import { projectGuard } from "@/lib/project-server";
import { json } from "@/lib/trace/server";

type Ctx = { params: Promise<{ houseId: string }> };

/** The newest build job, the newest auto-trace job and the live version, polled by the project page every 5 s. */
export async function GET(req: Request, { params }: Ctx) {
  const g = await projectGuard(req, (await params).houseId, false);
  if (g.error) return g.error;
  const [job, tj] = await Promise.all([
    db.buildJob.findFirst({ where: { houseId: g.house.id, kind: "BUILD" }, orderBy: { createdAt: "desc" } }),
    db.buildJob.findFirst({ where: { houseId: g.house.id, kind: "TRACE" }, orderBy: { createdAt: "desc" } }),
  ]);
  const rep = tj?.report as Record<string, unknown> | null;
  return json({
    slug: g.house.slug, activeVersion: g.house.activeVersion, houseStatus: g.house.status,
    job: job && { id: job.id, version: job.version, status: job.status, message: job.message, attempts: job.attempts, updatedAt: job.updatedAt },
    // the newest auto-trace; summary (counts, scale, warnings) once it is READY
    trace: tj && { id: tj.id, version: tj.version, status: tj.status, message: tj.message, updatedAt: tj.updatedAt,
      summary: tj.status === "READY" && rep && "counts" in rep ? rep : null },
  });
}
