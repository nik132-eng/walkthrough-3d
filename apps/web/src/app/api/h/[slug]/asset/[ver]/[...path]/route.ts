import { NextResponse } from "next/server";
import { safePath, SLUG, viewAccess } from "@/lib/access";
import { currentUser } from "@/lib/auth";
import { db } from "@/lib/db";
import { shareUnlocked } from "@/lib/share";
import { getFile } from "@/lib/storage";

const NO_STORE = { "Cache-Control": "private, no-store" };
type Ctx = { params: Promise<{ slug: string; ver: string; path: string[] }> };

/** Every file request is checked, not only the page: a copied URL is useless without a session that has access, unless
 *  the owner made the house an Open link, or a link with a password and this browser unlocked it (then the live
 *  version's files, uncached). */
export async function GET(_req: Request, { params }: Ctx) {
  const { slug, ver, path } = await params;
  const user = await currentUser();
  const house = SLUG.test(slug) ? await db.house.findUnique({ where: { slug } }) : null;
  const access = house ? await viewAccess(user, house, await shareUnlocked(house)) : null;
  // no access: the old answers (401 signed out, 403 signed in; a missing house looks the same as a private one)
  if (!access) return new NextResponse(user ? "No access" : "Sign in", { status: user ? 403 : 401, headers: NO_STORE });
  const n = Number(ver);
  if (!/^\d+$/.test(ver) || !safePath(path)) return new NextResponse("Not found", { status: 404 });
  // only admins may fetch other versions; an Open link is the live version only
  if (n !== house!.activeVersion && !(access === "member" && user?.role === "ADMIN")) return new NextResponse("Not found", { status: 404 });
  const v = await db.houseVersion.findUnique({ where: { houseId_n: { houseId: house!.id, n } } });
  if (!v?.committedAt) return new NextResponse("Not found", { status: 404 });
  const f = await getFile(`houses/${slug}/v${n}/${path.join("/")}`);
  if (!f) return new NextResponse("Not found", { status: 404 });
  const h = new Headers({
    "Content-Type": f.contentType ?? "application/octet-stream",
    // members: committed versions never change, so their browser may keep them (as before). Open-link visitors: their
    // access ends the moment the owner switches back to Private, so nothing may be kept, by a browser or a CDN.
    "Cache-Control": access === "member" ? "private, max-age=31536000, immutable" : "private, no-store",
    "X-Content-Type-Options": "nosniff",
  });
  if (f.size !== undefined) h.set("Content-Length", String(f.size));
  return new Response(f.stream, { headers: h });
}
