import { NextResponse } from "next/server";
import { canView, safePath, SLUG } from "@/lib/access";
import { currentUser } from "@/lib/auth";
import { db } from "@/lib/db";
import { getFile } from "@/lib/storage";

type Ctx = { params: Promise<{ slug: string; ver: string; path: string[] }> };

/** Every file request is checked, not only the page: a copied URL is useless without a session that has access. */
export async function GET(_req: Request, { params }: Ctx) {
  const { slug, ver, path } = await params;
  const user = await currentUser();
  if (!user) return new NextResponse("Sign in", { status: 401 });
  const house = SLUG.test(slug) ? await db.house.findUnique({ where: { slug } }) : null;
  if (!house || !(await canView(user, house.id))) return new NextResponse("No access", { status: 403 });
  const n = Number(ver);
  if (!/^\d+$/.test(ver) || !safePath(path)) return new NextResponse("Not found", { status: 404 });
  if (n !== house.activeVersion && user.role !== "ADMIN") return new NextResponse("Not found", { status: 404 });
  const v = await db.houseVersion.findUnique({ where: { houseId_n: { houseId: house.id, n } } });
  if (!v?.committedAt) return new NextResponse("Not found", { status: 404 });
  const f = await getFile(`houses/${slug}/v${n}/${path.join("/")}`);
  if (!f) return new NextResponse("Not found", { status: 404 });
  const h = new Headers({
    "Content-Type": f.contentType ?? "application/octet-stream",
    "Cache-Control": "private, max-age=31536000, immutable",   // committed versions never change
    "X-Content-Type-Options": "nosniff",
  });
  if (f.size !== undefined) h.set("Content-Length", String(f.size));
  return new Response(f.stream, { headers: h });
}
