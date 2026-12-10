#!/usr/bin/env bash
# Start the build worker on this machine (Mac or Linux): check everything, then keep building jobs until Ctrl-C.
#   worker/start.sh            check (worker/doctor.py), then run worker/run.py --loop
#   worker/start.sh --check    only the check
#   worker/start.sh --drain    run every queued job, then stop by itself (the Mac is kept awake meanwhile)
#   worker/start.sh --fast     extra flags go to run.py (--fast, --gpu, --keep, --poll N)
#   worker/start.sh --clean    free disk space: list worker/jobs, outbox, logs, .timings.json with sizes, ask y/N
#                              (--clean --yes, --clean --dry-run); never touches worker/.env or anything outside worker/
# Settings come from worker/.env (copy worker/.env.example; never commit it): WALK_API, WORKER_TOKEN, WORKER_QUALITY,
# CYCLES_DEVICE. Ctrl-C once: the running job goes back to the queue and the worker stops. Twice: stop at once.
set -euo pipefail
cd "$(dirname "$0")/.."

if [ -f worker/.env ]; then
  set -a
  # shellcheck disable=SC1091
  . worker/.env
  set +a
else
  echo "No worker/.env yet: cp worker/.env.example worker/.env and fill in WALK_API and WORKER_TOKEN."
fi

PY="${WORKER_PYTHON:-}"
if [ -z "$PY" ]; then
  for c in python3.11 python3 python; do
    if command -v "$c" >/dev/null 2>&1; then PY="$c"; break; fi
  done
fi
if [ -z "$PY" ]; then echo "Python 3 not found: install Python 3.11 (python.org), then run worker/start.sh again."; exit 1; fi

# free disk space: lists worker/jobs, outbox, logs, .timings.json with sizes, asks y/N (--yes, --dry-run); only inside worker/
if [ "${1:-}" = "--clean" ]; then
  shift
  exec "$PY" worker/clean.py "$@"
fi

DOCTOR_FLAGS=()
if [ "${WORKER_SKIP_BLENDER_CHECK:-0}" = "1" ]; then DOCTOR_FLAGS+=(--skip-blender); fi
if ! "$PY" worker/doctor.py "${DOCTOR_FLAGS[@]+"${DOCTOR_FLAGS[@]}"}"; then
  echo
  echo "Fix the items marked FAIL above, then run worker/start.sh again."
  exit 1
fi
if [ "${1:-}" = "--check" ]; then exit 0; fi

FLAGS=()
case "${WORKER_QUALITY:-best}" in
  fast) FLAGS+=(--fast) ;;
  best) ;;
  *) echo "WORKER_QUALITY must be best or fast"; exit 1 ;;
esac
if [ "${WORKER_GPU:-0}" = "1" ]; then FLAGS+=(--gpu); fi

MODE=--loop
REST=()
for a in "$@"; do
  if [ "$a" = "--drain" ]; then MODE=--drain; else REST+=("$a"); fi
done

# macOS: keep the Mac awake while the worker runs (a sleeping Mac pauses a bake)
KEEP=()
if [ "$(uname)" = "Darwin" ] && command -v caffeinate >/dev/null 2>&1; then KEEP=(caffeinate -i); fi

echo
if [ "$MODE" = "--drain" ]; then
  echo "Starting the worker: it runs every queued job, then stops by itself. Leave this window open; Ctrl-C to stop now."
else
  echo "Starting the worker. Leave this window open; Ctrl-C to stop."
fi
exec "${KEEP[@]+"${KEEP[@]}"}" "$PY" worker/run.py --api "$WALK_API" "$MODE" "${FLAGS[@]+"${FLAGS[@]}"}" "${REST[@]+"${REST[@]}"}"
