/** Raster images only, recognised by their first bytes (never SVG or HTML, which could run script). */
export function imageKind(b: Buffer): "png" | "jpg" | "webp" | null {
  if (b.length > 8 && b.subarray(0, 8).equals(Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]))) return "png";
  if (b.length > 3 && b[0] === 0xff && b[1] === 0xd8 && b[2] === 0xff) return "jpg";
  if (b.length > 12 && b.toString("latin1", 0, 4) === "RIFF" && b.toString("latin1", 8, 12) === "WEBP") return "webp";
  return null;
}
export const IMAGE_TYPE = { png: "image/png", jpg: "image/jpeg", webp: "image/webp" } as const;

/** A floor-plan upload: an image, a PDF (page 1 is traced) or a DXF drawing (text or binary). The editor cannot show a
 *  PDF or DXF itself: it shows the PNG the auto-trace worker draws from it (Trace.workImageKey). */
export function planKind(b: Buffer): "png" | "jpg" | "webp" | "pdf" | "dxf" | null {
  const img = imageKind(b);
  if (img) return img;
  if (b.length > 5 && b.toString("latin1", 0, 5) === "%PDF-") return "pdf";
  if (b.length > 18 && b.toString("latin1", 0, 18) === "AutoCAD Binary DXF") return "dxf";
  const bom = b.length > 3 && b[0] === 0xef && b[1] === 0xbb && b[2] === 0xbf ? 3 : 0;
  const head = b.toString("latin1", bom, Math.min(b.length, 256)).trimStart();
  if (/^0\s*\r?\n\s*SECTION\s*\r?\n/.test(head) || /^999\s*\r?\n/.test(head)) return "dxf";
  return null;
}
export const PLAN_TYPE = { ...IMAGE_TYPE, pdf: "application/pdf", dxf: "application/dxf" } as const;
/** The extension of a storage key, when it is one of PLAN_TYPE's. */
export const keyKind = (key: string | null | undefined) => {
  const e = key?.split(".").pop() ?? "";
  return e in PLAN_TYPE ? (e as keyof typeof PLAN_TYPE) : null;
};

/** The request body, or null once it is larger than max bytes (checked as it streams, not only by Content-Length). */
export async function readCappedBytes(req: Request, max: number): Promise<Buffer | null> {
  const len = Number(req.headers.get("content-length") ?? 0);
  if (len > max) return null;
  if (!req.body) return Buffer.alloc(0);
  const reader = req.body.getReader();
  const parts: Uint8Array[] = [];
  let n = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    n += value.byteLength;
    if (n > max) { await reader.cancel(); return null; }
    parts.push(value);
  }
  return Buffer.concat(parts);
}

export const toArrayBuffer = (b: Buffer) => b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength) as ArrayBuffer;
