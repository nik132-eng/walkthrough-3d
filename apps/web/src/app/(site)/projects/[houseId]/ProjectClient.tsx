"use client";

import dynamic from "next/dynamic";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { inferRoomType, ROOM_TYPES, type PlanSrc, type RoomType } from "@/lib/trace/model";
import type { Intake, TraceSummary } from "@/lib/project";
import { fmtBytes, statusView, type JobProgress } from "@/lib/jobstatus";

const Preview3D = dynamic(() => import("@/app/(tool)/admin/trace/[houseId]/Preview3D"), { ssr: false, loading: () => <p className="muted">Loading 3D…</p> });

type Job = { id: string; version: number; status: string; message: string | null; attempts: number; updatedAt: string;
  progress: JobProgress | null; heardAgoSec: number; progressAgoSec: number | null } | null;
type TraceJob = { id: string; version: number; status: string; message: string | null; updatedAt: string; summary: TraceSummary | null } | null;
type Props = {
  id: string; name: string; slug: string; version: number; frozen: boolean; activeVersion: number;
  hasImage: boolean; imageShown: boolean; hasExterior: boolean; doc: PlanSrc | null; intake: Intake | null; viewers: string[];
  shareMode: Mode; shareUsername: string | null;
  /** bytes stored for this project (all versions, plan images, photo) and the built versions besides the live one */
  storageBytes: number | null; oldBuilds: number;
};
type Mode = "PRIVATE" | "OPEN" | "CREDENTIALS";
const MODE_TEXT: Record<Mode, string> = {
  PRIVATE: "Private link: only people you invited can view",
  OPEN: "Open link: anyone with the link can view",
  CREDENTIALS: "Link with username and password",
};
const ACTIVE = ["QUEUED", "BUILDING", "LIGHTING", "PACKING", "REVIEW"];
const TRACE_LABEL: Record<string, string> = {
  QUEUED: "Queued: waiting for a machine", BUILDING: "Tracing your plan (usually under a minute)", READY: "Draft ready", FAILED: "Auto-trace failed",
};
const SCALE: Record<string, string> = {
  "room sizes": "from the room sizes written on the plan", "dimension line": "from a dimension line on the plan",
  "wall thickness": "guessed from the wall thickness (check it with the Scale tool)",
  dxf: "exact, from the units of the DXF drawing", given: "as you set it",
};

export default function ProjectClient(p: Props) {
  const api = `/api/projects/${p.id}`;
  const traceApi = `/api/admin/trace/${p.id}/${p.version}`;
  const [msg, setMsg] = useState("");
  const [imgTick, setImgTick] = useState(p.hasImage ? 1 : 0);
  const [planFile, setPlanFile] = useState<string | null>(p.hasImage && !p.imageShown ? "drawing" : null);   // a PDF/DXF not drawn yet
  const [extTick, setExtTick] = useState(p.hasExterior ? 1 : 0);
  const router = useRouter();
  const [job, setJob] = useState<Job>(null);
  const [tjob, setTjob] = useState<TraceJob>(null);
  const lastTrace = useRef<string | null>(null);
  const [live, setLive] = useState(p.activeVersion);
  const [problems, setProblems] = useState<string[]>([]);
  const [preview, setPreview] = useState<"off" | "orbit" | "walk">("off");
  const [viewers, setViewers] = useState(p.viewers);
  const [shareMode, setShareMode] = useState(p.shareMode);
  const [origin, setOrigin] = useState("");          // set after mount: the server does not know the public origin
  const [copied, setCopied] = useState(false);
  const [shareUser, setShareUser] = useState(p.shareUsername ?? "");
  const [justSet, setJustSet] = useState<{ username: string; password: string } | null>(null);
  const [credsOpen, setCredsOpen] = useState(false);     // the "turn on" form when choosing the password mode
  const [msgCopied, setMsgCopied] = useState(false);
  const linkRef = useRef<HTMLInputElement>(null);
  useEffect(() => setOrigin(window.location.origin), []);
  const rooms = p.doc?.rooms ?? [];
  const [style, setStyle] = useState<Intake["style"]>(p.intake?.style ?? "warm");
  const [notes, setNotes] = useState(p.intake?.notes ?? "");
  const [types, setTypes] = useState<Record<string, RoomType>>(() =>
    Object.fromEntries(rooms.map((r) => [r.id, p.intake?.roomTypes?.[r.id] ?? inferRoomType(r)])));

  const poll = useCallback(async () => {
    const r = await fetch(`${api}/status`, { cache: "no-store" });
    if (!r.ok) return;
    const j = await r.json();
    setJob(j.job); setLive(j.activeVersion); setTjob(j.trace ?? null);
    // an auto-trace finished while this page was open: reload the server data (trace counts, rooms in step 3)
    const key = j.trace ? `${j.trace.id}:${j.trace.status}` : null;
    if (lastTrace.current && key !== lastTrace.current && j.trace?.status === "READY") {
      router.refresh();
      if (j.trace.summary?.workImage) { setPlanFile(null); setImgTick((t) => t + 1); }   // the drawn PDF/DXF or straightened photo
    }
    lastTrace.current = key;
    return Boolean((j.job && ACTIVE.includes(j.job.status)) || (j.trace && ["QUEUED", "BUILDING"].includes(j.trace.status)));
  }, [api, router]);
  // every 5 s while something is queued or running (as the last answer said), every 30 s otherwise (fewer requests on
  // a free host); a build or auto-trace started from this page polls at once (build(), autoTrace())
  const busy = useRef(true);
  const soon = useRef<() => void>(() => {});
  useEffect(() => {
    let t: ReturnType<typeof setTimeout>;
    let stop = false;
    const tick = async () => {
      clearTimeout(t);
      if (document.visibilityState === "visible") busy.current = (await poll().catch(() => busy.current)) ?? busy.current;
      clearTimeout(t);
      if (!stop) t = setTimeout(tick, busy.current ? 5000 : 30000);
    };
    // a job queued from this page: poll now and go back to every 5 s (a 30 s wait may be pending)
    soon.current = () => { busy.current = true; clearTimeout(t); t = setTimeout(tick, 0); };
    void tick();
    return () => { stop = true; clearTimeout(t); };
  }, [poll]);

  async function upload(url: string, file: File | undefined, done: (j: { kind?: string; shown?: boolean }) => void, what: string) {
    if (!file) return;
    setMsg(`Uploading ${what}…`);
    const r = await fetch(url, { method: "PUT", body: file, headers: { "Content-Type": file.type || "application/octet-stream" } });
    const j = await r.json().catch(() => ({}));
    if (r.ok) { done(j); setMsg(`${what[0].toUpperCase()}${what.slice(1)} stored (${Math.round(j.bytes / 1024)} kB)`); }
    else setMsg(`${what}: ${j.error ?? r.status}`);
  }

  async function saveIntake(e: React.FormEvent) {
    e.preventDefault();
    const r = await fetch(`${api}/intake`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ levels: 1, style, roomTypes: Object.fromEntries(rooms.map((r) => [r.id, types[r.id] ?? inferRoomType(r)])), ...(notes ? { notes } : {}) }) });
    const j = await r.json().catch(() => ({}));
    setMsg(r.ok ? "Details saved" : `Details: ${j.details?.join("; ") ?? j.error ?? r.status}`);
  }

  async function autoTrace() {
    const replace = hasContent;
    if (replace && !window.confirm("Replace your current trace with an automatic draft? Your walls, doors, windows and rooms will be overwritten.")) return;
    const r = await fetch(`${api}/autotrace`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ replace }) });
    const j = await r.json().catch(() => ({}));
    if (r.ok) { setMsg("Auto-trace queued"); soon.current(); } else setMsg(`Auto-trace: ${j.error ?? r.status}`);
  }

  async function build() {
    setProblems([]);
    const r = await fetch(`${api}/build`, { method: "POST" });
    const j = await r.json().catch(() => ({}));
    if (r.ok) { setMsg("Build queued"); soon.current(); }
    else { setMsg(`Build: ${j.error ?? r.status}`); setProblems(j.details ?? []); }
  }

  const [pruning, setPruning] = useState(false);
  const [confirmName, setConfirmName] = useState("");
  async function pruneBuilds() {
    if (!window.confirm("Delete every old build of this project and keep only the live version? Older versions cannot be opened again.")) return;
    setPruning(true);
    const r = await fetch(`${api}/prune`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ confirm: true }) }).catch(() => null);
    const j = r ? await r.json().catch(() => ({})) : {};
    setPruning(false);
    if (!r?.ok) { setMsg(`Delete old builds: ${j.error ?? r?.status ?? "network error"}`); return; }
    setMsg(j.removed?.length ? `Deleted old builds v${j.removed.join(", v")}: ${fmtBytes(j.bytes)} freed` : "No old builds to delete");
    router.refresh();
  }

  async function deleteProject(e: React.FormEvent) {
    e.preventDefault();
    const r = await fetch(api, { method: "DELETE", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ confirmName }) }).catch(() => null);
    const j = r ? await r.json().catch(() => ({})) : {};
    if (!r?.ok) { setMsg(`Delete: ${j.error ?? r?.status ?? "network error"}`); return; }
    window.location.assign(`/projects?deleted=${encodeURIComponent(p.name)}`);
  }

  async function newVersion() {
    const r = await fetch(`${api}/version`, { method: "POST" });
    const j = await r.json().catch(() => ({}));
    if (r.ok) window.location.reload(); else setMsg(j.error ?? String(r.status));
  }

  async function invite(e: React.FormEvent<HTMLFormElement>, remove = false, who = "") {
    e.preventDefault();
    const form = e.currentTarget;
    const username = who || String(new FormData(form).get("username") ?? "").trim().toLowerCase();
    const r = await fetch(`${api}/invite`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ username, remove }) });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) { setMsg(`Share: ${j.error ?? r.status}`); return; }
    setViewers((v) => (remove ? v.filter((x) => x !== username) : [...new Set([...v, username])]));
    setMsg(remove ? `${username} removed` : `${username} can open the walkthrough`);
    if (!remove) form.reset();
  }

  async function changeShare(mode: Mode) {
    if (mode === "CREDENTIALS") { if (shareMode !== mode) setCredsOpen(true); return; }   // needs a username (and gets a password) first
    setCredsOpen(false);
    if (mode === shareMode) return;
    const before = shareMode;
    setShareMode(mode);                                // show the choice at once; put it back if the server refuses
    const r = await fetch(`${api}/share`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ mode }) }).catch(() => null);
    const j = r ? await r.json().catch(() => ({})) : {};
    if (!r?.ok) { setShareMode(before); setMsg(`Share: ${j.error ?? r?.status ?? "network error"}; still ${MODE_TEXT[before]}`); return; }
    setShareMode(j.mode);
    setJustSet(null);
    setShareUser("");
    setMsg(MODE_TEXT[j.mode as Mode]);
  }

  /** Turn on the password mode, or set a new password in it (signs out everyone who opened it with the old one). */
  async function setCredentials(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const f = new FormData(form);
    const body = { mode: "CREDENTIALS", username: String(f.get("shareUsername") ?? "").trim(), password: String(f.get("sharePassword") ?? "") };
    const r = await fetch(`${api}/share`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }).catch(() => null);
    const j = r ? await r.json().catch(() => ({})) : {};
    if (!r?.ok) { setMsg(`Share: ${j.error ?? r?.status ?? "network error"}`); return; }
    const wasOn = shareMode === "CREDENTIALS";
    setShareMode("CREDENTIALS"); setCredsOpen(false); setShareUser(j.username); setJustSet({ username: j.username, password: j.password });
    setMsg(wasOn ? "New password set: the old one no longer opens the link" : "Link with username and password is on");
    form.reset();
  }

  async function copyText(text: string, done: () => void) {
    try { await navigator.clipboard.writeText(text); done(); return true; } catch { return false; }
  }

  async function copyMessage() {
    const link = linkRef.current?.value ?? `${origin}/h/${p.slug}`;
    const lines = [`3D walkthrough of ${p.name}: ${link}`, `Username: ${justSet?.username ?? shareUser}`];
    if (justSet) lines.push(`Password: ${justSet.password}`);
    const ok = await copyText(lines.join("\n"), () => { setMsgCopied(true); setTimeout(() => setMsgCopied(false), 2000); });
    if (!ok) setMsg("Copy failed: select the text and copy it by hand");
  }

  async function copyLink() {
    const text = linkRef.current?.value ?? "";
    let ok = false;
    try { await navigator.clipboard.writeText(text); ok = true; } catch { /* no clipboard API (http, old browser): fall back */ }
    if (!ok && linkRef.current) {
      linkRef.current.focus();
      linkRef.current.select();
      try { ok = document.execCommand("copy"); } catch { ok = false; }
    }
    if (ok) { setCopied(true); setTimeout(() => setCopied(false), 2000); }
    else { linkRef.current?.select(); setMsg("Press and hold the link to copy it"); }
  }

  const tracing = Boolean(tjob && ["QUEUED", "BUILDING"].includes(tjob.status));
  const running = Boolean(job && ACTIVE.includes(job.status)) || tracing;
  const view = job ? statusView({ status: job.status, kind: "BUILD", message: job.message, progress: job.progress ?? null, heardAgoSec: job.heardAgoSec ?? 0, progressAgoSec: job.progressAgoSec ?? null }) : null;
  const hasContent = Boolean(p.doc && (p.doc.walls.length || p.doc.doors.length || p.doc.windows.length || rooms.length || p.doc.editor?.scale));
  const ts = tjob?.summary;
  const stats = p.doc ? `${p.doc.walls.length} walls · ${p.doc.doors.length} doors · ${p.doc.windows.length} windows · ${rooms.length} rooms${p.doc.editor?.scale ? "" : " · scale not set"}` : "nothing traced yet";

  return (
    <>
      <h1>{p.name}</h1>
      <p><a href="/projects">All projects</a> · <span className="muted">version {p.version}{p.frozen ? " (published)" : ""}</span></p>
      <p className="muted" role="status" data-testid="msg">{msg}</p>

      <h2>1. Floor plan</h2>
      <label>Plan image or CAD file: a DXF or PDF export, a scan or a photo (PNG, JPEG, WebP), up to 4 MB
        <input type="file" accept="image/png,image/jpeg,image/webp,application/pdf,.pdf,.dxf" disabled={p.frozen}
          onChange={(e) => upload(`${traceApi}/image`, e.target.files?.[0], (j) => { setPlanFile(j.shown === false ? (j.kind ?? "drawing").toUpperCase() : null); setImgTick((t) => t + 1); }, "plan image")} />
      </label>
      {imgTick > 0 && !planFile && <img className="thumb" alt="Floor plan" src={`${traceApi}/image?t=${imgTick}`} />}
      {imgTick > 0 && planFile && <p className="muted" data-testid="plan-file">Your {planFile === "drawing" ? "PDF or DXF" : planFile} is stored. Press Auto-trace:
        it reads the drawing (a DXF at its exact scale) and the editor then shows it as an image.</p>}
      <label>Exterior photo (optional)
        <input type="file" accept="image/png,image/jpeg,image/webp"
          onChange={(e) => upload(`${api}/exterior`, e.target.files?.[0], () => setExtTick((t) => t + 1), "exterior photo")} />
      </label>
      {extTick > 0 && <img className="thumb" alt="Exterior" src={`${api}/exterior?t=${extTick}`} />}

      <h2>2. Trace</h2>
      <p>Mark the walls, doors, windows and rooms on your plan, and set the scale: by hand in the trace editor, or let
        Auto-trace draw a first draft from your plan image. A draft is never finished: check the scale, every door and the
        rooms in the editor before you build. <span className="muted">{stats}</span></p>
      <p>
        <button type="button" onClick={autoTrace} disabled={p.frozen || imgTick === 0 || running}>Auto-trace my plan</button>{" "}
        <a className="button" href={`/admin/trace/${p.id}?v=${p.version}`}>Open the trace editor</a>
      </p>
      {imgTick === 0 && !p.frozen && <p className="muted">Upload the plan first to use Auto-trace. It works best on a DXF or PDF straight from CAD, then on clear scans; photos are straightened first.</p>}
      {tjob && tjob.version === p.version && (
        <div data-testid="trace-status">
          <p>Auto-trace: <strong>{TRACE_LABEL[tjob.status] ?? tjob.status}</strong>
            {tjob.status === "FAILED" && tjob.message ? <span className="muted"> · {tjob.message.split("\n--- log tail ---")[0].slice(0, 300)}</span> : null}</p>
          {tjob.status === "READY" && ts && (
            <>
              <p data-testid="trace-counts">Found {ts.counts.walls} walls, {ts.counts.doors} doors, {ts.counts.windows} windows and {ts.counts.rooms} rooms.
                {" "}Scale {SCALE[ts.scale] ?? ts.scale}.</p>
              {ts.confidence && (
                <p data-testid="trace-confidence" className={ts.confidence.needsManual ? "err" : undefined}>
                  Confidence {Math.round(ts.confidence.score * 100)} %{ts.photo ? " (from a photo)" : ""}:{" "}
                  {ts.confidence.needsManual
                    ? "low. Review carefully, or trace this plan by hand in the editor; a flat scan or a sharper, straighter photo may work better."
                    : ts.confidence.score >= 0.75 ? "a usable draft. Still check it in the editor." : "review carefully in the editor."}
                  {ts.confidence.reasons.length > 0 && <span className="muted"> ({ts.confidence.reasons.join("; ")})</span>}
                </p>
              )}
              {ts.captured && ts.captured.length > 0 && (
                <details data-testid="trace-captured" open>
                  <summary>Captured from your drawing: {ts.captured.filter((c) => c.status === "captured").length} of {ts.captured.length} kinds
                    {ts.captured.some((c) => c.status !== "captured") ? `; not found: ${ts.captured.filter((c) => c.status !== "captured").length}` : ""}</summary>
                  <ul className="captured">
                    {ts.captured.map((c) => (
                      <li key={c.item} className={c.status === "captured" ? undefined : "muted"}>
                        {c.status === "captured" ? "\u2713" : c.status === "unsure" ? "?" : "\u2717"} {c.item}
                        {c.status === "captured" ? `: ${c.found}` : c.status === "unsure" ? ": seen but unsure (not drawn in 3D)" : ": not found"}
                        {c.note ? <span className="muted"> ({c.note})</span> : null}
                      </li>
                    ))}
                  </ul>
                  <p className="muted">Not found means not drawn, or missed: check the drawing and add what is missing in the editor.</p>
                </details>
              )}
              {ts.warnings.length > 0 && <ul className="err">{ts.warnings.map((w) => <li key={w}>{w}</li>)}</ul>}
              <p><a className="button" href={`/admin/trace/${p.id}?v=${p.version}`}>Review and fix in the editor</a></p>
              <p className="muted">Usually missed or wrong: thin or single-line walls, doors without a drawn swing, furniture read as walls,
                rooms split in the wrong place. Fix them in the editor, then save.</p>
            </>
          )}
        </div>
      )}
      {p.doc && p.doc.walls.length > 0 && (
        <p>
          <button type="button" className="quiet" onClick={() => setPreview(preview === "orbit" ? "off" : "orbit")}>{preview === "orbit" ? "Hide 3D" : "Quick 3D preview"}</button>{" "}
          <button type="button" className="quiet" onClick={() => setPreview(preview === "walk" ? "off" : "walk")}>{preview === "walk" ? "Stop walking" : "Walk inside"}</button>
        </p>
      )}
      {preview !== "off" && p.doc && <Preview3D key={preview} doc={p.doc} walk={preview === "walk"} />}

      <h2>3. Details</h2>
      <form onSubmit={saveIntake} className="intake">
        <label>Style<select value={style} onChange={(e) => setStyle(e.target.value as Intake["style"])}>
          <option value="warm">Warm</option><option value="cool">Cool</option><option value="natural">Natural</option>
        </select></label>
        <label>Floors<select value="1" disabled><option value="1">1 (more floors later)</option></select></label>
        {rooms.length === 0 && <p className="muted">Name rooms in the trace editor to set what each one is.</p>}
        {rooms.map((r) => (
          <label key={r.id}>{r.name}
            <select aria-label={`Type of ${r.name}`} value={types[r.id] ?? inferRoomType(r)} onChange={(e) => setTypes((t) => ({ ...t, [r.id]: e.target.value as RoomType }))}>
              {ROOM_TYPES.map((t) => <option key={t} value={t}>{t}</option>)}
            </select>
          </label>
        ))}
        <label className="wide">Notes (optional)<textarea value={notes} maxLength={1000} onChange={(e) => setNotes(e.target.value)} /></label>
        <button type="submit">Save details</button>
      </form>

      <h2>4. Build</h2>
      {p.frozen ? (
        <p>Version {p.version} is published. To change the plan, <button type="button" className="quiet" onClick={newVersion}>start version {p.version + 1}</button></p>
      ) : (
        <p><button type="button" onClick={build} disabled={Boolean(running)}>Build my walkthrough</button></p>
      )}
      {problems.length > 0 && <ul className="err">{problems.map((x) => <li key={x}>{x}</li>)}</ul>}
      <div data-testid="job-status" data-tone={view?.tone ?? "none"} aria-live="polite">
        {job && view ? (
          <>
            <p className={view.tone === "stuck" || view.tone === "fail" ? "err" : undefined}>Build v{job.version}: <strong>{view.text}</strong></p>
            {view.percent !== null && view.tone !== "ok" && <progress max={100} value={view.percent} aria-label="Build progress">{view.percent} %</progress>}
          </>
        ) : <p>Not built yet.</p>}
      </div>
      {live > 0 && <p><a className="button" href={`/h/${p.slug}`}>Open the walkthrough (v{live})</a></p>}

      <h2>5. Share</h2>
      <fieldset className="share" data-testid="share-mode">
        <legend>Who can open the walkthrough link</legend>
        <label><input type="radio" name="share" value="PRIVATE" checked={!credsOpen && shareMode === "PRIVATE"} onChange={() => changeShare("PRIVATE")} />
          {" "}<strong>Private link</strong> <span className="muted">Only people you invite below, after they sign in.</span></label>
        <label><input type="radio" name="share" value="OPEN" checked={!credsOpen && shareMode === "OPEN"} onChange={() => changeShare("OPEN")} />
          {" "}<strong>Open link</strong> <span className="muted">Anyone who has the link can view it. No sign-in, no invite needed.</span></label>
        <label><input type="radio" name="share" value="CREDENTIALS" checked={shareMode === "CREDENTIALS" || credsOpen} onChange={() => changeShare("CREDENTIALS")} />
          {" "}<strong>Link with username and password</strong> <span className="muted">The link asks for a username and password you choose here. No account needed.</span></label>
      </fieldset>
      {shareMode === "OPEN" && <p className="err" data-testid="share-warning">Anyone with this link can see inside your home. Switch to Private to stop sharing.</p>}
      {(credsOpen || shareMode === "CREDENTIALS") && (
        <form onSubmit={setCredentials} data-testid="share-credentials">
          <label>Username for the link<input name="shareUsername" defaultValue={shareUser || "guest"} required pattern="[A-Za-z0-9._\-]{3,40}" autoCapitalize="none" /></label>
          <label>Password (optional, 8+; empty = make one)<input name="sharePassword" type="text" minLength={8} maxLength={200} autoComplete="new-password" /></label>
          <button type="submit">{shareMode === "CREDENTIALS" ? "Set a new password" : "Turn on"}</button>
          {credsOpen && shareMode !== "CREDENTIALS" && <button type="button" className="quiet" onClick={() => setCredsOpen(false)}>Cancel</button>}
        </form>
      )}
      {shareMode === "CREDENTIALS" && (
        <div data-testid="share-creds-info">
          <p>Username: <strong data-testid="share-username">{shareUser}</strong>
            {justSet ? <> · Password: <strong data-testid="share-password">{justSet.password}</strong> <span className="muted">(shown only now)</span></>
              : <span className="muted"> · Password hidden. Set a new one to see and send it (the old one then stops working).</span>}</p>
          {live > 0 && <p><button type="button" onClick={copyMessage}>{msgCopied ? "Copied" : "Copy credentials message"}</button></p>}
        </div>
      )}
      {live > 0 ? (
        <p className="share-link">
          <label>Walkthrough link<input ref={linkRef} readOnly data-testid="share-link" value={origin ? `${origin}/h/${p.slug}` : `/h/${p.slug}`}
            onFocus={(e) => e.currentTarget.select()} /></label>
          <button type="button" onClick={copyLink}>{copied ? "Copied" : "Copy link"}</button>
        </p>
      ) : (
        <p className="muted" data-testid="share-link-none">Not built yet: the link appears here once your first build is ready.</p>
      )}

      <h3>Invite specific people (optional)</h3>
      <p className="muted">Only matters for a Private link. Invited people sign up (or sign in) and open the link.
        {shareMode === "OPEN" ? " While the link is Open, anyone can view without an invite." : ""}</p>
      <form onSubmit={(e) => invite(e)}>
        <label>Username to invite<input name="username" required maxLength={40} /></label>
        <button type="submit">Invite</button>
      </form>
      {viewers.length > 0 && (
        <ul>{viewers.map((v) => (
          <li key={v}>{v} <form style={{ display: "inline" }} onSubmit={(e) => invite(e, true, v)}><button className="quiet" type="submit">Remove</button></form></li>
        ))}</ul>
      )}

      <h2>6. Storage and deleting</h2>
      <p data-testid="storage">Stored for this project: <strong>{p.storageBytes === null ? "unknown" : fmtBytes(p.storageBytes)}</strong>
        {" "}<span className="muted">(built versions, plan images and the photo{p.oldBuilds > 0 ? `; ${p.oldBuilds} older build${p.oldBuilds > 1 ? "s" : ""} besides the live one` : ""})</span></p>
      <p><button type="button" className="quiet" onClick={pruneBuilds} disabled={pruning}>Delete old builds</button>{" "}
        <span className="muted">Keeps only the live version (and the one you are working on). Older versions cannot be opened again.</span></p>
      <details className="danger" data-testid="delete-project">
        <summary>Delete this project</summary>
        <form onSubmit={deleteProject}>
          <p>This deletes {p.name} for good: its plan, trace, every build, the walkthrough link and all stored files.
            {running ? " The build or auto-trace in progress is cancelled." : ""} It cannot be undone.</p>
          <label>Type the project name to confirm<input name="confirmName" autoComplete="off" value={confirmName} onChange={(e) => setConfirmName(e.target.value)} /></label>
          <button type="submit" className="danger" disabled={confirmName.trim() !== p.name.trim()}>Delete project for good</button>
        </form>
      </details>
    </>
  );
}
