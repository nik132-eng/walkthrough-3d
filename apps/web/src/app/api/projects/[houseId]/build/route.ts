import { db } from "@/lib/db";
import { ACTIVE, buildProblems, workingVersion } from "@/lib/project";
import { projectGuard, withHouseLock } from "@/lib/project-server";
import { storageCapError } from "@/lib/quota";
import { json } from "@/lib/trace/server";
import { wakeWorker } from "@/lib/dispatch";

type Ctx = { params: Promise<{ houseId: string }> };

/** "Build my walkthrough": queue a BuildJob for the working trace version once it is buildable. One active job per house. */
export async function POST(req: Request, { params }: Ctx) {
  const g = await projectGuard(req, (await params).houseId, true);
  if (g.error) return g.error;
  const houseId = g.house.id;
  const full = await storageCapError();
  if (full) return json({ error: full }, 507);
  const version = await workingVersion(houseId);
  const r = await withHouseLock(houseId, async (tx) => {
    const [trace, hv, active] = await Promise.all([
      tx.trace.findUnique({ where: { houseId_version: { houseId, version } } }),
      tx.houseVersion.findUnique({ where: { houseId_n: { houseId, n: version } } }),
      tx.buildJob.findFirst({ where: { houseId, status: { in: ACTIVE } } }),
    ]);
    if (hv?.committedAt) return { error: json({ error: `Version ${version} is already published; start a new version first` }, 409) };
    if (active) return { error: json({ error: active.kind === "TRACE" ? "An auto-trace is running; build once it is done" : `A build is already ${active.status.toLowerCase()}`, job: { id: active.id, kind: active.kind, status: active.status } }, 409) };
    const problems = buildProblems(trace?.data);
    if (problems.length) return { error: json({ error: "The trace is not ready", details: problems }, 422) };
    return { job: await tx.buildJob.create({ data: { houseId, version, createdById: g.user.id } }) };
  });
  if ("error" in r) return r.error;
  const { job } = r;
  await db.house.update({ where: { id: houseId }, data: { status: "BUILDING" } });
  await db.auditLog.create({ data: { userId: g.user.id, houseId, action: `job-create v${version} ${job.id}` } });
  await wakeWorker(`build ${job.id}`);
  return json({ ok: true, job: { id: job.id, status: job.status, version } }, 201);
}
