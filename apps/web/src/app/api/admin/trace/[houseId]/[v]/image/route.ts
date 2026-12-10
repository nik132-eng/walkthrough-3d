import { NextResponse } from "next/server";
import { db } from "@/lib/db";
import { storageCapError } from "@/lib/quota";
import { getFile, putFile } from "@/lib/storage";
import { LIMITS } from "@/lib/trace/model";
import { ensureTrace, guard, json } from "@/lib/trace/server";
import { IMAGE_TYPE, imageKind, readCappedBytes, toArrayBuffer } from "@/lib/upload";

type Ctx = { params: Promise<{ houseId: string; v: string }> };

const TYPE = IMAGE_TYPE;

/** The plan image of a trace, for the editor's background. Admin or owner, never cached by shared caches. */
export async function GET(req: Request, { params }: Ctx) {
  const { houseId, v } = await params;
  const g = await guard(req, houseId, v, false);
  if (g.error) return g.error;
  const t = await db.trace.findUnique({ where: { houseId_version: { houseId, version: g.version } } });
  const f = t?.imageKey ? await getFile(t.imageKey) : null;
  if (!t?.imageKey || !f) return json({ error: "No image" }, 404);
  const ext = t.imageKey.split(".").pop() as keyof typeof TYPE;
  return new NextResponse(f.stream, {
    headers: { "Content-Type": TYPE[ext] ?? "application/octet-stream", "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
      "Content-Security-Policy": "default-src 'none'; sandbox", ...(f.size ? { "Content-Length": String(f.size) } : {}) },
  });
}

/** Upload the plan image (raw body, at most 4 MB). Admin or owner, same-origin. */
export async function PUT(req: Request, { params }: Ctx) {
  const { houseId, v } = await params;
  const g = await guard(req, houseId, v, true);
  if (g.error) return g.error;
  const body = await readCappedBytes(req, LIMITS.imageBytes);
  if (body === null) return json({ error: `Image must be at most ${LIMITS.imageBytes} bytes` }, 413);
  const k = imageKind(body);
  if (!k) return json({ error: "PNG, JPEG or WebP only" }, 415);
  const full = await storageCapError(body.byteLength);
  if (full) return json({ error: full }, 507);
  const key = `traces/${houseId}/v${g.version}/plan.${k}`;
  await putFile(key, toArrayBuffer(body));
  await ensureTrace(houseId, g.version, g.user.id);
  await db.trace.update({ where: { houseId_version: { houseId, version: g.version } }, data: { imageKey: key, updatedById: g.user.id } });
  await db.auditLog.create({ data: { userId: g.user.id, houseId, action: `trace-image v${g.version}` } });
  return json({ ok: true, bytes: body.byteLength, type: TYPE[k] });
}
