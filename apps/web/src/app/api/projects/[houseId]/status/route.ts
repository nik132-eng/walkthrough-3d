import { db } from "@/lib/db";
import { projectGuard } from "@/lib/project-server";
import { json } from "@/lib/trace/server";

type Ctx = { params: Promise<{ houseId: string }> };

/** The newest build job and the live version, polled by the project page every 5 s. */
export async function GET(req: Request, { params }: Ctx) {
  const g = await projectGuard(req, (await params).houseId, false);
  if (g.error) return g.error;
  const job = await db.buildJob.findFirst({ where: { houseId: g.house.id }, orderBy: { createdAt: "desc" } });
  return json({
    slug: g.house.slug, activeVersion: g.house.activeVersion, houseStatus: g.house.status,
    job: job && { id: job.id, version: job.version, status: job.status, message: job.message, attempts: job.attempts, updatedAt: job.updatedAt },
  });
}
