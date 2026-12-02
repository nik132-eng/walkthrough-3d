import { NextResponse } from "next/server";
import { db } from "@/lib/db";
import { getFile, putFile } from "@/lib/storage";
import { LIMITS } from "@/lib/trace/model";
import { ensureTrace, guard, json } from "@/lib/trace/server";

type Ctx = { params: Promise<{ houseId: string; v: string }> };

/** PNG, JPEG or WebP only, recognised by their first bytes (never SVG or HTML, which could run script). */
function kind(b: Buffer): "png" | "jpg" | "webp" | null {
  if (b.length > 8 && b.subarray(0, 8).equals(Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]))) return "png";
  if (b.length > 3 && b[0] === 0xff && b[1] === 0xd8 && b[2] === 0xff) return "jpg";
  if (b.length > 12 && b.toString("latin1", 0, 4) === "RIFF" && b.toString("latin1", 8, 12) === "WEBP") return "webp";
  return null;
}
const TYPE = { png: "image/png", jpg: "image/jpeg", webp: "image/webp" } as const;

/** The plan image of a trace, for the editor's background. Admin only, never cached by shared caches. */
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

/** Upload the plan image (raw body, at most 4 MB). Admin, same-origin. */
export async function PUT(req: Request, { params }: Ctx) {
  const { houseId, v } = await params;
  const g = await guard(req, houseId, v, true);
  if (g.error) return g.error;
  const body = await readCappedBytes(req);
  if (body === null) return json({ error: `Image must be at most ${LIMITS.imageBytes} bytes` }, 413);
  const k = kind(body);
  if (!k) return json({ error: "PNG, JPEG or WebP only" }, 415);
  const key = `traces/${houseId}/v${g.version}/plan.${k}`;
  await putFile(key, body.buffer.slice(body.byteOffset, body.byteOffset + body.byteLength) as ArrayBuffer);
  await ensureTrace(houseId, g.version, g.user.id);
  await db.trace.update({ where: { houseId_version: { houseId, version: g.version } }, data: { imageKey: key, updatedById: g.user.id } });
  await db.auditLog.create({ data: { userId: g.user.id, houseId, action: `trace-image v${g.version}` } });
  return json({ ok: true, bytes: body.byteLength, type: TYPE[k] });
}

async function readCappedBytes(req: Request): Promise<Buffer | null> {
  const len = Number(req.headers.get("content-length") ?? 0);
  if (len > LIMITS.imageBytes) return null;
  if (!req.body) return Buffer.alloc(0);
  const reader = req.body.getReader();
  const parts: Uint8Array[] = [];
  let n = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    n += value.byteLength;
    if (n > LIMITS.imageBytes) { await reader.cancel(); return null; }
    parts.push(value);
  }
  return Buffer.concat(parts);
}
