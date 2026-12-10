import { safePath } from "@/lib/access";
import { db } from "@/lib/db";
import { deleteKeys, putFile } from "@/lib/storage";
import { readCappedBytes, toArrayBuffer } from "@/lib/upload";
import { runningJob, wjson } from "@/lib/worker";

const MAX_BYTES = 4_400_000;   // same limit and path rules as the admin upload (/api/admin/houses/<slug>/versions/<n>/files/...)

type Ctx = { params: Promise<{ id: string; path: string[] }> };

/** One bundle file -> houses/<slug>/v<version>/<path>. */
export async function PUT(req: Request, { params }: Ctx) {
  const { id, path } = await params;
  const g = await runningJob(req, id, "BUILD");
  if (g.error) return g.error;
  if (!safePath(path)) return wjson({ error: "Bad path" }, 400);
  const { house, version } = g.job;
  const v = await db.houseVersion.findUnique({ where: { houseId_n: { houseId: house.id, n: version } } });
  if (v?.committedAt) return wjson({ error: "Version already committed" }, 409);
  const body = await readCappedBytes(req, MAX_BYTES);
  if (!body || body.byteLength === 0) return wjson({ error: `File must be 1 byte to ${MAX_BYTES} bytes` }, 413);
  await db.houseVersion.upsert({ where: { houseId_n: { houseId: house.id, n: version } }, create: { houseId: house.id, n: version }, update: {} });
  const key = `houses/${house.slug}/v${version}/${path.join("/")}`;
  await putFile(key, toArrayBuffer(body));
  // the project may have been deleted while this file was on its way: then nothing may stay behind in storage
  if (!(await db.buildJob.findUnique({ where: { id: g.job.id }, select: { id: true } }))) {
    await deleteKeys([key]).catch(() => {});
    return wjson({ error: "No such job", reason: "deleted" }, 409);
  }
  return wjson({ ok: true, path: path.join("/"), bytes: body.byteLength });
}
