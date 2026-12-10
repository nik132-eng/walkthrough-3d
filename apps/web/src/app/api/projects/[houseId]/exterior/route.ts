import { NextResponse } from "next/server";
import { db } from "@/lib/db";
import { projectGuard } from "@/lib/project-server";
import { storageCapError } from "@/lib/quota";
import { getFile, putFile } from "@/lib/storage";
import { LIMITS } from "@/lib/trace/model";
import { json } from "@/lib/trace/server";
import { IMAGE_TYPE, imageKind, readCappedBytes, toArrayBuffer } from "@/lib/upload";

type Ctx = { params: Promise<{ houseId: string }> };

/** The optional exterior photo. Owner or admin, never cached by shared caches, sandboxed. */
export async function GET(req: Request, { params }: Ctx) {
  const g = await projectGuard(req, (await params).houseId, false);
  if (g.error) return g.error;
  const f = g.house.exteriorImageKey ? await getFile(g.house.exteriorImageKey) : null;
  if (!g.house.exteriorImageKey || !f) return json({ error: "No photo" }, 404);
  const ext = g.house.exteriorImageKey.split(".").pop() as keyof typeof IMAGE_TYPE;
  return new NextResponse(f.stream, {
    headers: { "Content-Type": IMAGE_TYPE[ext] ?? "application/octet-stream", "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
      "Content-Security-Policy": "default-src 'none'; sandbox", ...(f.size ? { "Content-Length": String(f.size) } : {}) },
  });
}

/** Upload it: raw PNG, JPEG or WebP body (by magic bytes), at most 4 MB. Owner or admin, same-origin. */
export async function PUT(req: Request, { params }: Ctx) {
  const g = await projectGuard(req, (await params).houseId, true);
  if (g.error) return g.error;
  const body = await readCappedBytes(req, LIMITS.imageBytes);
  if (body === null) return json({ error: `Image must be at most ${LIMITS.imageBytes} bytes` }, 413);
  const k = imageKind(body);
  if (!k) return json({ error: "PNG, JPEG or WebP only" }, 415);
  const full = await storageCapError(body.byteLength);
  if (full) return json({ error: full }, 507);
  const key = `projects/${g.house.id}/exterior.${k}`;
  await putFile(key, toArrayBuffer(body));
  await db.house.update({ where: { id: g.house.id }, data: { exteriorImageKey: key } });
  await db.auditLog.create({ data: { userId: g.user.id, houseId: g.house.id, action: "exterior-image" } });
  return json({ ok: true, bytes: body.byteLength, type: IMAGE_TYPE[k] });
}
