import { forbidden, notFound, redirect } from "next/navigation";
import { currentUser } from "@/lib/auth";
import { db } from "@/lib/db";
import { canEdit, workingVersion, type Intake } from "@/lib/project";
import type { PlanSrc } from "@/lib/trace/model";
import { HOUSE_ID } from "@/lib/trace/server";
import { storageUsage } from "@/lib/storage";
import ProjectClient from "./ProjectClient";

export const dynamic = "force-dynamic";

/** One project: plan upload, exterior photo, trace, intake, 3D preview, build and status, sharing. Owner or admin;
 *  anyone else gets 403 whether or not it exists. */
export default async function Project({ params }: { params: Promise<{ houseId: string }> }) {
  const { houseId } = await params;
  const user = await currentUser();
  if (!user) redirect(`/login?next=${encodeURIComponent(`/projects/${houseId}`)}`);
  const house = HOUSE_ID.test(houseId) ? await db.house.findUnique({ where: { id: houseId }, include: { access: { include: { user: { select: { username: true, id: true } } } } } }) : null;
  if (!canEdit(user, house)) return user.role === "ADMIN" && !house ? notFound() : forbidden();
  const h = house!;
  const version = await workingVersion(h.id);
  const [trace, hv, versions, usage] = await Promise.all([
    db.trace.findUnique({ where: { houseId_version: { houseId: h.id, version } } }),
    db.houseVersion.findUnique({ where: { houseId_n: { houseId: h.id, n: version } } }),
    db.houseVersion.findMany({ where: { houseId: h.id, committedAt: { not: null } }, select: { n: true } }),
    storageUsage([h]).catch(() => null),
  ]);
  const doc = (trace?.data ?? null) as PlanSrc | null;
  return (
    <ProjectClient
      id={h.id} name={h.name} slug={h.slug} version={version} frozen={Boolean(hv?.committedAt)} activeVersion={h.activeVersion}
      hasImage={Boolean(trace?.imageKey)} imageShown={Boolean(trace?.workImageKey) || !/\.(pdf|dxf)$/.test(trace?.imageKey ?? "")} hasExterior={Boolean(h.exteriorImageKey)} doc={doc}
      intake={(h.intake ?? null) as Intake | null} shareMode={h.shareMode} shareUsername={h.shareUsername}
      storageBytes={usage ? usage.perHouse[h.id] ?? 0 : null} oldBuilds={versions.filter((v) => v.n !== h.activeVersion).length}
      viewers={h.access.filter((a) => a.userId !== h.ownerId).map((a) => a.user.username)}
    />
  );
}
