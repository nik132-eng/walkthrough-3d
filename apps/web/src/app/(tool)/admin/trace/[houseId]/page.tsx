import { forbidden, notFound, redirect } from "next/navigation";
import { currentUser } from "@/lib/auth";
import { db } from "@/lib/db";
import { HOUSE_ID, VERSION } from "@/lib/trace/server";
import TraceEditor from "./TraceEditor";

export const dynamic = "force-dynamic";

/** M3 click-to-trace editor for one version of a house. Admin, or the house's owner (SaaS /projects); anyone else gets 403
 *  whether or not the house exists. */
export default async function TracePage({ params, searchParams }: { params: Promise<{ houseId: string }>; searchParams: Promise<{ v?: string }> }) {
  const { houseId } = await params;
  const { v } = await searchParams;
  const user = await currentUser();
  if (!user) redirect(`/login?next=${encodeURIComponent(`/admin/trace/${houseId}`)}`);
  const house = HOUSE_ID.test(houseId) ? await db.house.findUnique({ where: { id: houseId }, include: { traces: { select: { version: true }, orderBy: { version: "asc" } }, versions: true } }) : null;
  const admin = user.role === "ADMIN";
  if (!admin && (!house || house.ownerId !== user.id)) forbidden();
  if (!house) notFound();
  const traced = house.traces.map((t) => t.version);
  const version = v && VERSION.test(v) ? Number(v) : traced.at(-1) ?? house.activeVersion + 1;
  const frozen = Boolean(house.versions.find((x) => x.n === version)?.committedAt);
  return (
    <TraceEditor houseId={house.id} houseName={house.name} slug={house.slug} version={version} traced={traced} frozen={frozen}
      back={admin && house.ownerId !== user.id ? { href: "/admin", label: "Admin" } : { href: `/projects/${house.id}`, label: "Project" }} />
  );
}
