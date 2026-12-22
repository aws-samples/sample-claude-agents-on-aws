#!/usr/bin/env bash
# Delete the stacks in reverse order. Empties the buckets and deletes ECR images first.
# Usage: infra/destroy.sh --yes [--only STEP...] [--skip STEP...]
# Steps, in order of deletion: cma-runtime image-cma claude-code-runtime image-claude-code outputs identity artifacts
# Env: AWS_REGION (required), AWS_PROFILE, PREFIX (default agentpub).
# This deletes the session outputs in the sessions bucket. It does not touch the gateway or the ticket MCP stack.
set -euo pipefail

STEPS="cma-runtime image-cma claude-code-runtime image-claude-code outputs identity artifacts"
ONLY="" SKIP="" YES=0 MODE=""
while [ $# -gt 0 ]; do
  case "$1" in
    --yes) YES=1 ;;
    --only) MODE=only ;;
    --skip) MODE=skip ;;
    -h | --help) sed -n '2,7p' "$0"; exit 0 ;;
    -*) echo "unknown option: $1" >&2; exit 2 ;;
    *)
      case "$MODE" in
        only) ONLY="$ONLY $1" ;;
        skip) SKIP="$SKIP $1" ;;
        *) echo "give a step name after --only or --skip: $1" >&2; exit 2 ;;
      esac
      ;;
  esac
  shift
done

# shellcheck source=infra/_common.sh
source "$(dirname "${BASH_SOURCE[0]}")/_common.sh"
# shellcheck disable=SC2086
check_steps $STEPS
if [ $YES -ne 1 ]; then
  echo "This deletes the stacks for prefix '$PREFIX' in region '$AWS_REGION', including every object in their buckets." >&2
  echo "Re-run with --yes to continue." >&2
  exit 2
fi

drop() {  # drop <stack>
  if stack_exists "$1"; then
    echo "delete: $1" >&2
    aws cloudformation delete-stack --stack-name "$1"
    aws cloudformation wait stack-delete-complete --stack-name "$1" 2>&1 | redact >&2
  else
    echo "skip (not found): $1" >&2
  fi
}

for step in $STEPS; do
  step_selected "$step" || continue
  case "$step" in
    cma-runtime)
      # The AWS tool runner template creates this repository; CloudFormation cannot delete it while it holds images.
      if stack_exists "$(stack_name cma-runtime)"; then empty_repo "$PREFIX-cma-tool-runner"; fi
      drop "$(stack_name cma-runtime)"
      ;;
    image-cma | image-claude-code)
      H=${step#image-}
      S=$(stack_name "$step")
      if stack_exists "$S"; then empty_repo "$(out "$S" RepositoryName)"; fi
      drop "$S"
      json_set "$IMAGES_JSON" "$H" ""
      ;;
    claude-code-runtime) drop "$(stack_name claude-code-runtime)" ;;
    outputs)
      S=$(stack_name outputs)
      if stack_exists "$S"; then
        empty_bucket "$(out "$S" SessionsBucket)"
        empty_bucket "$(out "$S" SiteBucket)"
        empty_bucket "$(out "$S" LogBucket)"
      fi
      drop "$S"
      ;;
    identity) drop "$(stack_name identity)" ;;
    artifacts)
      S=$(stack_name artifacts)
      if stack_exists "$S"; then empty_bucket "$(out "$S" Bucket)"; empty_bucket "$(out "$S" LogBucket)"; fi
      drop "$S"
      ;;
  esac
done
if [ -z "$ONLY" ] && [ -z "$SKIP" ]; then rm -f "$OUTPUTS_JSON" "$IMAGES_JSON"; fi
echo "done"
