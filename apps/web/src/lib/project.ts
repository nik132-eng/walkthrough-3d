import { randomBytes } from "node:crypto";
import { db } from "./db";
import { ROOM_TYPES, validateDoc, type PlanSrc, type RoomType } from "./trace/model";

/* SaaS self-serve: projects are houses with an owner (House.ownerId). */

type U = { id: string; role: "ADMIN" | "VIEWER" };
export const MAX_PROJECTS = 20;                 // per user
export const ACTIVE: ("QUEUED" | "BUILDING" | "LIGHTING" | "PACKING" | "REVIEW")[] = ["QUEUED", "BUILDING", "LIGHTING", "PACKING", "REVIEW"];
export const RUNNING: ("BUILDING" | "LIGHTING" | "PACKING")[] = ["BUILDING", "LIGHTING", "PACKING"];
export const STYLES = ["warm", "cool", "natural"] as const;

/** May this user change this house (trace, upload, intake, build, invite)? Admins, and the house's owner. */
export const canEdit = (user: U | null, house: { ownerId: string | null } | null) =>
  Boolean(user && house && (user.role === "ADMIN" || house.ownerId === user.id));

/** "My Home 2!" -> "my-home-2-k3x9": readable, and the random tail keeps slugs from colliding or being guessed. */
export function slugFor(name: string) {
  const base = name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 40).replace(/-+$/, "") || "home";
  const tail = Array.from(randomBytes(4), (b) => "abcdefghijklmnopqrstuvwxyz0123456789"[b % 36]).join("");
  return `${base}-${tail}`;
}

export type Intake = { levels: 1; style: (typeof STYLES)[number]; roomTypes: Record<string, RoomType>; notes?: string };

/** The intake the owner fills in on /projects/<id>, or the list of problems with it. */
export function validateIntake(x: unknown): { intake: Intake } | { errors: string[] } {
  const errors: string[] = [];
  if (!x || typeof x !== "object" || Array.isArray(x)) return { errors: ["intake must be an object"] };
  const o = x as Record<string, unknown>;
  for (const k of Object.keys(o)) if (!["levels", "style", "roomTypes", "notes"].includes(k)) errors.push(`unknown key ${k}`);
  if (o.levels !== 1) errors.push("levels must be 1 (one floor for now)");
  if (!STYLES.includes(o.style as never)) errors.push(`style must be one of ${STYLES.join(", ")}`);
  const rt = o.roomTypes ?? {};
  if (!rt || typeof rt !== "object" || Array.isArray(rt)) errors.push("roomTypes must be an object");
  else {
    const entries = Object.entries(rt as Record<string, unknown>);
    if (entries.length > 500) errors.push("too many rooms");
    for (const [id, t] of entries) {
      if (!/^[a-z][a-z0-9_]{0,39}$/.test(id)) errors.push(`bad room id ${id.slice(0, 40)}`);
      if (!ROOM_TYPES.includes(t as RoomType)) errors.push(`room ${id.slice(0, 40)}: type must be one of ${ROOM_TYPES.join(", ")}`);
    }
  }
  if (o.notes !== undefined && (typeof o.notes !== "string" || o.notes.length > 1000)) errors.push("notes: text up to 1000 characters");
  if (errors.length) return { errors: errors.slice(0, 10) };
  return { intake: { levels: 1, style: o.style as Intake["style"], roomTypes: (rt ?? {}) as Record<string, RoomType>, ...(typeof o.notes === "string" ? { notes: o.notes } : {}) } };
}

/** Why this trace cannot be built yet (empty = buildable): schema-valid, a scale, at least one room and one wall. */
export function buildProblems(data: unknown): string[] {
  if (!data) return ["Nothing traced yet"];
  const errs = validateDoc(data);
  if (errs.length) return errs.slice(0, 5);
  const d = data as PlanSrc;
  const out: string[] = [];
  if (!d.editor?.scale) out.push("Set the scale in the trace editor (Scale tool)");
  if (!d.walls.length) out.push("Trace at least one wall");
  if (!d.rooms.length) out.push("Name at least one room (Room tool)");
  return out;
}

/** The trace a worker gets: room types from the intake written into the rooms (the worker infers missing ones). */
export function traceWithTypes(data: PlanSrc, intake: Intake | null): PlanSrc {
  const types = intake?.roomTypes ?? {};
  return { ...data, rooms: data.rooms.map((r) => (types[r.id] ? { ...r, type: types[r.id] } : r)) };
}

/** The version the owner is working on: the newest trace (v1 for a new project). */
export async function workingVersion(houseId: string) {
  const t = await db.trace.findFirst({ where: { houseId }, orderBy: { version: "desc" }, select: { version: true } });
  return t?.version ?? 1;
}

/* ------------------------------------------------------------------------------------------------ auto-trace */
export const TRACES_PER_DAY = 10;              // per house: an auto-trace takes seconds of a worker, but not for free

/** Has anyone traced anything here yet (walls, doors, windows, rooms or a scale)? Auto-trace replaces it only on request. */
export function hasTraceContent(data: unknown): boolean {
  if (!data || typeof data !== "object") return false;
  const d = data as Partial<PlanSrc>;
  return Boolean(d.walls?.length || d.doors?.length || d.windows?.length || d.rooms?.length || d.editor?.scale);
}

/** What the project page shows after an auto-trace: counts from the saved draft itself, the scale source and the
 *  warnings from tools/auto_trace.py's report (trimmed; the report is worker input, so only these fields, as text). */
export type TraceConfidence = { score: number; level: string; needsManual: boolean; reasons: string[] };
export type TraceSummary = { counts: { walls: number; doors: number; windows: number; rooms: number }; scale: string; pxPerM: number; warnings: string[]; seconds: number | null;
  /** tools/auto_trace.py's self-check (0..1, reasons); null for reports from before it existed */
  confidence: TraceConfidence | null; photo: boolean;
  /** "Captured from your drawing / not found" (report.captured); empty for reports from before it existed */
  captured: TraceCaptured[] };
export type TraceCaptured = { item: string; found: number; status: "captured" | "unsure" | "not found"; note: string };
export function traceSummary(doc: PlanSrc, report: unknown): TraceSummary {
  const r = (report && typeof report === "object" ? report : {}) as Record<string, unknown>;
  const sc = (r.scale && typeof r.scale === "object" ? r.scale : {}) as Record<string, unknown>;
  const text = (x: unknown, n: number) => (typeof x === "string" ? x.replace(/[\u0000-\u001f]+/g, " ").trim().slice(0, n) : "");
  const warnings = Array.isArray(r.warnings) ? r.warnings.map((w) => text(w, 300)).filter(Boolean).slice(0, 10) : [];
  return {
    counts: { walls: doc.walls.length, doors: doc.doors.length, windows: doc.windows.length, rooms: doc.rooms.length },
    scale: text(sc.source, 60) || "unknown", pxPerM: doc.px_per_m, warnings,
    seconds: typeof r.seconds === "number" && Number.isFinite(r.seconds) ? Math.round(r.seconds * 10) / 10 : null,
    confidence: confidenceOf(r.confidence, text),
    photo: Boolean(r.photo && typeof r.photo === "object"),
    captured: capturedOf(r.captured, text),
  };
}

function capturedOf(c: unknown, text: (x: unknown, n: number) => string): TraceCaptured[] {
  if (!Array.isArray(c)) return [];
  const out: TraceCaptured[] = [];
  for (const x of c.slice(0, 40)) {
    if (!x || typeof x !== "object") continue;
    const o = x as Record<string, unknown>;
    const item = text(o.item, 60);
    const found = typeof o.found === "number" && Number.isFinite(o.found) ? Math.max(0, Math.round(o.found)) : 0;
    const status = o.status === "captured" || o.status === "unsure" ? o.status : "not found";
    if (item) out.push({ item, found, status, note: text(o.note, 80) });
  }
  return out;
}

function confidenceOf(c: unknown, text: (x: unknown, n: number) => string): TraceConfidence | null {
  if (!c || typeof c !== "object") return null;
  const o = c as Record<string, unknown>;
  if (typeof o.score !== "number" || !Number.isFinite(o.score)) return null;
  const score = Math.min(1, Math.max(0, Math.round(o.score * 100) / 100));
  const reasons = Array.isArray(o.reasons) ? o.reasons.map((w) => text(w, 200)).filter(Boolean).slice(0, 8) : [];
  return { score, level: text(o.level, 40) || "unknown", needsManual: o.needs_manual === true || score < 0.55, reasons };
}
