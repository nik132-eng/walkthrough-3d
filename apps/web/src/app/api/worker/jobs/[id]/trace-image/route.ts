import { db } from "@/lib/db";
import { storageCapError } from "@/lib/quota";
import { deleteKeys, putFile } from "@/lib/storage";
import { imageKind, readCappedBytes, toArrayBuffer } from "@/lib/upload";
import { runningJob, wjson } from "@/lib/worker";

type Ctx = { params: Promise<{ id: string }> };
/** Vercel functions take at most 4.5 MB per request: the worker sends a JPEG when the PNG would be larger. */
const WORK_IMAGE_BYTES = 4_400_000;

/** A TRACE job's working image (PNG or JPEG): the straightened photo, page 1 of the PDF or the drawn DXF the draft's pixels belong
 *  to. Staged under the job's id; the trace POST makes it the editor's background in the same write as the draft, so a
 *  refused draft never changes what the editor shows. Sent again, it replaces the staged file.
 *  The file is also removed if the job stopped meanwhile. */
export async function PUT(req: Request, { params }: Ctx) {
  const g = await runningJob(req, (await params).id, "TRACE");
  if (g.error) return g.error;
  const { job } = g;
  const body = await readCappedBytes(req, WORK_IMAGE_BYTES);
  if (body === null) return wjson({ error: `Image must be at most ${WORK_IMAGE_BYTES} bytes` }, 413);
  const k = imageKind(body);
  if (k !== "png" && k !== "jpg") return wjson({ error: "PNG or JPEG only" }, 415);
  const full = await storageCapError(body.byteLength);
  if (full) return wjson({ error: full }, 507);
  const key = `traces/${job.houseId}/v${job.version}/work-${job.id}.${k}`;
  await putFile(key, toArrayBuffer(body));
  const report = { ...((job.report as Record<string, unknown> | null) ?? {}), workImageKey: key };
  const saved = await db.buildJob.updateMany({ where: { id: job.id, status: job.status }, data: { report } });
  if (saved.count !== 1) {
    await deleteKeys([key]).catch(() => undefined);
    return wjson({ error: "Job is no longer running" }, 409);
  }
  return wjson({ ok: true, bytes: body.byteLength });
}
