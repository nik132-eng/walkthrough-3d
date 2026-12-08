// Production builds on Vercel only: create or upgrade the database tables, then make the first admin.
// Needs DATABASE_URL (and ADMIN_USERNAME + ADMIN_PASSWORD for the admin). Safe to run on every deploy:
// applied migrations are skipped, and the admin user is set to the current ADMIN_USERNAME / ADMIN_PASSWORD (the env vars are the source of truth).
import { execSync } from "node:child_process";

const url = process.env.DATABASE_URL;
if (process.env.VERCEL_ENV !== "production" || !url) {
  console.log("setup-db: skipped (not a Vercel production build, or DATABASE_URL is not set)");
  process.exit(0);
}
// Neon's pooled host ("-pooler") cannot hold the migration lock: use the direct host for the migration.
const direct = process.env.DATABASE_URL_UNPOOLED || url.replace(/(@[^/.@]+)-pooler/, "$1");
const env = { ...process.env, DATABASE_URL: direct };
const run = (cmd, extra = {}) => execSync(cmd, { stdio: "inherit", env: { ...env, ...extra } });

try {
  run("npx prisma migrate deploy");
  if (process.env.ADMIN_USERNAME && process.env.ADMIN_PASSWORD) run("npx tsx scripts/seed.ts");
  else console.log("setup-db: ADMIN_USERNAME / ADMIN_PASSWORD not set, no admin created");
} catch (e) {
  console.error("setup-db failed:", e.message);
  try { // names only, no data: what already sits in the public schema?
    const pg = (await import("pg")).default;
    const c = new pg.Client({ connectionString: direct });
    await c.connect();
    const r = await c.query("select table_name from information_schema.tables where table_schema='public' order by 1");
    console.error("setup-db: tables already in schema public:", r.rows.map((x) => x.table_name).join(", ") || "(none)");
    await c.end();
  } catch (e2) { console.error("setup-db: could not list tables:", e2.message); }
  process.exit(1);
}
