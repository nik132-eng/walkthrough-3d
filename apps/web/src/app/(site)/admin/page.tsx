import { requireAdmin } from "@/lib/auth";
import { db } from "@/lib/db";
import { activateVersion, approveJob, createHouse, grantAccess, retryJob, revokeAccess } from "./actions";
import { fmtBytes, jobLive, statusView } from "@/lib/jobstatus";
import { maxProjects, maxStorageBytes } from "@/lib/quota";
import { storageUsage } from "@/lib/storage";
import AutoRefresh from "./AutoRefresh";
import ClientsPanel from "./ClientsPanel";
import UploadForm from "./UploadForm";

export const dynamic = "force-dynamic";

export default async function Admin() {
  await requireAdmin();
  const [houses, users, jobs] = await Promise.all([
    db.house.findMany({ orderBy: { slug: "asc" }, include: { versions: { where: { committedAt: { not: null } }, orderBy: { n: "asc" } }, access: { include: { user: true } } } }),
    db.user.findMany({ orderBy: { username: "asc" } }),
    db.buildJob.findMany({ orderBy: { createdAt: "desc" }, take: 50, include: { house: { select: { name: true, slug: true, owner: { select: { username: true } } } } } }),
  ]);
  const usage = await storageUsage(houses).catch(() => null);
  const now = new Date();
  const busy = jobs.some((j) => ["QUEUED", "BUILDING", "LIGHTING", "PACKING"].includes(j.status));
  const capP = maxProjects(), capS = maxStorageBytes();
  return (
    <>
      {busy && <AutoRefresh seconds={10} />}
      <h1>Admin</h1><p><a href="/">Back</a></p>
      <p data-testid="admin-storage">Storage used: <strong>{usage ? fmtBytes(usage.total) : "unknown"}</strong>{usage ? ` in ${usage.files} files` : ""}
        {capS ? ` of ${fmtBytes(capS)} allowed (MAX_STORAGE_MB)` : ""} · {houses.length} project{houses.length === 1 ? "" : "s"}{capP ? ` of ${capP} allowed (MAX_PROJECTS_TOTAL)` : ""}
        {usage && usage.total > Object.values(usage.perHouse).reduce((a, b) => a + b, 0) ? <span className="muted"> (includes {fmtBytes(usage.total - Object.values(usage.perHouse).reduce((a, b) => a + b, 0))} not belonging to any project)</span> : null}</p>
      <ClientsPanel users={users.map((u) => ({ id: u.id, username: u.username, role: u.role }))} />
      <h2>Houses</h2>
      <table>
        <thead><tr><th>House</th><th>Live version</th><th>Storage</th><th>Access</th></tr></thead>
        <tbody>
          {houses.map((h) => (
            <tr key={h.id}>
              <td><a href={`/h/${h.slug}`}>{h.name}</a><div className="muted">{h.slug} · {h.status} · {h.shareMode === "PRIVATE" ? "private" : h.shareMode === "OPEN" ? "open link" : "link + password"} · <a href={`/projects/${h.id}`}>Project page</a> · <a href={`/admin/trace/${h.id}`}>Trace plan</a></div></td>
              <td>
                v{h.activeVersion || "-"}
                {h.versions.filter((v) => v.n !== h.activeVersion).map((v) => (
                  <form key={v.n} action={activateVersion}><input type="hidden" name="houseId" value={h.id} /><input type="hidden" name="n" value={v.n} /><button className="quiet">Switch to v{v.n}</button></form>
                ))}
              </td>
              <td data-testid={`storage-${h.slug}`}>{usage ? fmtBytes(usage.perHouse[h.id] ?? 0) : "?"}</td>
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
      <h2>Build and auto-trace jobs</h2>
      {jobs.length === 0 ? <p className="muted">No builds yet.</p> : (
        <table data-testid="jobs">
          <thead><tr><th>House</th><th>Status</th><th></th></tr></thead>
          <tbody>
            {jobs.map((j) => (
              <tr key={j.id}>
                <td><a href={`/projects/${j.houseId}`}>{j.house.name}</a> v{j.version}<div className="muted">{j.house.owner?.username ?? "-"} · {j.createdAt.toISOString().slice(0, 16).replace("T", " ")}</div></td>
                <td data-testid={`job-${j.id}`}>{j.kind === "TRACE" ? "Auto-trace " : ""}{j.status}{j.attempts > 1 ? ` (try ${j.attempts})` : ""}
                  <div className={["BUILDING", "LIGHTING", "PACKING"].includes(j.status) && jobLive(j, now).heardAgoSec > 180 ? "err" : "muted"}>
                    {statusView({ status: j.status, kind: j.kind, message: j.message, ...jobLive(j, now) }).text.slice(0, 400)}</div></td>
                <td>
                  {j.status === "REVIEW" && <form action={approveJob}><input type="hidden" name="jobId" value={j.id} /><a href={`/api/h/${j.house.slug}/asset/${j.version}/assets.json`} className="muted">files</a><button>Approve {j.house.slug} v{j.version}</button></form>}
                  {j.status === "FAILED" && <form action={retryJob}><input type="hidden" name="jobId" value={j.id} /><button className="quiet">{`Retry ${j.kind === "TRACE" ? "auto-trace " : ""}${j.house.slug} v${j.version}`}</button></form>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <h2>New house</h2>
      <form action={createHouse}><label>Name<input name="name" required /></label><label>Link name (slug)<input name="slug" required pattern="[a-z0-9]+(-[a-z0-9]+)*" /></label><button>Create house</button></form>
      <h2>Upload a version</h2>
      <UploadForm slugs={houses.map((h) => h.slug)} />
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
