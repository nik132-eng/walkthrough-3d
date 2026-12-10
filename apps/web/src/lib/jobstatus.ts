/* What a build is doing, in plain words, for the project page and /admin. Pure (no server imports): used on both sides.
 * The worker sends its progress with each heartbeat ({percent, step, steps, label, etaSec, over}); the web app keeps it in
 * BuildJob.report.progress while a BUILD job runs (no schema change; a TRACE job's report is its summary, never touched). */

export type JobProgress = { percent: number; step: number; steps: number; label: string; etaSec: number | null; over: boolean; at: string };

/** A minute without a heartbeat is normal (one a minute at most is sent between steps); three is not. */
export const SILENT_SEC = 180;
export const RUNNING_STATES = ["BUILDING", "LIGHTING", "PACKING"];

const clean = (s: unknown, n: number) => (typeof s === "string" ? s.replace(/[\u0000-\u001f\u007f<>]+/g, " ").replace(/\s+/g, " ").trim().slice(0, n) : "");
const int = (x: unknown, lo: number, hi: number) => (typeof x === "number" && Number.isFinite(x) ? Math.min(hi, Math.max(lo, Math.round(x))) : null);

/** The worker's progress from a heartbeat body, checked and trimmed (worker input), stamped with the server time; null when absent or unusable. */
export function parseProgress(x: unknown, now = new Date()): JobProgress | null {
  if (!x || typeof x !== "object" || Array.isArray(x)) return null;
  const o = x as Record<string, unknown>;
  const percent = int(o.percent, 0, 99);          // 100 only when the job is really done, which the status says, not this
  const steps = int(o.steps, 1, 50);
  const step = int(o.step, 0, 50);
  if (percent === null || steps === null || step === null) return null;
  return { percent, step: Math.min(step, steps), steps, label: clean(o.label, 80), etaSec: int(o.etaSec, 0, 7 * 86400), over: o.over === true, at: now.toISOString() };
}

/** The progress stored in a job's report, if any (a BUILD job's report holds only this; anything else -> null). */
export function storedProgress(report: unknown): JobProgress | null {
  const p = report && typeof report === "object" ? (report as Record<string, unknown>).progress : null;
  if (!p || typeof p !== "object") return null;
  const o = p as JobProgress;
  return typeof o.percent === "number" && typeof o.at === "string" ? o : null;
}

export function fmtLeft(sec: number | null): string {
  if (sec === null) return "";
  if (sec < 60) return "under a minute left";
  if (sec < 3600) return `about ${Math.max(1, Math.round(sec / 60))} min left`;
  const h = Math.floor(sec / 3600), m = Math.round((sec % 3600) / 60);
  return `about ${h} h ${String(m).padStart(2, "0")} min left`;
}

export function fmtAgo(sec: number): string {
  sec = Math.max(0, Math.round(sec));
  if (sec < 60) return `${sec} s ago`;
  if (sec < 3600) return `${Math.round(sec / 60)} min ago`;
  return `${Math.floor(sec / 3600)} h ${Math.round((sec % 3600) / 60)} min ago`;
}

export type StatusInput = {
  status: string; kind?: string; message: string | null;
  progress: JobProgress | null;
  /** seconds since the worker was last heard (BuildJob.updatedAt: claim, status, heartbeat) */
  heardAgoSec: number;
  /** seconds since the progress was stored */
  progressAgoSec: number | null;
};

export type StatusView = { tone: "wait" | "run" | "stuck" | "ok" | "fail"; text: string; percent: number | null };

const STAGE: Record<string, string> = { BUILDING: "building the 3D model", LIGHTING: "lighting (baking light and shadow)", PACKING: "packing for phones" };

/** One line in plain words for a build (or auto-trace) job. */
export function statusView(j: StatusInput): StatusView {
  const trace = j.kind === "TRACE";
  switch (j.status) {
    case "QUEUED":
      return { tone: "wait", percent: null, text: `Waiting for your build machine (nothing is running yet; it starts when you run worker/start.sh)${j.message ? `. ${clean(j.message, 300)}` : ""}` };
    case "REVIEW":
      return { tone: "wait", percent: null, text: "Built; waiting for an admin to check it" };
    case "READY":
      return { tone: "ok", percent: 100, text: trace ? "Draft ready" : "Ready" };
    case "FAILED":
      return { tone: "fail", percent: null, text: `Failed${j.message ? `: ${j.message.split("\n--- log tail ---")[0].slice(0, 300)}` : ""}` };
  }
  if (!RUNNING_STATES.includes(j.status)) return { tone: "wait", percent: null, text: j.status };
  if (j.heardAgoSec > SILENT_SEC)
    return { tone: "stuck", percent: j.progress?.percent ?? null,
      text: `The build machine stopped answering (last heard ${fmtAgo(j.heardAgoSec)}). If it was closed or went to sleep, start it again with worker/start.sh; this build goes back to the queue by itself 3 h after it started.` };
  if (trace) return { tone: "run", percent: null, text: `Tracing your plan (usually under a minute) - updated ${fmtAgo(j.heardAgoSec)}` };
  const p = j.progress;
  if (!p) return { tone: "run", percent: null, text: `Building - ${STAGE[j.status] ?? j.status.toLowerCase()} - updated ${fmtAgo(j.heardAgoSec)}` };
  const parts = [`Building ${p.percent} %`, `step ${p.step}/${p.steps}${p.label ? ` ${p.label}` : ""}`];
  if (p.over) parts.push("taking longer than usual");
  if (p.etaSec !== null) parts.push(fmtLeft(p.etaSec));
  parts.push(`updated ${fmtAgo(Math.min(j.progressAgoSec ?? j.heardAgoSec, j.heardAgoSec))}`);
  return { tone: "run", percent: p.percent, text: parts.join(" - ") };
}

/** Server side: the status fields the pages need from a job row, with ages computed on the server clock (no client skew). */
export function jobLive(job: { status: string; kind: string; message: string | null; report: unknown; updatedAt: Date }, now = new Date()) {
  const running = RUNNING_STATES.includes(job.status);
  const progress = job.kind === "BUILD" && running ? storedProgress(job.report) : null;
  const heardAgoSec = Math.max(0, (now.getTime() - job.updatedAt.getTime()) / 1000);
  const progressAgoSec = progress ? Math.max(0, (now.getTime() - new Date(progress.at).getTime()) / 1000) : null;
  return { progress, heardAgoSec: Math.round(heardAgoSec), progressAgoSec: progressAgoSec === null ? null : Math.round(progressAgoSec) };
}

export function fmtBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} kB`;
  if (n < 1024 ** 3) return `${(n / 1024 / 1024).toFixed(1)} MB`;
  return `${(n / 1024 ** 3).toFixed(2)} GB`;
}
