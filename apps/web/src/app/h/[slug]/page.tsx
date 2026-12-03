import { forbidden, notFound, redirect } from "next/navigation";
import { canView, SLUG } from "@/lib/access";
import { currentUser } from "@/lib/auth";
import { db } from "@/lib/db";
import body from "@/generated/viewer-body";

export const dynamic = "force-dynamic";

export default async function HousePage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const user = await currentUser();
  if (!user) redirect(`/login?next=${encodeURIComponent(`/h/${slug}`)}`);
  const house = SLUG.test(slug) ? await db.house.findUnique({ where: { slug } }) : null;
  // a missing house and a house without access look the same to a viewer, so slugs cannot be probed
  if (!house) return user.role === "ADMIN" ? notFound() : forbidden();
  if (!(await canView(user, house.id))) forbidden();
  if (house.activeVersion < 1) return <p>This house has no published version yet.</p>;
  await db.auditLog.create({ data: { userId: user.id, houseId: house.id, action: "open" } });
  return (
    <>
      <link rel="stylesheet" href="/viewer/viewer.css" precedence="default" />
      {/* the viewer script builds its own DOM inside this markup, so React must not diff it */}
      <div data-asset-base={`/api/h/${slug}/asset/${house.activeVersion}/`} data-layout-url={`/api/h/${slug}/layout`} data-layout-version={house.activeVersion}
        suppressHydrationWarning dangerouslySetInnerHTML={{ __html: body }} />
      <script type="module" src="/viewer/viewer.js" />
    </>
  );
}
