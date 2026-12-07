"use client";

import dynamic from "next/dynamic";
import { useCallback, useEffect, useState } from "react";
import { inferRoomType, ROOM_TYPES, type PlanSrc, type RoomType } from "@/lib/trace/model";
import type { Intake } from "@/lib/project";

const Preview3D = dynamic(() => import("@/app/(tool)/admin/trace/[houseId]/Preview3D"), { ssr: false, loading: () => <p className="muted">Loading 3D…</p> });

type Job = { id: string; version: number; status: string; message: string | null; attempts: number; updatedAt: string } | null;
type Props = {
  id: string; name: string; slug: string; version: number; frozen: boolean; activeVersion: number;
  hasImage: boolean; hasExterior: boolean; doc: PlanSrc | null; intake: Intake | null; viewers: string[];
};
const LABEL: Record<string, string> = {
  QUEUED: "Queued: waiting for a build machine", BUILDING: "Building the 3D model", LIGHTING: "Lighting (baking light and shadow)",
  PACKING: "Packing for phones", REVIEW: "Built; waiting for a final check", READY: "Ready", FAILED: "Failed",
};
const ACTIVE = ["QUEUED", "BUILDING", "LIGHTING", "PACKING", "REVIEW"];

export default function ProjectClient(p: Props) {
  const api = `/api/projects/${p.id}`;
  const traceApi = `/api/admin/trace/${p.id}/${p.version}`;
  const [msg, setMsg] = useState("");
  const [imgTick, setImgTick] = useState(p.hasImage ? 1 : 0);
  const [extTick, setExtTick] = useState(p.hasExterior ? 1 : 0);
  const [job, setJob] = useState<Job>(null);
  const [live, setLive] = useState(p.activeVersion);
  const [problems, setProblems] = useState<string[]>([]);
  const [preview, setPreview] = useState<"off" | "orbit" | "walk">("off");
  const [viewers, setViewers] = useState(p.viewers);
  const rooms = p.doc?.rooms ?? [];
  const [style, setStyle] = useState<Intake["style"]>(p.intake?.style ?? "warm");
  const [notes, setNotes] = useState(p.intake?.notes ?? "");
  const [types, setTypes] = useState<Record<string, RoomType>>(() =>
    Object.fromEntries(rooms.map((r) => [r.id, p.intake?.roomTypes?.[r.id] ?? inferRoomType(r)])));

  const poll = useCallback(async () => {
    const r = await fetch(`${api}/status`, { cache: "no-store" });
    if (!r.ok) return;
    const j = await r.json();
    setJob(j.job); setLive(j.activeVersion);
  }, [api]);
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
    const r = await fetch(`${api}/intake`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ levels: 1, style, roomTypes: types, ...(notes ? { notes } : {}) }) });
    const j = await r.json().catch(() => ({}));
    setMsg(r.ok ? "Details saved" : `Details: ${j.details?.join("; ") ?? j.error ?? r.status}`);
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

  const running = job && ACTIVE.includes(job.status);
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
      <p>Mark the walls, doors, windows and rooms on your plan, and set the scale. <span className="muted">{stats}</span></p>
      <p><a className="button" href={`/admin/trace/${p.id}?v=${p.version}`}>Open the trace editor</a></p>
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
            <select aria-label={`Type of ${r.name}`} value={types[r.id] ?? "other"} onChange={(e) => setTypes((t) => ({ ...t, [r.id]: e.target.value as RoomType }))}>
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
      <form onSubmit={(e) => invite(e)}>
        <label>Username to invite<input name="username" required maxLength={40} /></label>
        <button type="submit">Invite</button>
      </form>
      {viewers.length > 0 && (
        <ul>{viewers.map((v) => (
          <li key={v}>{v} <form style={{ display: "inline" }} onSubmit={(e) => invite(e, true, v)}><button className="quiet" type="submit">Remove</button></form></li>
        ))}</ul>
      )}
      <p className="muted">They sign up (or sign in) and open <code>/h/{p.slug}</code>.</p>
    </>
  );
}
