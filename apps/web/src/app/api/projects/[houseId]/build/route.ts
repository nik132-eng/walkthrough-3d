import { db } from "@/lib/db";
import { ACTIVE, buildProblems, workingVersion } from "@/lib/project";
import { projectGuard } from "@/lib/project-server";
import { json } from "@/lib/trace/server";

type Ctx = { params: Promise<{ houseId: string }> };

/** "Build my walkthrough": queue a BuildJob for the working trace version once it is buildable. One active job per house. */
export async function POST(req: Request, { params }: Ctx) {
  const g = await projectGuard(req, (await params).houseId, true);
  if (g.error) return g.error;
  const houseId = g.house.id;
  const version = await workingVersion(houseId);
  const [trace, hv, active] = await Promise.all([
    db.trace.findUnique({ where: { houseId_version: { houseId, version } } }),
    db.houseVersion.findUnique({ where: { houseId_n: { houseId, n: version } } }),
    db.buildJob.findFirst({ where: { houseId, status: { in: ACTIVE } } }),
  ]);
  if (hv?.committedAt) return json({ error: `Version ${version} is already published; start a new version first` }, 409);
  if (active) return json({ error: `A build is already ${active.status.toLowerCase()}`, job: { id: active.id, status: active.status } }, 409);
  const problems = buildProblems(trace?.data);
  if (problems.length) return json({ error: "The trace is not ready", details: problems }, 422);
  const job = await db.buildJob.create({ data: { houseId, version, createdById: g.user.id } });
  await db.house.update({ where: { id: houseId }, data: { status: "BUILDING" } });
  await db.auditLog.create({ data: { userId: g.user.id, houseId, action: `job-create v${version} ${job.id}` } });
  return json({ ok: true, job: { id: job.id, status: job.status, version } }, 201);
}
