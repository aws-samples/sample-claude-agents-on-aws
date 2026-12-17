#!/usr/bin/env bash
# Per-session setup. The project folder is owned by root and read-only to the agent. A session gets a writable
# workspace where src/ is its own and every other entry links to the read-only project.
set -euo pipefail
PROJECT="${PROJECT_DIR:-/opt/project}"
WORK="${1:-/mnt/workspace/project}"
mkdir -p "$WORK/src"
for e in "$PROJECT"/* "$PROJECT"/.[!.]*; do
  [ -e "$e" ] || continue
  n="$(basename "$e")"
  case "$n" in src|node_modules|outputs) continue ;; esac
  [ -e "$WORK/$n" ] || ln -s "$e" "$WORK/$n"
done
cp -n "$PROJECT"/src/pages.json "$WORK/src/pages.json"
echo "workspace ready at $WORK"
