"use server";

import { revalidatePath } from "next/cache";
import { SLUG } from "@/lib/access";
import { hashPassword, requireAdmin } from "@/lib/auth";
import { db } from "@/lib/db";
import { ACTIVE } from "@/lib/project";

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

/** SaaS: a REVIEW build (committed by the worker with APPROVAL_REQUIRED=1) goes live. */
export async function approveJob(f: FormData) {
  const admin = await requireAdmin();
  const job = await db.buildJob.findUnique({ where: { id: text(f, "jobId") } });
  if (!job || job.status !== "REVIEW") throw new Error("Only a build waiting for review can be approved");
  const v = await db.houseVersion.findUnique({ where: { houseId_n: { houseId: job.houseId, n: job.version } } });
  if (!v?.committedAt) throw new Error("That version is not committed");
  await db.$transaction([
    db.buildJob.update({ where: { id: job.id }, data: { status: "READY", message: null } }),
    db.house.update({ where: { id: job.houseId }, data: { activeVersion: job.version, status: "READY" } }),
    db.auditLog.create({ data: { userId: admin.id, houseId: job.houseId, action: `job-approve v${job.version} ${job.id}` } }),
  ]);
  done();
}

/** SaaS: put a FAILED build or auto-trace back in the queue (not while another job of that house is active). */
export async function retryJob(f: FormData) {
  const admin = await requireAdmin();
  const job = await db.buildJob.findUnique({ where: { id: text(f, "jobId") } });
  if (!job || job.status !== "FAILED") throw new Error("Only a failed build can be retried");
  const v = await db.houseVersion.findUnique({ where: { houseId_n: { houseId: job.houseId, n: job.version } } });
  if (v?.committedAt) throw new Error("That version is already committed; the owner starts a new version");
  if (await db.buildJob.findFirst({ where: { houseId: job.houseId, status: { in: ACTIVE } } })) throw new Error("Another job of this house is queued or running");
  const r = await db.buildJob.updateMany({ where: { id: job.id, status: "FAILED" }, data: { status: "QUEUED", claimedAt: null, attempts: 0, message: "Retried by an admin" } });
  if (r.count === 1) {
    if (job.kind === "BUILD") await db.house.update({ where: { id: job.houseId }, data: { status: "BUILDING" } });
    await db.auditLog.create({ data: { userId: admin.id, houseId: job.houseId, action: `job-retry ${job.kind} v${job.version} ${job.id}` } });
  }
  done();
}
