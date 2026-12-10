"""Free disk space the build worker used on this machine. Only ever touches these, all inside worker/:

  worker/jobs/        job folders (inputs, logs and Blender output (.blend, raw lightmaps) of failed or --keep jobs)
  worker/outbox/      finished builds not yet accepted by the site (deleting one means building that job again)
  worker/logs/        one log per finished job
  worker/.timings.json  this machine's step times (the progress estimate starts again from the built-in guesses)
  worker/__pycache__/ Python's compiled files

Never worker/.env, worker/.env.example or the worker's own scripts, and nothing outside worker/.

  python3 worker/clean.py              list what is there with sizes, then ask (y/N)
  python3 worker/clean.py --dry-run    only list
  python3 worker/clean.py --yes        no question (scripts)
  worker/start.sh --clean [--yes|--dry-run]   the same
"""
import argparse
import os
import pathlib
import shutil
import sys
import time

WORKER = pathlib.Path(__file__).resolve().parent
TARGETS = [
    ("jobs", "job folders (inputs, logs, Blender output of failed or kept jobs)"),
    ("outbox", "finished builds not yet accepted by the site: deleting one means building that job again"),
    ("logs", "logs of finished jobs"),
    (".timings.json", "this machine's step times (progress estimates start again from the built-in guesses)"),
    ("__pycache__", "Python's compiled files"),
]
NEVER = {".env", ".env.example"}


def size_of(p):
    """Bytes under p, not following symlinks (a link counts as itself)."""
    if p.is_symlink() or p.is_file():
        return p.lstat().st_size
    total = 0
    for root, dirs, files in os.walk(p, followlinks=False):
        for f in files:
            try:
                total += (pathlib.Path(root) / f).lstat().st_size
            except OSError:
                pass
    return total


def human(n):
    for unit in ("B", "kB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def inside_worker(p):
    """True only for a path whose own location (not a link's target) is directly in worker/."""
    return p.parent.resolve() == WORKER and p.name not in NEVER and p.name in {t for t, _ in TARGETS}


def found(worker=None):
    worker = worker or WORKER
    out = []
    for name, what in TARGETS:
        p = worker / name
        if p.exists() or p.is_symlink():
            out.append((p, what, size_of(p)))
    return out


def remove(p):
    if not inside_worker(p):
        raise RuntimeError(f"refusing to touch {p}")
    if p.is_symlink() or p.is_file():
        p.unlink()
    else:
        shutil.rmtree(p)


def busy(worker=None, minutes=2):
    """A job folder changed in the last few minutes: a worker is probably building right now."""
    jobs = (worker or WORKER) / "jobs"
    if not jobs.is_dir():
        return False
    now = time.time()
    for d in jobs.iterdir():
        try:
            if now - d.stat().st_mtime < minutes * 60 or (d / "build.log").exists() and now - (d / "build.log").stat().st_mtime < minutes * 60:
                return True
        except OSError:
            pass
    return False


def main(argv=None):
    ap = argparse.ArgumentParser(description="free disk space used by the build worker (only inside worker/)")
    ap.add_argument("--yes", "-y", action="store_true", help="delete without asking")
    ap.add_argument("--dry-run", action="store_true", help="only list what would be deleted")
    a = ap.parse_args(argv)
    items = found()
    if not items:
        print("Nothing to clean: the worker has no jobs, outbox, logs or timings on this machine.")
        return 0
    print("The build worker uses on this machine (only these are deleted; worker/.env stays):")
    for p, what, n in items:
        print(f"  {human(n):>9}  worker/{p.name}{'/' if p.is_dir() and not p.is_symlink() else ''}  {what}")
    total = sum(n for _, _, n in items)
    print(f"  {human(total):>9}  in all")
    if any(p.name == "outbox" and n for p, _, n in items):
        print("Note: worker/outbox holds finished builds the site has not accepted yet; if you delete them, those jobs build again.")
    if busy():
        print("Note: a job folder changed in the last 2 minutes; if the worker is running, stop it first (Ctrl-C in its window).")
    if a.dry_run:
        print("Dry run: nothing deleted.")
        return 0
    if not a.yes:
        try:
            ans = input(f"Delete all of this ({human(total)})? [y/N] ").strip().lower()
        except EOFError:
            ans = ""
        if ans not in ("y", "yes"):
            print("Nothing deleted.")
            return 1
    freed = 0
    for p, _, n in items:
        try:
            remove(p)
            freed += n
        except OSError as e:
            print(f"  could not delete worker/{p.name}: {e}")
    print(f"Deleted; {human(freed)} freed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
