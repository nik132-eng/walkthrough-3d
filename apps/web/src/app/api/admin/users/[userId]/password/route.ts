import { adminGuard, generatePassword } from "@/lib/admin-server";
import { hashPassword } from "@/lib/auth";
import { db } from "@/lib/db";
import { readJson } from "@/lib/project-server";
import { HOUSE_ID, json } from "@/lib/trace/server";

type Ctx = { params: Promise<{ userId: string }> };

/** Admin: set a new password for an account ({"password"?}: 10+ chars, else generated) and sign that account out
 *  everywhere (its sessions are deleted). The new password is in this answer only. */
export async function POST(req: Request, { params }: Ctx) {
  const g = await adminGuard(req);
  if (g.error) return g.error;
  const userId = (await params).userId;
  const r = await readJson(req, 4096);
  if ("error" in r) return r.error;
  const typed = typeof (r.body as { password?: unknown })?.password === "string" ? (r.body as { password: string }).password : "";
  if (typed && (typed.length < 10 || typed.length > 200)) return json({ error: "Password: 10 to 200 characters, or leave it empty to generate one" }, 400);
  const user = HOUSE_ID.test(userId) ? await db.user.findUnique({ where: { id: userId } }) : null;   // cuids, like house ids
  if (!user) return json({ error: "No such user" }, 404);
  const password = typed || generatePassword();
  await db.$transaction([
    db.user.update({ where: { id: user.id }, data: { passwordHash: await hashPassword(password) } }),
    db.session.deleteMany({ where: { userId: user.id } }),
    db.loginAttempt.deleteMany({ where: { key: { startsWith: `${user.username}|` } } }),
    db.auditLog.create({ data: { userId: g.user.id, action: `user-password ${user.username}` } }),
  ]);
  return json({ ok: true, username: user.username, password, generated: !typed });
}
