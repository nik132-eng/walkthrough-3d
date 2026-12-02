import { NextResponse } from "next/server";
import { sameOrigin } from "@/lib/access";
import { destroySession } from "@/lib/auth";

export async function POST(req: Request) {
  if (!sameOrigin(req)) return new NextResponse("Bad origin", { status: 403 });
  await destroySession();
  return NextResponse.redirect(new URL("/", req.url), 303);
}
