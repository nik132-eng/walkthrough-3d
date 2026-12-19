import { db } from "@/lib/db";
import { workingVersion } from "@/lib/project";
import { projectGuard } from "@/lib/project-server";
import { json } from "@/lib/trace/server";

type Ctx = { params: Promise<{ houseId: string }> };

/** Start the next version once the working one is published: a copy of its trace (same plan image) to edit and rebuild. */
export async function POST(req: Request, { params }: Ctx) {
  const g = await projectGuard(req, (await params).houseId, true);
  if (g.error) return g.error;
  const houseId = g.house.id;
  const v = await workingVersion(houseId);
  const hv = await db.houseVersion.findUnique({ where: { houseId_n: { houseId, n: v } } });
  if (!hv?.committedAt) return json({ error: `Version ${v} is not published yet; keep editing it` }, 409);
  const t = await db.trace.findUniqueOrThrow({ where: { houseId_version: { houseId, version: v } } });
  const next = v + 1;
  if (next > 9999) return json({ error: "Too many versions" }, 409);
  await db.trace.create({ data: { houseId, version: next, data: t.data as object, lines: (t.lines ?? undefined) as object | undefined, imageKey: t.imageKey, workImageKey: t.workImageKey, updatedById: g.user.id } });
  await db.auditLog.create({ data: { userId: g.user.id, houseId, action: `version-start v${next}` } });
  return json({ ok: true, version: next }, 201);
}
