"use client";

import { useState } from "react";

/** Pick the house/ folder (assets.json, house.glb, lm/, tex/ ...). One request per file, then commit. */
export default function UploadForm({ slugs }: { slugs: string[] }) {
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const slug = String(f.get("slug")), n = String(f.get("n"));
    const files = (f.getAll("files") as File[]).filter((x) => x.size > 0);
    if (!files.length) return setMsg("Choose the house folder first.");
    setBusy(true);
    try {
      for (const [i, file] of files.entries()) {
        const rel = file.webkitRelativePath.split("/").slice(1).join("/");   // drop the folder's own name
        setMsg(`Uploading ${i + 1} of ${files.length}: ${rel}`);
        const r = await fetch(`/api/admin/houses/${slug}/versions/${n}/files/${rel}`, { method: "PUT", body: file });
        if (!r.ok) throw new Error(`${rel}: ${r.status} ${await r.text()}`);
      }
      setMsg("Committing…");
      const c = await fetch(`/api/admin/houses/${slug}/versions/${n}/commit`, { method: "POST" });
      setMsg(c.ok ? `Version ${n} is live for ${slug}.` : `Commit failed: ${c.status} ${await c.text()}`);
    } catch (err) {
      setMsg(String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit}>
      <label>House<select name="slug">{slugs.map((s) => <option key={s}>{s}</option>)}</select></label>
      <label>New version number<input name="n" type="number" min={1} defaultValue={1} required /></label>
      <label>House folder<input name="files" type="file" multiple required {...({ webkitdirectory: "" } as object)} /></label>
      <button type="submit" disabled={busy}>Upload and publish</button>
      <p role="status" className="muted">{msg}</p>
    </form>
  );
}
