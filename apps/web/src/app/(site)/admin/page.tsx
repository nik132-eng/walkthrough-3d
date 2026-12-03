import { requireAdmin } from "@/lib/auth";
import { db } from "@/lib/db";
import { activateVersion, createHouse, createUser, grantAccess, revokeAccess } from "./actions";
import UploadForm from "./UploadForm";

export const dynamic = "force-dynamic";

export default async function Admin() {
  await requireAdmin();
  const [houses, users] = await Promise.all([
    db.house.findMany({ orderBy: { slug: "asc" }, include: { versions: { where: { committedAt: { not: null } }, orderBy: { n: "asc" } }, access: { include: { user: true } } } }),
    db.user.findMany({ orderBy: { username: "asc" } }),
  ]);
  return (
    <>
      <h1>Admin</h1><p><a href="/">Back</a></p>
      <h2>Houses</h2>
      <table>
        <thead><tr><th>House</th><th>Live version</th><th>Access</th></tr></thead>
        <tbody>
          {houses.map((h) => (
            <tr key={h.id}>
              <td><a href={`/h/${h.slug}`}>{h.name}</a><div className="muted">{h.slug} · {h.status} · <a href={`/admin/trace/${h.id}`}>Trace plan</a></div></td>
              <td>
                v{h.activeVersion || "-"}
                {h.versions.filter((v) => v.n !== h.activeVersion).map((v) => (
                  <form key={v.n} action={activateVersion}><input type="hidden" name="houseId" value={h.id} /><input type="hidden" name="n" value={v.n} /><button className="quiet">Switch to v{v.n}</button></form>
                ))}
              </td>
              <td>
                {h.access.map((a) => (
                  <form key={a.userId} action={revokeAccess}>
                    {a.user.username}{a.expiresAt ? ` until ${a.expiresAt.toISOString().slice(0, 10)}` : ""}
                    <input type="hidden" name="userId" value={a.userId} /><input type="hidden" name="houseId" value={h.id} />
                    <button className="quiet">Remove</button>
                  </form>
                ))}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <h2>New house</h2>
      <form action={createHouse}><label>Name<input name="name" required /></label><label>Link name (slug)<input name="slug" required pattern="[a-z0-9]+(-[a-z0-9]+)*" /></label><button>Create house</button></form>
      <h2>Upload a version</h2>
      <UploadForm slugs={houses.map((h) => h.slug)} />
      <h2>New user</h2>
      <form action={createUser}>
        <label>Username<input name="username" required /></label>
        <label>Password (10+ characters)<input name="password" type="password" minLength={10} required autoComplete="new-password" /></label>
        <label>Role<select name="role"><option value="VIEWER">Viewer</option><option value="ADMIN">Admin</option></select></label>
        <button>Create user</button>
      </form>
      <h2>Give access</h2>
      <form action={grantAccess}>
        <label>User<select name="userId">{users.map((u) => <option key={u.id} value={u.id}>{u.username}</option>)}</select></label>
        <label>House<select name="houseId">{houses.map((h) => <option key={h.id} value={h.id}>{h.slug}</option>)}</select></label>
        <label>Expires (optional)<input name="expiresAt" type="date" /></label>
        <button>Grant</button>
      </form>
    </>
  );
}
