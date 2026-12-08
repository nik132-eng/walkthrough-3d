"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

type User = { id: string; username: string; role: string };
type Shown = { username: string; password: string; what: string } | null;

const post = async (url: string, body: unknown) => {
  const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }).catch(() => null);
  const j = r ? await r.json().catch(() => ({})) : {};
  return { ok: Boolean(r?.ok), j, status: r?.status ?? 0 };
};

/** /admin: client accounts (password shown once), password reset, and a project made for a client. */
export default function ClientsPanel({ users }: { users: User[] }) {
  const [list, setList] = useState(users);
  const [shown, setShown] = useState<Shown>(null);
  const [msg, setMsg] = useState("");
  const [copied, setCopied] = useState(false);
  const router = useRouter();          // the server-rendered parts of /admin (Give access) list users too

  async function createUser(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const f = new FormData(form);
    const { ok, j } = await post("/api/admin/users", { username: String(f.get("username") ?? ""), password: String(f.get("password") ?? ""), role: f.get("role") });
    if (!ok) { setMsg(`New account: ${j.error ?? "failed"}`); return; }
    setList((l) => [...l, { id: j.id, username: j.username, role: j.role }].sort((a, b) => a.username.localeCompare(b.username)));
    setShown({ username: j.username, password: j.password, what: "New account" });
    setMsg("");
    form.reset();
    router.refresh();
  }

  async function reset(u: User) {
    if (!window.confirm(`Give ${u.username} a new password? The old one stops working and they are signed out.`)) return;
    const { ok, j } = await post(`/api/admin/users/${u.id}/password`, {});
    if (!ok) { setMsg(`Reset: ${j.error ?? "failed"}`); return; }
    setShown({ username: j.username, password: j.password, what: "New password" });
    setMsg("");
  }

  async function newProject(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const { ok, j } = await post("/api/admin/projects", { name: String(f.get("name") ?? ""), clientId: String(f.get("clientId") ?? ""), clientCanEdit: f.get("clientCanEdit") === "on" });
    if (ok) window.location.href = `/projects/${j.id}`;
    else setMsg(`New project: ${j.error ?? "failed"}`);
  }

  async function copy() {
    if (!shown) return;
    const text = `Sign in at ${window.location.origin}/login\nUsername: ${shown.username}\nPassword: ${shown.password}`;
    try { await navigator.clipboard.writeText(text); setCopied(true); setTimeout(() => setCopied(false), 2000); }
    catch { setMsg("Copy failed: select the text and copy it by hand"); }
  }

  return (
    <>
      <h2>New project for a client</h2>
      <p className="muted">The client sends you the plan photos; you make the project here, upload them on its page, trace, build on your
        own machine (worker), then share a link.</p>
      <form onSubmit={newProject} data-testid="new-client-project">
        <label>Project name<input name="name" required maxLength={80} placeholder="Sharma house" /></label>
        <label>Client (optional)<select name="clientId" defaultValue="">
          <option value="">No account: I share it by link</option>
          {list.filter((u) => u.role !== "ADMIN").map((u) => <option key={u.id} value={u.id}>{u.username}</option>)}
        </select></label>
        <label style={{ display: "flex", gap: ".4rem", alignItems: "center" }}><input type="checkbox" name="clientCanEdit" /> Client may also edit and share it</label>
        <button type="submit">Create project</button>
      </form>

      <h2>Client accounts</h2>
      <p className="muted">Only needed for a client who should sign in (a Private link, or editing). Leave the password empty to generate one;
        it is shown once.</p>
      <form onSubmit={createUser} data-testid="new-account">
        <label>Username<input name="username" required pattern="[A-Za-z0-9._\-]{3,40}" autoComplete="off" /></label>
        <label>Password (optional, 10+)<input name="password" type="text" minLength={10} autoComplete="new-password" /></label>
        <label>Role<select name="role"><option value="VIEWER">Client</option><option value="ADMIN">Admin</option></select></label>
        <button type="submit">Create account</button>
      </form>
      {shown && (
        <div className="shown" data-testid="shown-password" role="status">
          <p><strong>{shown.what} for {shown.username}</strong>: password <code data-testid="the-password">{shown.password}</code></p>
          <p className="muted">Shown only now. Send it to the client, then close this.</p>
          <p><button type="button" onClick={copy}>{copied ? "Copied" : "Copy sign-in message"}</button>{" "}
            <button type="button" className="quiet" onClick={() => setShown(null)}>Close</button></p>
        </div>
      )}
      {msg && <p className="err" role="alert">{msg}</p>}
      <table data-testid="accounts">
        <thead><tr><th>Account</th><th></th></tr></thead>
        <tbody>
          {list.map((u) => (
            <tr key={u.id}><td>{u.username} <span className="muted">{u.role === "ADMIN" ? "admin" : "client"}</span></td>
              <td><button type="button" className="quiet" onClick={() => reset(u)}>Reset password for {u.username}</button></td></tr>
          ))}
        </tbody>
      </table>
    </>
  );
}
