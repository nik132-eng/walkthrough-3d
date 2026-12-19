import { db } from "@/lib/db";
import { readCapped } from "@/lib/layout";
import { LIMITS, validateDoc } from "@/lib/trace/model";
import { guard, json } from "@/lib/trace/server";
import { IMAGE_TYPE, keyKind } from "@/lib/upload";

type Ctx = { params: Promise<{ houseId: string; v: string }> };

/** The trace of one house version: the editor's plan_src.json, the snap lines, whether a plan image is stored. */
export async function GET(req: Request, { params }: Ctx) {
  const { houseId, v } = await params;
  const g = await guard(req, houseId, v, false);
  if (g.error) return g.error;
  const [t, hv] = await Promise.all([
    db.trace.findUnique({ where: { houseId_version: { houseId, version: g.version } } }),
    db.houseVersion.findUnique({ where: { houseId_n: { houseId, n: g.version } } }),
  ]);
  const planKind = keyKind(t?.imageKey);
  // imageShown: the editor has a background (an image upload, or the image auto-trace drew from a PDF or DXF)
  const imageShown = Boolean(t?.workImageKey) || Boolean(planKind && planKind in IMAGE_TYPE);
  return json({ version: g.version, data: t?.data ?? null, lines: t?.lines ?? null, hasImage: Boolean(t?.imageKey), planKind, imageShown, updatedAt: t?.updatedAt ?? null, frozen: Boolean(hv?.committedAt) });
}

/** Save the editor's document. Admin, same-origin JSON, at most 512 kB, schema-valid (schemas/plan_src.schema.json). */
export async function PUT(req: Request, { params }: Ctx) {
  const { houseId, v } = await params;
  const g = await guard(req, houseId, v, true);
  if (g.error) return g.error;
  if (!(req.headers.get("content-type") ?? "").toLowerCase().startsWith("application/json")) return json({ error: "JSON only" }, 415);
  const text = await readCapped(req, LIMITS.traceBytes);
  if (text === null) return json({ error: "Too large" }, 413);
  let body: unknown;
  try { body = JSON.parse(text); } catch { return json({ error: "Bad JSON" }, 400); }
  const errs = validateDoc(body);
  if (errs.length) return json({ error: "Not a valid plan_src.json", details: errs.slice(0, 10) }, 400);
  const data = body as object;
  await db.trace.upsert({
    where: { houseId_version: { houseId, version: g.version } },
    create: { houseId, version: g.version, data, updatedById: g.user.id },
    update: { data, updatedById: g.user.id },
  });
  await db.auditLog.create({ data: { userId: g.user.id, houseId, action: `trace-save v${g.version}` } });
  return json({ ok: true, version: g.version });
}
