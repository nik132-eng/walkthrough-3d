import { createReadStream } from "node:fs";
import { mkdir, stat, writeFile } from "node:fs/promises";
import { Readable } from "node:stream";
import path from "node:path";
import { get, put } from "@vercel/blob";

export type Stored = { stream: ReadableStream; size?: number; contentType?: string };

const TYPES: Record<string, string> = {
  glb: "model/gltf-binary", ktx2: "image/ktx2", json: "application/json", webp: "image/webp",
  png: "image/png", jpg: "image/jpeg", jpeg: "image/jpeg", bin: "application/octet-stream",
};
export const typeOf = (key: string) => TYPES[key.split(".").pop()!.toLowerCase()] ?? "application/octet-stream";

const root = () => path.resolve(/* turbopackIgnore: true */ process.env.STORAGE_DIR ?? ".storage");
const local = (key: string) => {
  const p = path.resolve(/* turbopackIgnore: true */ root(), key);
  if (!p.startsWith(root() + path.sep)) throw new Error("bad key");   // never leave the storage folder
  return p;
};

/** House files live under houses/<slug>/v<n>/<path>. Local driver for dev and tests, Vercel private Blob in production. */
export async function putFile(key: string, body: ArrayBuffer) {
  if (process.env.STORAGE_DRIVER === "blob") {
    await put(key, Buffer.from(body), { access: "private", allowOverwrite: true, addRandomSuffix: false, contentType: typeOf(key) });
    return;
  }
  const p = local(key);
  await mkdir(/* turbopackIgnore: true */ path.dirname(p), { recursive: true });
  await writeFile(/* turbopackIgnore: true */ p, Buffer.from(body));
}

export async function getFile(key: string): Promise<Stored | null> {
  if (process.env.STORAGE_DRIVER === "blob") {
    const r = await get(key, { access: "private" });
    return r && r.stream ? { stream: r.stream, contentType: typeOf(key) } : null;
  }
  const p = local(key);
  const s = await stat(/* turbopackIgnore: true */ p).catch(() => null);
  if (!s?.isFile()) return null;
  return { stream: Readable.toWeb(createReadStream(/* turbopackIgnore: true */ p)) as ReadableStream, size: s.size, contentType: typeOf(key) };
}
