#!/usr/bin/env bash
# Start the build worker on this machine (Mac or Linux): check everything, then keep building jobs until Ctrl-C.
#   worker/start.sh            check (worker/doctor.py), then run worker/run.py --loop
#   worker/start.sh --check    only the check
#   worker/start.sh --fast     extra flags go to run.py (--fast, --gpu, --keep, --poll N)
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

echo
echo "Starting the worker. Leave this window open; Ctrl-C to stop."
exec "$PY" worker/run.py --api "$WALK_API" --loop "${FLAGS[@]+"${FLAGS[@]}"}" "$@"
