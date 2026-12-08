// Production builds on Vercel only: create or upgrade the database tables, then make the first admin.
// Needs DATABASE_URL (and ADMIN_USERNAME + ADMIN_PASSWORD for the admin). Safe to run on every deploy:
// applied migrations are skipped, and an existing admin user is left alone (password and role untouched).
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
  if (process.env.ADMIN_USERNAME && process.env.ADMIN_PASSWORD) run("npx tsx scripts/seed.ts", { SEED_KEEP_EXISTING: "1" });
  else console.log("setup-db: ADMIN_USERNAME / ADMIN_PASSWORD not set, no admin created");
} catch (e) {
  console.error("setup-db failed:", e.message);
  console.error("If the error says the database schema is not empty (P3005), the tables were created by hand: tell the maintainer.");
  process.exit(1);
}
