import { generatePassword } from "@/lib/admin-server";
import { hashPassword } from "@/lib/auth";
import { db } from "@/lib/db";
import { projectGuard, readJson } from "@/lib/project-server";
import { SHARE_USERNAME } from "@/lib/share";
import { json } from "@/lib/trace/server";

type Ctx = { params: Promise<{ houseId: string }> };
const MODES = ["PRIVATE", "OPEN", "CREDENTIALS"] as const;

/** How the walkthrough link works. Owner or admin, same-origin JSON. Takes effect on the next request: /h/<slug> and its
 *  files are checked on every request and never cached for link visitors.
 *   {"mode": "PRIVATE"}  signed-in people with access only
 *   {"mode": "OPEN"}     anyone with the link, no sign-in
 *   {"mode": "CREDENTIALS", "username"?: 3-40 of a-z 0-9 . _ -, "password"?: 8-200 characters}
 *                        anyone with the link who types this username and password. Every such call sets a NEW password
 *                        (typed, or generated when absent) and so signs out every earlier visitor; the username may be
 *                        left out once set. The password is in this answer only (stored as an argon2id hash).
 *  Leaving CREDENTIALS clears the username and password (coming back needs a new one). */
export async function PUT(req: Request, { params }: Ctx) {
  const g = await projectGuard(req, (await params).houseId, true);
  if (g.error) return g.error;
  const r = await readJson(req, 1024);
  if ("error" in r) return r.error;
  const b = (r.body ?? {}) as { mode?: unknown; username?: unknown; password?: unknown };
  if (!MODES.includes(b.mode as never)) return json({ error: "mode must be PRIVATE, OPEN or CREDENTIALS" }, 400);
  const m = b.mode as (typeof MODES)[number];

  if (m === "CREDENTIALS") {
    const username = typeof b.username === "string" && b.username.trim() ? b.username.trim().toLowerCase() : g.house.shareUsername ?? "";
    if (!SHARE_USERNAME.test(username)) return json({ error: "Username: 3 to 40 of a-z 0-9 . _ -" }, 400);
    const typed = typeof b.password === "string" ? b.password : "";
    if (typed && (typed.length < 8 || typed.length > 200)) return json({ error: "Password: 8 to 200 characters, or leave it empty to generate one" }, 400);
    const password = typed || generatePassword();
    await db.house.update({ where: { id: g.house.id }, data: { shareMode: m, shareUsername: username, sharePasswordHash: await hashPassword(password) } });
    await db.auditLog.create({ data: { userId: g.user.id, houseId: g.house.id, action: g.house.shareMode === m ? "share-credentials-new-password" : "share-credentials" } });
    return json({ ok: true, mode: m, username, password, generated: !typed });
  }
  if (m !== g.house.shareMode || g.house.sharePasswordHash) {
    await db.house.update({ where: { id: g.house.id }, data: { shareMode: m, shareUsername: null, sharePasswordHash: null } });
    await db.auditLog.create({ data: { userId: g.user.id, houseId: g.house.id, action: `share-${m.toLowerCase()}` } });
  }
  return json({ ok: true, mode: m });
}
