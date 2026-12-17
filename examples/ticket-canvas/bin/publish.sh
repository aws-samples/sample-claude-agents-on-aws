#!/usr/bin/env bash
# Check, then write a static build to a new folder under $OUTPUTS_DIR/builds/<id>/site and record build.json last.
# On a laptop OUTPUTS_DIR defaults to ./outputs. In a runtime session it is the session's output folder (an S3 prefix),
# because a runtime exposes only its invocation endpoint and has no dev server to reach.
set -euo pipefail
cd "$(dirname "$0")/.."
OUT="${OUTPUTS_DIR:-./outputs}"
node scripts/check.mjs
ID="$(date -u +%Y%m%dT%H%M%SZ)-$$"
SITE="$OUT/builds/$ID/site"
mkdir -p "$SITE/src" "$SITE/registry"
cp src/*.html src/pages.json "$SITE/src/"
cp registry/rules.mjs "$SITE/registry/"
cp fixtures.json "$SITE/"
# Pages reference ../registry and ../fixtures.json relative to src/, which this layout preserves.
printf '{"id":"%s","pages":%s}\n' "$ID" "$(node -e 'console.log(JSON.stringify(require("fs").readdirSync("src").filter(f=>f.endsWith(".html"))))')" > "$OUT/builds/$ID/build.json"
echo "published $SITE"
