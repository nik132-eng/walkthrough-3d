import { db } from "@/lib/db";
import { projectGuard, readJson } from "@/lib/project-server";
import { json } from "@/lib/trace/server";

type Ctx = { params: Promise<{ houseId: string }> };

/** Let another account open the walkthrough: {"username": "..."} (add) or {"username": "...", "remove": true}. */
export async function POST(req: Request, { params }: Ctx) {
  const g = await projectGuard(req, (await params).houseId, true);
  if (g.error) return g.error;
  const r = await readJson(req, 4096);
  if ("error" in r) return r.error;
  const b = r.body as { username?: unknown; remove?: unknown };
  const username = typeof b?.username === "string" ? b.username.trim().toLowerCase().slice(0, 80) : "";
  const other = username ? await db.user.findUnique({ where: { username } }) : null;
  if (!other) return json({ error: "No account with that username" }, 404);
  if (other.id === g.house.ownerId) return json({ error: "That is the owner" }, 400);
  const key = { userId_houseId: { userId: other.id, houseId: g.house.id } };
  if (b.remove === true) await db.houseAccess.deleteMany({ where: { userId: other.id, houseId: g.house.id } });
  else await db.houseAccess.upsert({ where: key, create: { userId: other.id, houseId: g.house.id }, update: { expiresAt: null } });
  await db.auditLog.create({ data: { userId: g.user.id, houseId: g.house.id, action: `${b.remove === true ? "uninvite" : "invite"} ${other.username}` } });
  return json({ ok: true });
}
