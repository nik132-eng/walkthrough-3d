import { defineConfig } from "@playwright/test";

const DB = process.env.TEST_DATABASE_URL ?? "postgresql://wt@localhost:54329/wt_test";
const env = {
  ...process.env as Record<string, string>,
  DATABASE_URL: DB, STORAGE_DRIVER: "local", STORAGE_DIR: ".storage-test",
  ADMIN_USERNAME: "owner", ADMIN_PASSWORD: "correct-horse-battery",
};

export default defineConfig({
  testDir: "tests",
  workers: 1,
  fullyParallel: false,
  use: { baseURL: "http://localhost:3101" },
  webServer: {
    // clean database and storage every run, then serve the production build (npm run build first)
    command: "rm -rf .storage-test && npx prisma migrate deploy && npx tsx scripts/test-reset.ts && npx tsx scripts/seed.ts && npx next start --port 3101",
    url: "http://localhost:3101/login",
    env,
    timeout: 120_000,
    reuseExistingServer: false,
  },
});
