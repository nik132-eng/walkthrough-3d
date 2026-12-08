import { forbidden, notFound, redirect } from "next/navigation";
import { SLUG, viewAccess } from "@/lib/access";
import { currentUser } from "@/lib/auth";
import { db } from "@/lib/db";
import body from "@/generated/viewer-body";

// dynamic: every request is checked (Next sends Cache-Control: private, no-cache, no-store for it), so switching an Open
// link back to Private takes effect on the next request
export const dynamic = "force-dynamic";

export default async function HousePage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const user = await currentUser();
  const house = SLUG.test(slug) ? await db.house.findUnique({ where: { slug } }) : null;
  const access = house ? await viewAccess(user, house) : null;
  // no access: exactly the old rules. Signed out -> login (whether the house is missing, private or not live yet);
  // signed in -> a missing house and a house without access look the same, so slugs cannot be probed
  if (!access) {
    if (!user) redirect(`/login?next=${encodeURIComponent(`/h/${slug}`)}`);
    if (!house) return user.role === "ADMIN" ? notFound() : forbidden();
    forbidden();
  }
  const h = house!;
  if (h.activeVersion < 1) return <p>This house has no published version yet.</p>;   // members only ("link" needs a live version)
  await db.auditLog.create({ data: { userId: user?.id ?? null, houseId: h.id, action: access === "member" ? "open" : "open-link" } });
  return (
    <>
      <link rel="stylesheet" href="/viewer/viewer.css" precedence="default" />
      {/* the viewer script builds its own DOM inside this markup, so React must not diff it. Open-link visitors get no
          layout URL: their rearranging stays in this browser (localStorage), nothing is saved on the server. */}
      <div data-asset-base={`/api/h/${slug}/asset/${h.activeVersion}/`}
        {...(access === "member" ? { "data-layout-url": `/api/h/${slug}/layout`, "data-layout-version": h.activeVersion } : {})}
        suppressHydrationWarning dangerouslySetInnerHTML={{ __html: body }} />
      <script type="module" src="/viewer/viewer.js" />
    </>
  );
}
