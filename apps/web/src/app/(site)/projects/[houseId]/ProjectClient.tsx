"use client";

import dynamic from "next/dynamic";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { inferRoomType, ROOM_TYPES, type PlanSrc, type RoomType } from "@/lib/trace/model";
import type { Intake, TraceSummary } from "@/lib/project";

const Preview3D = dynamic(() => import("@/app/(tool)/admin/trace/[houseId]/Preview3D"), { ssr: false, loading: () => <p className="muted">Loading 3D…</p> });

type Job = { id: string; version: number; status: string; message: string | null; attempts: number; updatedAt: string } | null;
type TraceJob = { id: string; version: number; status: string; message: string | null; updatedAt: string; summary: TraceSummary | null } | null;
type Props = {
  id: string; name: string; slug: string; version: number; frozen: boolean; activeVersion: number;
  hasImage: boolean; hasExterior: boolean; doc: PlanSrc | null; intake: Intake | null; viewers: string[];
  shareMode: "PRIVATE" | "OPEN";
};
const LABEL: Record<string, string> = {
  QUEUED: "Queued: waiting for a build machine", BUILDING: "Building the 3D model", LIGHTING: "Lighting (baking light and shadow)",
  PACKING: "Packing for phones", REVIEW: "Built; waiting for a final check", READY: "Ready", FAILED: "Failed",
};
const ACTIVE = ["QUEUED", "BUILDING", "LIGHTING", "PACKING", "REVIEW"];
const TRACE_LABEL: Record<string, string> = {
  QUEUED: "Queued: waiting for a machine", BUILDING: "Tracing your plan (usually under a minute)", READY: "Draft ready", FAILED: "Auto-trace failed",
};
const SCALE: Record<string, string> = {
  "room sizes": "from the room sizes written on the plan", "dimension line": "from a dimension line on the plan",
  "wall thickness": "guessed from the wall thickness (check it with the Scale tool)",
};

export default function ProjectClient(p: Props) {
  const api = `/api/projects/${p.id}`;
  const traceApi = `/api/admin/trace/${p.id}/${p.version}`;
  const [msg, setMsg] = useState("");
  const [imgTick, setImgTick] = useState(p.hasImage ? 1 : 0);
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
    if (lastTrace.current && key !== lastTrace.current && j.trace?.status === "READY") router.refresh();
    lastTrace.current = key;
  }, [api, router]);
  useEffect(() => {
    void poll();
    const t = setInterval(() => { if (document.visibilityState === "visible") void poll(); }, 5000);
    return () => clearInterval(t);
  }, [poll]);

  async function upload(url: string, file: File | undefined, done: () => void, what: string) {
    if (!file) return;
    setMsg(`Uploading ${what}…`);
    const r = await fetch(url, { method: "PUT", body: file, headers: { "Content-Type": file.type || "application/octet-stream" } });
    const j = await r.json().catch(() => ({}));
    if (r.ok) { done(); setMsg(`${what[0].toUpperCase()}${what.slice(1)} stored (${Math.round(j.bytes / 1024)} kB)`); }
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
    if (r.ok) { setMsg("Auto-trace queued"); void poll(); } else setMsg(`Auto-trace: ${j.error ?? r.status}`);
  }

  async function build() {
    setProblems([]);
    const r = await fetch(`${api}/build`, { method: "POST" });
    const j = await r.json().catch(() => ({}));
    if (r.ok) { setMsg("Build queued"); void poll(); }
    else { setMsg(`Build: ${j.error ?? r.status}`); setProblems(j.details ?? []); }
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

  async function changeShare(mode: "PRIVATE" | "OPEN") {
    if (mode === shareMode) return;
    const before = shareMode;
    setShareMode(mode);                                // show the choice at once; put it back if the server refuses
    const r = await fetch(`${api}/share`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ mode }) }).catch(() => null);
    const j = r ? await r.json().catch(() => ({})) : {};
    if (!r?.ok) { setShareMode(before); setMsg(`Share: ${j.error ?? r?.status ?? "network error"}; still ${before === "OPEN" ? "Open" : "Private"}`); return; }
    setShareMode(j.mode);
    setMsg(j.mode === "OPEN" ? "Open link: anyone with the link can view" : "Private link: only people you invited can view");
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
  const hasContent = Boolean(p.doc && (p.doc.walls.length || p.doc.doors.length || p.doc.windows.length || rooms.length || p.doc.editor?.scale));
  const ts = tjob?.summary;
  const stats = p.doc ? `${p.doc.walls.length} walls · ${p.doc.doors.length} doors · ${p.doc.windows.length} windows · ${rooms.length} rooms${p.doc.editor?.scale ? "" : " · scale not set"}` : "nothing traced yet";

  return (
    <>
      <h1>{p.name}</h1>
      <p><a href="/projects">All projects</a> · <span className="muted">version {p.version}{p.frozen ? " (published)" : ""}</span></p>
      <p className="muted" role="status" data-testid="msg">{msg}</p>

      <h2>1. Floor plan</h2>
      <label>Plan image (PNG, JPEG or WebP, up to 4 MB)
        <input type="file" accept="image/png,image/jpeg,image/webp" disabled={p.frozen}
          onChange={(e) => upload(`${traceApi}/image`, e.target.files?.[0], () => setImgTick((t) => t + 1), "plan image")} />
      </label>
      {imgTick > 0 && <img className="thumb" alt="Floor plan" src={`${traceApi}/image?t=${imgTick}`} />}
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
      {imgTick === 0 && !p.frozen && <p className="muted">Upload the plan image first to use Auto-trace. It works best on clear CAD-style plans.</p>}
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
      <p data-testid="job-status">
        {job ? <>Build v{job.version}: <strong>{LABEL[job.status] ?? job.status}</strong>{job.message ? <span className="muted"> · {job.message}</span> : null}</> : "Not built yet."}
      </p>
      {live > 0 && <p><a className="button" href={`/h/${p.slug}`}>Open the walkthrough (v{live})</a></p>}

      <h2>5. Share</h2>
      <fieldset className="share" data-testid="share-mode">
        <legend>Who can open the walkthrough link</legend>
        <label><input type="radio" name="share" value="PRIVATE" checked={shareMode === "PRIVATE"} onChange={() => changeShare("PRIVATE")} />
          {" "}<strong>Private link</strong> <span className="muted">Only people you invite below, after they sign in.</span></label>
        <label><input type="radio" name="share" value="OPEN" checked={shareMode === "OPEN"} onChange={() => changeShare("OPEN")} />
          {" "}<strong>Open link</strong> <span className="muted">Anyone who has the link can view it. No sign-in, no invite needed.</span></label>
      </fieldset>
      {shareMode === "OPEN" && <p className="err" data-testid="share-warning">Anyone with this link can see inside your home. Switch to Private to stop sharing.</p>}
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
    </>
  );
}
