import { currentUser } from "@/lib/auth";
import { db } from "@/lib/db";
import { MAX_PROJECTS, slugFor } from "@/lib/project";
import { readJson } from "@/lib/project-server";
import { projectCapError } from "@/lib/quota";
import { emptyDoc } from "@/lib/trace/model";
import { json, strictSameOrigin } from "@/lib/trace/server";

/** New project {"name": "..."}: a house owned by the caller, their own access grant, and an empty v1 trace. */
export async function POST(req: Request) {
  if (!strictSameOrigin(req)) return json({ error: "Bad origin" }, 403);
  const user = await currentUser();
  if (!user) return json({ error: "Sign in" }, 401);
  const r = await readJson(req, 4096);
  if ("error" in r) return r.error;
  const name = typeof (r.body as { name?: unknown })?.name === "string" ? (r.body as { name: string }).name.trim().slice(0, 80) : "";
  if (!name) return json({ error: "Name is required" }, 400);
  const capped = await projectCapError();
  if (capped) return json({ error: capped }, 409);
  if ((await db.house.count({ where: { ownerId: user.id } })) >= MAX_PROJECTS) return json({ error: `At most ${MAX_PROJECTS} projects per account` }, 429);
  let house = null;
  for (let i = 0; i < 3 && !house; i++) {   // the random slug tail could collide; try another
    house = await db.house.create({
      data: {
        slug: slugFor(name), name, ownerId: user.id,
        access: { create: { userId: user.id } },
        traces: { create: { version: 1, data: emptyDoc() as object, updatedById: user.id } },
      },
    }).catch((e: { code?: string }) => { if (e?.code === "P2002") return null; throw e; });
  }
  if (!house) return json({ error: "Try again" }, 503);
  await db.auditLog.create({ data: { userId: user.id, houseId: house.id, action: "project-create" } });
  return json({ ok: true, id: house.id, slug: house.slug }, 201);
}
