/* Wake the cloud build machine (.github/workflows/worker.yml) as soon as a job is queued, instead of waiting for its
 * next scheduled run. Optional: with GITHUB_DISPATCH_TOKEN (a fine-grained token with "Actions: read and write" on the
 * repo, nothing else) and GITHUB_DISPATCH_REPO ("owner/name") set, a workflow_dispatch is sent; unset = nothing happens
 * and the schedule (every 10 min) picks the job up. Never throws, never blocks a request for more than 4 s. */

export async function wakeWorker(reason: string): Promise<boolean> {
  const token = process.env.GITHUB_DISPATCH_TOKEN ?? "";
  const repo = process.env.GITHUB_DISPATCH_REPO ?? "";
  const workflow = process.env.GITHUB_DISPATCH_WORKFLOW || "worker.yml";
  const ref = process.env.GITHUB_DISPATCH_REF || "main";
  if (!token || !/^[\w.-]+\/[\w.-]+$/.test(repo) || !/^[\w.-]+$/.test(workflow)) return false;
  const ctl = new AbortController();
  const t = setTimeout(() => ctl.abort(), 4000);
  try {
    const r = await fetch(`https://api.github.com/repos/${repo}/actions/workflows/${workflow}/dispatches`, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${token}`,
        Accept: "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "Content-Type": "application/json",
        "User-Agent": "walkthrough-app",
      },
      body: JSON.stringify({ ref, inputs: { reason: reason.slice(0, 60) } }),
      signal: ctl.signal,
    });
    return r.status === 204;
  } catch {
    return false;
  } finally {
    clearTimeout(t);
  }
}
