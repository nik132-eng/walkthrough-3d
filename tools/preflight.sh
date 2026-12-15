#!/usr/bin/env bash
# Run at the start of every session: sync main with origin, refuse to continue if it cannot fast-forward.
set -euo pipefail
cd "$(dirname "$0")/.."
git fetch origin
branch=$(git branch --show-current)
echo "branch: $branch"
[ "$branch" = main ] && git pull --ff-only origin main
read -r ahead behind < <(git rev-list --left-right --count "HEAD...origin/main")
echo "ahead of origin/main: $ahead, behind: $behind"
if [ -n "$(git status --porcelain)" ]; then echo "WARNING: uncommitted changes:"; git status --short | head; fi
[ "$behind" = 0 ] || { echo "ERROR: behind origin/main; pull or rebase before working"; exit 1; }
echo "OK. Now read STATE.md."
