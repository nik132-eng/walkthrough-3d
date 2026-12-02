"use server";

import { revalidatePath } from "next/cache";
import { SLUG } from "@/lib/access";
import { hashPassword, requireAdmin } from "@/lib/auth";
import { db } from "@/lib/db";

const text = (f: FormData, k: string) => String(f.get(k) ?? "").trim();
const done = () => revalidatePath("/admin");

export async function createHouse(f: FormData) {
  await requireAdmin();
  const slug = text(f, "slug"), name = text(f, "name");
  if (!SLUG.test(slug) || slug.length > 60 || !name) throw new Error("Slug: lower-case letters, digits and single dashes. Name is required.");
  await db.house.create({ data: { slug, name } });
  done();
}

export async function createUser(f: FormData) {
  await requireAdmin();
  const username = text(f, "username").toLowerCase(), password = String(f.get("password") ?? "");
  const role = text(f, "role") === "ADMIN" ? "ADMIN" : "VIEWER";
  if (!/^[a-z0-9._-]{3,40}$/.test(username)) throw new Error("Username: 3 to 40 of a-z 0-9 . _ -");
  if (password.length < 10) throw new Error("Password must be at least 10 characters");
  await db.user.create({ data: { username, passwordHash: await hashPassword(password), role } });
  done();
}

export async function grantAccess(f: FormData) {
  await requireAdmin();
  const userId = text(f, "userId"), houseId = text(f, "houseId"), exp = text(f, "expiresAt");
  const expiresAt = exp ? new Date(`${exp}T23:59:59Z`) : null;
  if (expiresAt && Number.isNaN(expiresAt.getTime())) throw new Error("Bad date");
  await db.houseAccess.upsert({ where: { userId_houseId: { userId, houseId } }, create: { userId, houseId, expiresAt }, update: { expiresAt } });
  done();
}

export async function revokeAccess(f: FormData) {
  await requireAdmin();
  await db.houseAccess.delete({ where: { userId_houseId: { userId: text(f, "userId"), houseId: text(f, "houseId") } } });
  done();
}

/** Roll forward or back to a committed version. */
export async function activateVersion(f: FormData) {
  await requireAdmin();
  const houseId = text(f, "houseId"), n = Number(text(f, "n"));
  const v = await db.houseVersion.findUnique({ where: { houseId_n: { houseId, n } } });
  if (!v?.committedAt) throw new Error("That version is not committed");
  await db.house.update({ where: { id: houseId }, data: { activeVersion: n } });
  done();
}
