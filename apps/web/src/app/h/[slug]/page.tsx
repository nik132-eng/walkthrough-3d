import { forbidden, notFound, redirect } from "next/navigation";
import { SLUG, viewAccess } from "@/lib/access";
import { currentUser } from "@/lib/auth";
import { db } from "@/lib/db";
import { shareUnlocked } from "@/lib/share";
import body from "@/generated/viewer-body";

// dynamic: every request is checked (Next sends Cache-Control: private, no-cache, no-store for it), so switching an Open
// link back to Private, or changing a share password, takes effect on the next request
export const dynamic = "force-dynamic";

const UNLOCK_CSS = `main.unlock{max-width:26rem;margin:0 auto;padding:1.5rem 16px;font:16px/1.5 system-ui,sans-serif}
main.unlock form{display:grid;gap:.7rem}main.unlock label{display:grid;gap:.2rem;font-size:.9rem}
main.unlock input,main.unlock button{font:inherit;padding:.6rem .7rem;border-radius:6px;border:1px solid #8886}
main.unlock button{background:#b9603a;color:#fff;border:0;min-height:44px}main.unlock .err{color:#c0392b}`;

export default async function HousePage({ params, searchParams }: { params: Promise<{ slug: string }>; searchParams: Promise<{ error?: string }> }) {
  const { slug } = await params;
  const user = await currentUser();
  const house = SLUG.test(slug) ? await db.house.findUnique({ where: { slug } }) : null;
  const access = house ? await viewAccess(user, house, await shareUnlocked(house)) : null;
  if (!access) {
    // a link with a username and password, live: ask for them (signed in or not)
    if (house && house.shareMode === "CREDENTIALS" && house.activeVersion >= 1) {
      const { error } = await searchParams;
      return (
        <main className="unlock">
          {/* own small styles: the site stylesheet would also restyle the viewer's buttons on this route */}
          <style>{UNLOCK_CSS}</style>
          <h1>{house.name}</h1>
          <p>This 3D walkthrough is protected. Enter the username and password you were sent with the link.</p>
          <form action={`/api/h/${slug}/unlock`} method="post" data-testid="unlock">
            <label>Username<input name="username" autoComplete="username" required autoCapitalize="none" autoFocus /></label>
            <label>Password<input name="password" type="password" autoComplete="current-password" required /></label>
            <button type="submit">Open the walkthrough</button>
          </form>
          {error === "1" && <p className="err" role="alert">Wrong username or password.</p>}
          {error === "2" && <p className="err" role="alert">Too many attempts. Wait 15 minutes and try again.</p>}
        </main>
      );
    }
    // otherwise exactly the old rules. Signed out -> login (whether the house is missing, private or not live yet);
    // signed in -> a missing house and a house without access look the same, so slugs cannot be probed
    if (!user) redirect(`/login?next=${encodeURIComponent(`/h/${slug}`)}`);
    if (!house) return user.role === "ADMIN" ? notFound() : forbidden();
    forbidden();
  }
  const h = house!;
  if (h.activeVersion < 1) return <p>This house has no published version yet.</p>;   // members only ("link" needs a live version)
  await db.auditLog.create({ data: { userId: user?.id ?? null, houseId: h.id, action: access === "member" ? "open" : h.shareMode === "CREDENTIALS" ? "open-credentials" : "open-link" } });
  return (
    <>
      <link rel="stylesheet" href="/viewer/viewer.css" precedence="default" />
      {/* the viewer script builds its own DOM inside this markup, so React must not diff it. Link visitors get no
          layout URL: their rearranging stays in this browser (localStorage), nothing is saved on the server. */}
      <div data-asset-base={`/api/h/${slug}/asset/${h.activeVersion}/`}
        {...(access === "member" ? { "data-layout-url": `/api/h/${slug}/layout`, "data-layout-version": h.activeVersion } : {})}
        suppressHydrationWarning dangerouslySetInnerHTML={{ __html: body }} />
      <script type="module" src="/viewer/viewer.js" />
    </>
  );
}
