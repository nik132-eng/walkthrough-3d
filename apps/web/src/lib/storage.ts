import { createReadStream } from "node:fs";
import { mkdir, readdir, rm, stat, writeFile } from "node:fs/promises";
import { Readable } from "node:stream";
import path from "node:path";
import { del, get, list, put } from "@vercel/blob";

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
  invalidateUsage();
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

/* ------------------------------------------------------------------------------------------------ listing, deleting, usage
 * Every stored file of a house is under one of: houses/<slug>/ (built versions), traces/<houseId>/ (plan images),
 * projects/<houseId>/ (exterior photo). No table records them; the storage itself is listed (Blob: one paged `list`
 * call per 1000 files, an "advanced operation" on Vercel's free tier, so the usage is cached for 5 min per instance). */
export type FileInfo = { key: string; size: number; url?: string };

async function walk(dir: string, base: string, out: FileInfo[]) {
  const items = await readdir(/* turbopackIgnore: true */ dir, { withFileTypes: true }).catch(() => []);
  for (const it of items) {
    const p = path.join(dir, it.name);
    if (it.isDirectory()) await walk(p, base, out);
    else if (it.isFile()) {
      const s = await stat(/* turbopackIgnore: true */ p).catch(() => null);
      if (s) out.push({ key: path.relative(base, p).split(path.sep).join("/"), size: s.size });
    }
  }
}

/** Every stored file whose key starts with prefix ("" = everything). */
export async function listFiles(prefix: string): Promise<FileInfo[]> {
  if (process.env.STORAGE_DRIVER === "blob") {
    const out: FileInfo[] = [];
    let cursor: string | undefined;
    do {
      const r = await list({ prefix, cursor, limit: 1000 });
      for (const b of r.blobs) out.push({ key: b.pathname, size: b.size, url: b.url });
      cursor = r.hasMore ? r.cursor : undefined;
    } while (cursor);
    return out;
  }
  const out: FileInfo[] = [];
  const base = root();
  // walk from the deepest folder the prefix names, then keep the keys that really start with it
  const dir = prefix.includes("/") ? prefix.slice(0, prefix.lastIndexOf("/")) : "";
  await walk(dir ? local(dir) : base, base, out);
  return out.filter((f) => f.key.startsWith(prefix));
}

const PREFIX = /^[A-Za-z0-9._-]+\/([A-Za-z0-9._-]+\/)*$/;

/** Delete every file under these prefixes (each a folder ending in "/", never "" or part of a name). What went. */
export async function deletePrefixes(prefixes: string[]): Promise<{ files: number; bytes: number }> {
  let files = 0, bytes = 0;
  for (const prefix of prefixes) {
    if (!PREFIX.test(prefix) || prefix.split("/").some((x) => /^\.+$/.test(x))) throw new Error(`bad prefix ${prefix}`);
    const got = await listFiles(prefix);
    files += got.length;
    bytes += got.reduce((a, f) => a + f.size, 0);
    if (process.env.STORAGE_DRIVER === "blob") {
      for (let i = 0; i < got.length; i += 100) await del(got.slice(i, i + 100).map((f) => f.url ?? f.key));
    } else {
      await rm(/* turbopackIgnore: true */ local(prefix.slice(0, -1)), { recursive: true, force: true });
    }
  }
  invalidateUsage();
  return { files, bytes };
}

/** Delete these exact keys (a file written after its job vanished). */
export async function deleteKeys(keys: string[]) {
  for (const key of keys) {
    if (process.env.STORAGE_DRIVER === "blob") await del(key);
    else await rm(/* turbopackIgnore: true */ local(key), { force: true });
  }
  invalidateUsage();
}

/** The storage prefixes that hold a house's files. */
export const housePrefixes = (h: { id: string; slug: string }) => [`houses/${h.slug}/`, `traces/${h.id}/`, `projects/${h.id}/`];

// on globalThis: Next bundles pages and route handlers separately, and a write in one must clear the cache of the other
const g = globalThis as { __wtUsage?: { at: number; files: FileInfo[] } | null };
const USAGE_TTL = 2 * 60 * 1000;
export function invalidateUsage() { g.__wtUsage = null; }

/** Bytes stored per house id and in all (whole store, so files of deleted houses count in the total). Blob: one listing,
 *  cached for 2 minutes per server process (each listing is a billed "advanced operation"); local disk: listed each time. */
export async function storageUsage(houses: { id: string; slug: string }[], fresh = false) {
  const blob = process.env.STORAGE_DRIVER === "blob";
  if (fresh || !blob || !g.__wtUsage || Date.now() - g.__wtUsage.at > USAGE_TTL) g.__wtUsage = { at: Date.now(), files: await listFiles("") };
  const usageCache = g.__wtUsage;
  const bySlug = new Map(houses.map((h) => [h.slug, h.id]));
  const ids = new Set(houses.map((h) => h.id));
  const perHouse: Record<string, number> = {};
  let total = 0;
  for (const f of usageCache.files) {
    total += f.size;
    const [top, second] = f.key.split("/");
    const id = top === "houses" ? bySlug.get(second) : (top === "traces" || top === "projects") && ids.has(second) ? second : undefined;
    if (id) perHouse[id] = (perHouse[id] ?? 0) + f.size;
  }
  return { perHouse, total, files: usageCache.files.length };
}
