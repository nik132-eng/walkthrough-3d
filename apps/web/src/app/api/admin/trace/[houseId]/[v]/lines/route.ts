import { db } from "@/lib/db";
import { readCapped } from "@/lib/layout";
import { cleanLines, LIMITS, validateLines, type Lines } from "@/lib/trace/model";
import { ensureTrace, guard, json } from "@/lib/trace/server";

type Ctx = { params: Promise<{ houseId: string; v: string }> };

/** Store tools/scan_lines.py output for the plan image (precomputed: nothing runs on the server). Admin, same-origin
 *  JSON, at most 1 MB and 20 000 lines per axis. */
export async function PUT(req: Request, { params }: Ctx) {
  const { houseId, v } = await params;
  const g = await guard(req, houseId, v, true);
  if (g.error) return g.error;
  if (!(req.headers.get("content-type") ?? "").toLowerCase().startsWith("application/json")) return json({ error: "JSON only" }, 415);
  const text = await readCapped(req, LIMITS.linesBytes);
  if (text === null) return json({ error: "Too large" }, 413);
  let body: unknown;
  try { body = JSON.parse(text); } catch { return json({ error: "Bad JSON" }, 400); }
  const errs = validateLines(body);
  if (errs.length) return json({ error: errs[0] }, 400);
  const lines = cleanLines(body as Lines);
  await ensureTrace(houseId, g.version, g.user.id);
  await db.trace.update({ where: { houseId_version: { houseId, version: g.version } }, data: { lines: lines as object, updatedById: g.user.id } });
  await db.auditLog.create({ data: { userId: g.user.id, houseId, action: `trace-lines v${g.version}` } });
  return json({ ok: true, h: lines.h.length, v: lines.v.length });
}
