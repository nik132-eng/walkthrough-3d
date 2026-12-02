import { cleanLayout, type Plan } from "@/generated/layout-rules";
import { getFile } from "./storage";

export const MAX_BODY = 32 * 1024;      // bytes; a full layout of 30 pieces is about 2 kB
export const MAX_ITEMS = 200;

/** plan.json of a committed house version, read from storage (cached per process: committed versions never change). */
const plans = new Map<string, Plan>();
export async function planOf(house: { id: string; slug: string }, version: number): Promise<Plan | null> {
  const key = `houses/${house.slug}/v${version}/plan.json`;
  const ck = `${house.id}:${key}`;
  if (plans.has(ck)) return plans.get(ck)!;
  const f = await getFile(key);
  if (!f) return null;
  try {
    const plan = JSON.parse(await new Response(f.stream).text()) as Plan;
    if (!plan || !Array.isArray(plan.furniture) || !plan.site || !Array.isArray(plan.site.plot)) return null;
    plans.set(ck, plan);
    return plan;
  } catch {
    return null;
  }
}

/** Parse and check a PUT body: { version, items: [{ id, x, z, rotationY }] }. Every item must name a movable piece of this
 *  plan, once, with finite numbers inside the plot; anything else refuses the whole layout (nothing is dropped silently). */
export function parseLayout(plan: Plan, body: unknown): { version: number; items: { id: string; x: number; z: number; rotationY: number }[] } | string {
  if (!body || typeof body !== "object") return "body must be a JSON object";
  const b = body as { version?: unknown; items?: unknown };
  if (!Number.isInteger(b.version)) return "version must be an integer";
  if (!Array.isArray(b.items) || b.items.length > MAX_ITEMS) return `items must be an array of at most ${MAX_ITEMS}`;
  const ids = new Set<string>();
  for (const it of b.items) {
    if (!it || typeof it !== "object") return "each item must be an object";
    const keys = Object.keys(it).sort().join(",");
    if (keys !== "id,rotationY,x,z") return "each item has exactly id, x, z, rotationY";
    const id = (it as { id: unknown }).id;
    if (typeof id !== "string" || ids.has(id)) return "item ids must be unique strings";
    ids.add(id);
  }
  const clean = cleanLayout(plan, b.items);
  if (clean.size !== b.items.length) return "an item names a piece that cannot move, or lies outside the plot";
  return { version: b.version as number, items: [...clean].map(([id, p]) => ({ id, x: p.x, z: p.z, rotationY: p.rotationY })) };
}

/** The request body as text, refusing more than `max` bytes without reading the rest. */
export async function readCapped(req: Request, max = MAX_BODY): Promise<string | null> {
  const len = Number(req.headers.get("content-length") ?? 0);
  if (len > max) return null;
  if (!req.body) return "";
  const reader = req.body.getReader();
  const parts: Uint8Array[] = [];
  let n = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    n += value.byteLength;
    if (n > max) { await reader.cancel(); return null; }
    parts.push(value);
  }
  return Buffer.concat(parts).toString("utf8");
}
