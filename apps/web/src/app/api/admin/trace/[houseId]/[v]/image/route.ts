import { NextResponse } from "next/server";
import { db } from "@/lib/db";
import { storageCapError } from "@/lib/quota";
import { deleteKeys, getFile, putFile } from "@/lib/storage";
import { LIMITS } from "@/lib/trace/model";
import { ensureTrace, guard, json } from "@/lib/trace/server";
import { IMAGE_TYPE, keyKind, planKind, readCappedBytes, toArrayBuffer } from "@/lib/upload";

type Ctx = { params: Promise<{ houseId: string; v: string }> };

/** The plan image of a trace, for the editor's background: the image the draft was drawn on (a straightened photo, a
 *  PDF page or a drawn DXF, staged by auto-trace) when there is one, else the upload. A PDF or DXF upload that has not
 *  been auto-traced yet has nothing to show (409). Admin or owner, never cached by shared caches. */
export async function GET(req: Request, { params }: Ctx) {
  const { houseId, v } = await params;
  const g = await guard(req, houseId, v, false);
  if (g.error) return g.error;
  const t = await db.trace.findUnique({ where: { houseId_version: { houseId, version: g.version } } });
  const key = t?.workImageKey ?? t?.imageKey;
  if (!key) return json({ error: "No image" }, 404);
  const ext = keyKind(key);
  if (!ext || !(ext in IMAGE_TYPE)) return json({ error: `The plan is a ${ext?.toUpperCase() ?? "file"}: press Auto-trace to draw it as an image` }, 409);
  const f = await getFile(key);
  if (!f) return json({ error: "No image" }, 404);
  return new NextResponse(f.stream, {
    headers: { "Content-Type": IMAGE_TYPE[ext as keyof typeof IMAGE_TYPE], "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
      "Content-Security-Policy": "default-src 'none'; sandbox", ...(f.size ? { "Content-Length": String(f.size) } : {}) },
  });
}

/** Upload the plan (raw body, at most 4 MB): PNG, JPEG, WebP, PDF or DXF. A new upload drops the previous auto-trace
 *  image (it belonged to the old file). Admin or owner, same-origin. */
export async function PUT(req: Request, { params }: Ctx) {
  const { houseId, v } = await params;
  const g = await guard(req, houseId, v, true);
  if (g.error) return g.error;
  const body = await readCappedBytes(req, LIMITS.imageBytes);
  if (body === null) return json({ error: `The plan file must be at most ${LIMITS.imageBytes / 1e6} MB` }, 413);
  const k = planKind(body);
  if (!k) return json({ error: "PNG, JPEG, WebP, PDF or DXF only" }, 415);
  const full = await storageCapError(body.byteLength);
  if (full) return json({ error: full }, 507);
  const key = `traces/${houseId}/v${g.version}/plan.${k}`;
  await putFile(key, toArrayBuffer(body));
  await ensureTrace(houseId, g.version, g.user.id);
  const old = await db.trace.findUnique({ where: { houseId_version: { houseId, version: g.version } }, select: { imageKey: true, workImageKey: true } });
  await db.trace.update({ where: { houseId_version: { houseId, version: g.version } }, data: { imageKey: key, workImageKey: null, updatedById: g.user.id } });
  // the files the row no longer names (a plan.pdf replaced by a plan.png, the old auto-trace image), unless an older
  // version still uses them (a new version starts with the same keys)
  const stale = [old?.imageKey, old?.workImageKey].filter((k): k is string => Boolean(k) && k !== key);
  if (stale.length) {
    const used = await db.trace.count({ where: { houseId, version: { not: g.version }, OR: [{ imageKey: { in: stale } }, { workImageKey: { in: stale } }] } });
    if (!used) await deleteKeys(stale).catch(() => undefined);
  }
  await db.auditLog.create({ data: { userId: g.user.id, houseId, action: `trace-image v${g.version}` } });
  return json({ ok: true, bytes: body.byteLength, kind: k, shown: k in IMAGE_TYPE });
}
