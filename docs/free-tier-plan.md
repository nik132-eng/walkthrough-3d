# Running this on free hosting (hybrid model)

Status: lead's recommendation, written 2026-12-09. Limits and prices are NOT quoted here: the plans change, so each
row says where to read the current number. Nothing below was measured on a large number of users.

## The idea

Heavy work stays on the admin's own computer; the free site only does small, cheap things.

| Part | Where it runs | Cost to the host |
|---|---|---|
| Plan reading (OpenCV, OCR), Blender light bake, packing | the admin's Mac: `worker/start.sh --drain` | none |
| Web pages, login, queue, share links | Vercel (Next.js) | small functions |
| Database (users, houses, jobs, audit) | Neon Postgres | a few KB per house |
| Finished walkthrough files (about 7-14 MB per house, budget 30 MB) | Vercel Blob (private) | the main thing that grows |
| Viewing a walkthrough | the phone, from the files above | bandwidth |

Nothing heavy (no Blender, no image processing) ever runs on the site. That is what keeps it inside free tiers.

## What actually uses up a free plan

1. **File storage** (Blob). One house is about 7 MB (Alkesh bundle: 6.77 MB) up to the 30 MB budget. Every extra
   *version* of a house keeps its own files. So: storage = houses x versions x size.
   Controls: "Delete old builds" (keeps only the live version), "Delete project", a storage total per project and for
   the site, and the env caps `MAX_PROJECTS_TOTAL` and `MAX_STORAGE_MB` (done 2026-12-10; unset = no cap; checked on
   project creation, image upload and build queueing). The storage totals come from listing the Blob store (one `list`
   call per 1000 files, cached 2 minutes per server process); check in the Blob dashboard how list calls are counted.
2. **Download traffic.** Files are private, so the site streams them through a function
   (`/api/h/<slug>/asset/...`); the Vercel docs say private blobs are served through your functions. Members get a
   1-year browser cache (`max-age=31536000, immutable`) so a house is downloaded once per phone. Open and
   password links are `no-store` (needed so "revoke at once" works), so every visit re-downloads: that is the
   costly case. If traffic becomes a problem: give Open links a short private cache (for example 10 minutes),
   or serve from a public Blob store with unguessable file names.
3. **Function time and calls.** The worker polls every 15 s only while it runs (`--loop`); `--drain` asks once, runs
   the jobs, and stops. Progress rides on the heartbeat: about once a minute, plus once per step start (at most one
   per 10 s). The project page polls every 5 s only while a job is queued or running, every 30 s otherwise. Uploads go one file at a time, each file at most
   4.4 MB (the request-size limit of functions: check the current number in the Vercel limits page).
4. **Database size and hours** (Neon free plan: check the console). Rows are tiny; the audit log grows with every
   page view of an Open link. Prune it (for example keep 90 days).

## Rules of thumb for scale (no scaling work now)

- Free plans are for a handful of houses and a few dozen viewers, not thousands. When the Blob total or traffic is near the
  limit, the answer is: delete old builds, lower the per-house budget, then pay. Do not build clever sharding.
- Never run the build on the site. If many people use it, add *more admin machines* running the same worker (the queue
  already hands each job to one worker only, with `FOR UPDATE SKIP LOCKED`).
- Keep every limit in one place: env caps (names in `.env.example`), shown on `/admin`.

## Things to check before charging anyone (not verified here)

- **Vercel Hobby is meant for personal, non-commercial use.** Read the current Fair Use / terms before selling
  walkthroughs or running this as a business; that moves you to a paid plan (the code does not change).
- Neon free-plan storage and compute-hours, Blob free allowance and data-transfer allowance: read the current
  numbers in the Vercel and Neon dashboards.
- What happens at the limit (blocked uploads vs. a bill): confirm in each dashboard and set spend alerts.

## Backup (free)

The files that matter are small: the database (Neon has point-in-time restore on its plans; check) and each house's
`plan_src.json` (the trace). Anything else can be rebuilt by the worker.
