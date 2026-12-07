import { NextResponse } from "next/server";
import { sameOrigin, SLUG } from "@/lib/access";
import { currentUser } from "@/lib/auth";
import { db } from "@/lib/db";
import { commitVersion } from "@/lib/commit";

/** Freezes a version and makes it the one viewers get. Needs the files the viewer loads first. */
export async function POST(req: Request, { params }: { params: Promise<{ slug: string; n: string }> }) {
  const { slug, n } = await params;
  const user = await currentUser();
  if (user?.role !== "ADMIN") return new NextResponse("Admin only", { status: user ? 403 : 401 });
  if (!sameOrigin(req)) return new NextResponse("Bad origin", { status: 403 });
  if (!SLUG.test(slug) || !/^[1-9]\d{0,3}$/.test(n)) return new NextResponse("Bad path", { status: 400 });
  const house = await db.house.findUnique({ where: { slug } });
  if (!house) return new NextResponse("No such house", { status: 404 });
  const r = await commitVersion(house, Number(n), true);
  if (!r.ok) return r.missing ? NextResponse.json({ error: r.error, missing: r.missing }, { status: r.status }) : new NextResponse(r.error, { status: r.status });
  return NextResponse.json({ ok: true, activeVersion: Number(n) });
}
