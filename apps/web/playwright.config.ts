import { defineConfig } from "@playwright/test";

const DB = process.env.TEST_DATABASE_URL ?? "postgresql://wt@localhost:54329/wt_test";
const env = {
  ...process.env as Record<string, string>,
  DATABASE_URL: DB, STORAGE_DRIVER: "local", STORAGE_DIR: ".storage-test",
  ADMIN_USERNAME: "owner", ADMIN_PASSWORD: "correct-horse-battery",
  WORKER_TOKEN: "test-worker-token-0123456789", APPROVAL_REQUIRED: "0",
  // the older suites sign people up themselves: open sign-up on 3101/3102; 3103 runs the default (closed)
  ALLOW_SIGNUP: "1",
};

export default defineConfig({
  testDir: "tests",
  workers: 1,
  fullyParallel: false,
  use: { baseURL: "http://localhost:3101" },
  webServer: [{
    // clean database and storage every run, then serve the production build (npm run build first)
    command: "rm -rf .storage-test && npx prisma migrate deploy && npx tsx scripts/test-reset.ts && npx tsx scripts/seed.ts && npx next start --port 3101",
    url: "http://localhost:3101/login",
    env,
    timeout: 120_000,
    reuseExistingServer: false,
  }, {
    // the same build and database with APPROVAL_REQUIRED=1 (tests/saas.spec.ts: finished builds wait for an admin)
    command: "npx next start --port 3102",
    url: "http://localhost:3102/login",
    env: { ...env, APPROVAL_REQUIRED: "1" },
    timeout: 120_000,
    reuseExistingServer: false,
  }, {
    // the same build and database with the production default: ALLOW_SIGNUP unset = sign-up closed (tests/admin-clients.spec.ts)
    command: "npx next start --port 3103",
    url: "http://localhost:3103/login",
    env: { ...env, ALLOW_SIGNUP: "" },
    timeout: 120_000,
    reuseExistingServer: false,
  }, {
    // the same build and database with the free-tier caps on and already reached (tests/progress-storage.spec.ts)
    command: "npx next start --port 3104",
    url: "http://localhost:3104/login",
    env: { ...env, MAX_PROJECTS_TOTAL: "1", MAX_STORAGE_MB: "0.0001" },
    timeout: 120_000,
    reuseExistingServer: false,
  }],
});
