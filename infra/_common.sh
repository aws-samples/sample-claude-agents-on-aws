#!/usr/bin/env bash
# Shared helpers for the infra scripts. Source this file; do not run it.
# Environment: AWS_REGION (required), AWS_PROFILE (optional, read by the AWS CLI), PREFIX (default agentpub).
# Nothing here prints an account ID: CLI output that may hold one goes through redact().

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DEPLOY_DIR="$ROOT/.deploy"
# shellcheck disable=SC2034  # used by the scripts that source this file
OUTPUTS_JSON="$DEPLOY_DIR/outputs.json"
# shellcheck disable=SC2034
IMAGES_JSON="$DEPLOY_DIR/images.json"

if [ -z "${AWS_REGION:-}" ]; then
  echo "AWS_REGION is not set. Export the region to use, for example: export AWS_REGION=<AWS_REGION>" >&2
  exit 2
fi
export AWS_DEFAULT_REGION="$AWS_REGION"
PREFIX="${PREFIX:-agentpub}"
if ! [[ "$PREFIX" =~ ^[a-z][a-z0-9]{1,14}$ ]]; then
  echo "PREFIX must be 2 to 15 lowercase letters or digits, starting with a letter." >&2
  exit 2
fi
mkdir -p "$DEPLOY_DIR"

# Replace any 12-digit number (an account ID) in a stream.
redact() { sed -E 's/[0-9]{12}/<AWS_ACCOUNT_ID>/g'; }

stack_name() { echo "$PREFIX-$1"; }

stack_exists() {
  aws cloudformation describe-stacks --stack-name "$1" >/dev/null 2>&1
}

# out <stack> <OutputKey>: prints the value, or nothing when the stack or key does not exist.
out() {
  local v
  v=$(aws cloudformation describe-stacks --stack-name "$1" \
    --query "Stacks[0].Outputs[?OutputKey=='$2'].OutputValue | [0]" --output text 2>/dev/null || true)
  [ "$v" = "None" ] && v=""
  echo "$v"
}

# json_get <file> <key>: prints a top-level string value, or nothing.
json_get() {
  [ -f "$1" ] || return 0
  python3 - "$1" "$2" <<'PY'
import json, sys
try:
    print(json.load(open(sys.argv[1])).get(sys.argv[2], "") or "")
except (OSError, ValueError):
    pass
PY
}

# json_set <file> <key> <value>: sets one top-level string key, creating the file if needed.
json_set() {
  python3 - "$1" "$2" "$3" <<'PY'
import json, sys
path, key, value = sys.argv[1:4]
try:
    data = json.load(open(path))
except (OSError, ValueError):
    data = {}
data[key] = value
with open(path, "w") as f:
    json.dump(data, f, indent=2, sort_keys=True)
    f.write("\n")
PY
}

# cfn_deploy <stack> <template> [aws cloudformation deploy args...]
cfn_deploy() {
  local stack="$1" template="$2"
  shift 2
  echo "deploy: $stack" >&2
  aws cloudformation deploy --stack-name "$stack" --template-file "$template" \
    --no-fail-on-empty-changeset --tags "project=$PREFIX" "$@" 2>&1 | redact >&2
}

# empty_bucket <bucket>: delete every object version and delete marker.
empty_bucket() {
  local b="$1" tmp n kind
  [ -n "$b" ] || return 0
  aws s3api head-bucket --bucket "$b" >/dev/null 2>&1 || return 0
  tmp=$(mktemp)
  for kind in Versions DeleteMarkers; do
    while :; do
      n=$(aws s3api list-object-versions --bucket "$b" --no-paginate \
        --query "length($kind || \`[]\`)" --output text)
      [ "$n" = "0" ] && break
      aws s3api list-object-versions --bucket "$b" --no-paginate --output json \
        --query "{Objects: ${kind}[].{Key: Key, VersionId: VersionId}, Quiet: \`true\`}" >"$tmp"
      aws s3api delete-objects --bucket "$b" --delete "file://$tmp" >/dev/null
    done
  done
  rm -f "$tmp"
}

# empty_repo <repository name>: delete every image.
empty_repo() {
  local r="$1" tmp n
  [ -n "$r" ] || return 0
  aws ecr describe-repositories --repository-names "$r" >/dev/null 2>&1 || return 0
  tmp=$(mktemp)
  while :; do
    n=$(aws ecr list-images --repository-name "$r" --max-results 100 --query 'length(imageIds)' --output text)
    [ "$n" = "0" ] && break
    aws ecr list-images --repository-name "$r" --max-results 100 --query 'imageIds' --output json >"$tmp"
    aws ecr batch-delete-image --repository-name "$r" --image-ids "file://$tmp" >/dev/null
  done
  rm -f "$tmp"
}

# step_selected <step> : honours ONLY and SKIP (space separated lists set by the caller).
step_selected() {
  local s="$1" x
  if [ -n "${ONLY:-}" ]; then
    for x in $ONLY; do [ "$x" = "$s" ] && return 0; done
    return 1
  fi
  for x in ${SKIP:-}; do [ "$x" = "$s" ] && return 1; done
  return 0
}

# check_steps <known steps...>: validates ONLY and SKIP against the known step names.
check_steps() {
  local x k ok
  for x in ${ONLY:-} ${SKIP:-}; do
    ok=0
    for k in "$@"; do [ "$x" = "$k" ] && ok=1; done
    if [ $ok -eq 0 ]; then echo "unknown step: $x (known: $*)" >&2; exit 2; fi
  done
}
