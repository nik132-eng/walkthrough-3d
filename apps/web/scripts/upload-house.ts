// Upload a house folder as a new version and publish it.
// ADMIN_USERNAME=... ADMIN_PASSWORD=... npm run upload-house -- http://localhost:3100 house-1 1 ../../viewer/public/house
import { readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";

const [base, slug, n, dir] = process.argv.slice(2);
if (!base || !slug || !n || !dir) throw new Error("usage: upload-house <base-url> <slug> <version> <folder>");

const login = await fetch(`${base}/api/login`, {
  method: "POST", redirect: "manual", headers: { Origin: new URL(base).origin },
  body: new URLSearchParams({ username: process.env.ADMIN_USERNAME ?? "", password: process.env.ADMIN_PASSWORD ?? "", next: "/" }),
});
const cookie = login.headers.getSetCookie().map((c) => c.split(";")[0]).find((c) => c.startsWith("wt_session="));
if (!cookie) throw new Error(`login failed (${login.status})`);
const headers = { Cookie: cookie, Origin: new URL(base).origin };

const walk = (d: string): string[] => readdirSync(d).flatMap((f) => (statSync(path.join(d, f)).isDirectory() ? walk(path.join(d, f)) : [path.join(d, f)]));
for (const f of walk(dir)) {
  const rel = path.relative(dir, f).split(path.sep).join("/");
  const r = await fetch(`${base}/api/admin/houses/${slug}/versions/${n}/files/${rel}`, { method: "PUT", headers, body: readFileSync(f) });
  if (!r.ok) throw new Error(`${rel}: ${r.status} ${await r.text()}`);
}
const c = await fetch(`${base}/api/admin/houses/${slug}/versions/${n}/commit`, { method: "POST", headers });
console.log(c.status, await c.text());
if (!c.ok) process.exit(1);
