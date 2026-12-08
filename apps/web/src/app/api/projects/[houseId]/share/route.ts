import { db } from "@/lib/db";
import { projectGuard, readJson } from "@/lib/project-server";
import { json } from "@/lib/trace/server";

type Ctx = { params: Promise<{ houseId: string }> };
const MODES = ["PRIVATE", "OPEN"] as const;

/** How the walkthrough link works: {"mode": "OPEN"} (anyone with the link, no sign-in) or {"mode": "PRIVATE"} (signed-in
 *  people with access only). Owner or admin, same-origin JSON. Takes effect on the next request: /h/<slug> and its files
 *  are checked on every request and never cached for Open-link visitors. */
export async function PUT(req: Request, { params }: Ctx) {
  const g = await projectGuard(req, (await params).houseId, true);
  if (g.error) return g.error;
  const r = await readJson(req, 1024);
  if ("error" in r) return r.error;
  const mode = (r.body as { mode?: unknown } | null)?.mode;
  if (!MODES.includes(mode as never)) return json({ error: "mode must be OPEN or PRIVATE" }, 400);
  const m = mode as (typeof MODES)[number];
  if (m !== g.house.shareMode) {
    await db.house.update({ where: { id: g.house.id }, data: { shareMode: m } });
    await db.auditLog.create({ data: { userId: g.user.id, houseId: g.house.id, action: `share-${m.toLowerCase()}` } });
  }
  return json({ ok: true, mode: m });
}
