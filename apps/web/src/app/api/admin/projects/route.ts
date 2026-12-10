import { adminGuard } from "@/lib/admin-server";
import { db } from "@/lib/db";
import { slugFor } from "@/lib/project";
import { readJson } from "@/lib/project-server";
import { projectCapError } from "@/lib/quota";
import { emptyDoc } from "@/lib/trace/model";
import { HOUSE_ID, json } from "@/lib/trace/server";

/** Admin: a project made FOR a client, who sent the plan photos. {"name", "clientId"?, "clientCanEdit"?: boolean}.
 *  No client: the admin alone works on it and shares it by link. With a client: the client gets view access; with
 *  clientCanEdit the client is also the owner (may trace, build and change sharing from /projects). The admin then
 *  uploads the plan on /projects/<id>, exactly as an owner would. */
export async function POST(req: Request) {
  const g = await adminGuard(req);
  if (g.error) return g.error;
  const r = await readJson(req, 4096);
  if ("error" in r) return r.error;
  const b = (r.body ?? {}) as { name?: unknown; clientId?: unknown; clientCanEdit?: unknown };
  const name = typeof b.name === "string" ? b.name.trim().slice(0, 80) : "";
  if (!name) return json({ error: "Name is required" }, 400);
  const capped = await projectCapError();
  if (capped) return json({ error: capped }, 409);
  let clientId: string | null = null;
  if (typeof b.clientId === "string" && b.clientId) {
    const c = HOUSE_ID.test(b.clientId) ? await db.user.findUnique({ where: { id: b.clientId } }) : null;
    if (!c) return json({ error: "No such client" }, 400);
    clientId = c.id;
  }
  const owner = clientId && b.clientCanEdit === true ? clientId : null;
  let house = null;
  for (let i = 0; i < 3 && !house; i++) {
    house = await db.house.create({
      data: {
        slug: slugFor(name), name, ownerId: owner,
        ...(clientId ? { access: { create: { userId: clientId } } } : {}),
        traces: { create: { version: 1, data: emptyDoc() as object, updatedById: g.user.id } },
      },
    }).catch((e: { code?: string }) => { if (e?.code === "P2002") return null; throw e; });
  }
  if (!house) return json({ error: "Try again" }, 503);
  await db.auditLog.create({ data: { userId: g.user.id, houseId: house.id, action: `project-create-for ${clientId ?? "-"}${owner ? " owner" : ""}` } });
  return json({ ok: true, id: house.id, slug: house.slug }, 201);
}
