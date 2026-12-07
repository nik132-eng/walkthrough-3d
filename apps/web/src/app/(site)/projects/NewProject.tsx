"use client";

import { useState } from "react";

export default function NewProject() {
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true); setErr("");
    const name = String(new FormData(e.currentTarget).get("name") ?? "");
    const r = await fetch("/api/projects", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name }) });
    const j = await r.json().catch(() => ({}));
    if (r.ok) window.location.href = `/projects/${j.id}`;
    else { setErr(j.error ?? `Error ${r.status}`); setBusy(false); }
  }
  return (
    <form onSubmit={submit}>
      <label>Project name<input name="name" required maxLength={80} placeholder="Our new home" /></label>
      <button type="submit" disabled={busy}>Create project</button>
      {err && <p className="err" role="alert">{err}</p>}
    </form>
  );
}
