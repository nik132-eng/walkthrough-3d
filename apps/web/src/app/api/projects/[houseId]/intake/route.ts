import { db } from "@/lib/db";
import { validateIntake } from "@/lib/project";
import { projectGuard, readJson } from "@/lib/project-server";
import { json } from "@/lib/trace/server";

type Ctx = { params: Promise<{ houseId: string }> };

/** Save the intake (levels, style, per-room type, notes). Owner or admin, same-origin JSON, at most 64 kB. */
export async function PUT(req: Request, { params }: Ctx) {
  const g = await projectGuard(req, (await params).houseId, true);
  if (g.error) return g.error;
  const r = await readJson(req, 64 * 1024);
  if ("error" in r) return r.error;
  const v = validateIntake(r.body);
  if ("errors" in v) return json({ error: "Bad intake", details: v.errors }, 400);
  await db.house.update({ where: { id: g.house.id }, data: { intake: v.intake as object } });
  await db.auditLog.create({ data: { userId: g.user.id, houseId: g.house.id, action: "intake-save" } });
  return json({ ok: true, intake: v.intake });
}
