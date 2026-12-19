# Cloud build machine (no Mac, no paid host)

The site (Vercel) only queues jobs and serves files. The heavy work (auto-trace with OpenCV and OCR, the Blender scene, the
light bake and packing) runs on a **build worker**. You can run the worker on your own computer (`worker/start.sh`, see
`worker/README.md`), or let **GitHub Actions** run it for free: `.github/workflows/worker.yml` starts a Linux machine,
installs everything, builds every queued job, then shuts the machine down.

| | GitHub Actions worker | Your own computer |
|---|---|---|
| Cost | free (public repository: unlimited minutes on standard runners) | your electricity |
| Starts | within a minute when the site wakes it (step 3), else at the next 10-minute check (GitHub may delay schedules) | when you run `worker/start.sh` |
| Speed (house 1, best quality) | about 45-60 min a house (4 CPU cores, no GPU) | faster with a GPU (`--gpu`) |
| Speed (fast quality) | about 3 min a house | about 2 min |
| Auto-trace | under a minute | under a minute |

## Set it up (once, 5 minutes)

1. **Repository variable** `WALK_API`: GitHub → the repository → Settings → Secrets and variables → Actions → Variables →
   New repository variable. Name `WALK_API`, value your site's address, e.g. `https://your-site.vercel.app` (no slash at
   the end).
2. **Repository secret** `WORKER_TOKEN`: same page → Secrets → New repository secret. Name `WORKER_TOKEN`, value the same
   token as the site's `WORKER_TOKEN` environment variable on Vercel (at least 16 characters).
3. **Optional, starts builds at once**: create a fine-grained GitHub token (GitHub → Settings → Developer settings →
   Fine-grained tokens) for this repository only, with the single permission **Actions: Read and write**. On Vercel, add
   the environment variables `GITHUB_DISPATCH_TOKEN` (that token) and `GITHUB_DISPATCH_REPO` (`owner/name` of this
   repository), then redeploy. Without them the worker still runs, at the next 10-minute check.
4. Optional: repository variable `WORKER_QUALITY` = `fast` for quick previews (16-sample, 1024 px light bake). Unset means
   `best`.

Check it: GitHub → Actions → "Build worker" → Run workflow. With nothing queued the run ends in seconds with
`queued jobs: 0`.

## Privacy

This repository is public, so **its Actions logs are public**. The workflow is written so that nothing about a client's
project reaches the log: the queue check prints a number, and the worker's own output (project names, room names, errors)
goes to a file on the runner that is never printed or uploaded. The log shows only `queued jobs: N` and the worker's exit
code. The runner machine is deleted when the run ends. Clients see progress and errors on the site as usual. The dispatch
reason (step 3) contains only the job id.

If you would rather keep even job counts private, make the repository private: the workflow works the same, but private
repositories have a monthly limit of free Actions minutes (about 2,000 on the free plan, so roughly 30-40 best-quality
houses a month).

## Good to know

- One run builds every queued job, one after another, for up to 5 hours; anything left is picked up by the next run.
  Only one worker run is active at a time (`concurrency: build-worker`).
- GitHub turns off scheduled workflows in a public repository after 60 days without commits. If that happens, GitHub →
  Actions → "Build worker" → Enable workflow (the site's wake-up call in step 3 still works meanwhile).
- If a run fails, the site shows the job's own error message; the Actions log only says `worker exit code 1`. To see the
  details, run the worker on your computer (`worker/start.sh --drain` after pressing Retry on the site).
- Keep your own computer as a backup: both can run at the same time, each job is claimed by exactly one worker.
