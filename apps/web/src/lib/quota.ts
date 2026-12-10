import { db } from "./db";
import { fmtBytes } from "./jobstatus";
import { storageUsage } from "./storage";

/* Free-tier guard (optional): MAX_PROJECTS_TOTAL caps the houses on the whole site, MAX_STORAGE_MB the stored files
 * (all houses). Unset, empty or 0 = no cap. Checked when a project is created, an image is uploaded and a build is
 * queued; a worker upload of a build already queued is not cut off half-way (a half-uploaded version is useless). */

const cap = (name: string) => {
  const n = Number(process.env[name] ?? "");
  return Number.isFinite(n) && n > 0 ? n : 0;
};
export const maxProjects = () => Math.floor(cap("MAX_PROJECTS_TOTAL"));
export const maxStorageBytes = () => cap("MAX_STORAGE_MB") * 1024 * 1024;

/** Why no new project may be made now, or null. */
export async function projectCapError(): Promise<string | null> {
  const max = maxProjects();
  if (!max) return null;
  const n = await db.house.count();
  return n >= max
    ? `This site holds its limit of ${max} projects (a free-hosting cap set by the admin). Delete a project you no longer need, or ask your admin to raise MAX_PROJECTS_TOTAL.`
    : null;
}

/** Why adding about `adding` bytes would go over the storage cap now, or null. */
export async function storageCapError(adding = 0): Promise<string | null> {
  const max = maxStorageBytes();
  if (!max) return null;
  let total = 0;
  try { total = (await storageUsage([])).total; } catch { return null; }     // storage not listable: never block on the guard itself
  return total + adding > max
    ? `Storage is full: ${fmtBytes(total)} of the ${fmtBytes(Math.round(max))} this site allows (a free-hosting cap set by the admin). Free space with "Delete old builds" or by deleting a project, or ask your admin to raise MAX_STORAGE_MB.`
    : null;
}
