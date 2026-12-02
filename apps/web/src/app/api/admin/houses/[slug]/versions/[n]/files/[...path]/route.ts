import { NextResponse } from "next/server";
import { safePath, sameOrigin, SLUG } from "@/lib/access";
import { currentUser } from "@/lib/auth";
import { db } from "@/lib/db";
import { putFile } from "@/lib/storage";

const MAX_BYTES = 4_400_000;   // one file per request keeps each call under the platform's request body limit

type Ctx = { params: Promise<{ slug: string; n: string; path: string[] }> };

export async function PUT(req: Request, { params }: Ctx) {
  const { slug, n, path } = await params;
  const user = await currentUser();
  if (user?.role !== "ADMIN") return new NextResponse("Admin only", { status: user ? 403 : 401 });
  if (!sameOrigin(req)) return new NextResponse("Bad origin", { status: 403 });
  if (!SLUG.test(slug) || !/^[1-9]\d{0,3}$/.test(n) || !safePath(path)) return new NextResponse("Bad path", { status: 400 });
  const house = await db.house.findUnique({ where: { slug } });
  if (!house) return new NextResponse("No such house", { status: 404 });
  const v = await db.houseVersion.findUnique({ where: { houseId_n: { houseId: house.id, n: Number(n) } } });
  if (v?.committedAt) return new NextResponse("Version already committed; upload a new version number", { status: 409 });
  const body = await req.arrayBuffer();
  if (body.byteLength === 0 || body.byteLength > MAX_BYTES) return new NextResponse(`File must be 1 byte to ${MAX_BYTES} bytes`, { status: 413 });
  await db.houseVersion.upsert({ where: { houseId_n: { houseId: house.id, n: Number(n) } }, create: { houseId: house.id, n: Number(n) }, update: {} });
  await putFile(`houses/${slug}/v${n}/${path.join("/")}`, body);
  return NextResponse.json({ ok: true, path: path.join("/"), bytes: body.byteLength });
}
