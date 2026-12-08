import { adminGuard, generatePassword, USERNAME, USERNAME_RULE } from "@/lib/admin-server";
import { hashPassword } from "@/lib/auth";
import { db } from "@/lib/db";
import { readJson } from "@/lib/project-server";
import { json } from "@/lib/trace/server";

/** Admin: create an account for a client. {"username", "password"?: 10+ chars (else one is generated), "role"?: "VIEWER"|"ADMIN"}.
 *  The password is in this answer only (it is stored as an argon2id hash); the admin passes it on. */
export async function POST(req: Request) {
  const g = await adminGuard(req);
  if (g.error) return g.error;
  const r = await readJson(req, 4096);
  if ("error" in r) return r.error;
  const b = (r.body ?? {}) as { username?: unknown; password?: unknown; role?: unknown };
  const username = typeof b.username === "string" ? b.username.trim().toLowerCase() : "";
  if (!USERNAME.test(username)) return json({ error: USERNAME_RULE }, 400);
  const typed = typeof b.password === "string" ? b.password : "";
  if (typed && (typed.length < 10 || typed.length > 200)) return json({ error: "Password: 10 to 200 characters, or leave it empty to generate one" }, 400);
  const password = typed || generatePassword();
  const role = b.role === "ADMIN" ? "ADMIN" : "VIEWER";
  const user = await db.user.create({ data: { username, passwordHash: await hashPassword(password), role } })
    .catch((e: { code?: string }) => { if (e?.code === "P2002") return null; throw e; });
  if (!user) return json({ error: "That username is taken" }, 409);
  await db.auditLog.create({ data: { userId: g.user.id, action: `user-create ${username} ${role}` } });
  return json({ ok: true, id: user.id, username, role, password, generated: !typed }, 201);
}
