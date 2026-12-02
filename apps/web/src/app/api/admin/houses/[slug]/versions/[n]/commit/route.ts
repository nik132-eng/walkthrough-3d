import { NextResponse } from "next/server";
import { sameOrigin, SLUG } from "@/lib/access";
import { currentUser } from "@/lib/auth";
import { db } from "@/lib/db";
import { getFile } from "@/lib/storage";

const REQUIRED = ["assets.json", "house.glb", "plan.json", "lightmaps.json", "materials.json"];

/** Freezes a version and makes it the one viewers get. Needs the files the viewer loads first. */
export async function POST(req: Request, { params }: { params: Promise<{ slug: string; n: string }> }) {
  const { slug, n } = await params;
  const user = await currentUser();
  if (user?.role !== "ADMIN") return new NextResponse("Admin only", { status: user ? 403 : 401 });
  if (!sameOrigin(req)) return new NextResponse("Bad origin", { status: 403 });
  if (!SLUG.test(slug) || !/^[1-9]\d{0,3}$/.test(n)) return new NextResponse("Bad path", { status: 400 });
  const house = await db.house.findUnique({ where: { slug } });
  if (!house) return new NextResponse("No such house", { status: 404 });
  const v = await db.houseVersion.findUnique({ where: { houseId_n: { houseId: house.id, n: Number(n) } } });
  if (!v) return new NextResponse("Nothing uploaded for this version", { status: 404 });
  if (v.committedAt) return new NextResponse("Already committed", { status: 409 });
  const missing: string[] = [];
  for (const f of REQUIRED) {
    const got = await getFile(`houses/${slug}/v${n}/${f}`);
    if (!got) missing.push(f);
    else await got.stream.cancel();
  }
  if (missing.length) return NextResponse.json({ error: "Missing files", missing }, { status: 422 });
  await db.$transaction([
    db.houseVersion.update({ where: { houseId_n: { houseId: house.id, n: Number(n) } }, data: { committedAt: new Date() } }),
    db.house.update({ where: { id: house.id }, data: { activeVersion: Number(n), status: "READY" } }),
  ]);
  return NextResponse.json({ ok: true, activeVersion: Number(n) });
}
