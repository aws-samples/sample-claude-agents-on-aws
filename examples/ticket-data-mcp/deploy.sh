#!/usr/bin/env bash
# Deploy (or with --delete, remove) the example ticket data MCP server, and record its URL as ticketMcpUrl in
# .deploy/outputs.json. Needs the artifacts and identity stacks (infra/deploy.sh).
# Usage: examples/ticket-data-mcp/deploy.sh [--delete]
# Env: AWS_REGION (required), AWS_PROFILE, PREFIX (default agentpub).
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=infra/_common.sh
source "$HERE/../../infra/_common.sh"
STACK=$(stack_name ticket-mcp)

if [ "${1:-}" = "--delete" ]; then
  if stack_exists "$STACK"; then
    aws cloudformation delete-stack --stack-name "$STACK"
    aws cloudformation wait stack-delete-complete --stack-name "$STACK" 2>&1 | redact >&2
  fi
  json_set "$OUTPUTS_JSON" ticketMcpUrl ""
  echo "deleted $STACK"
  exit 0
fi

ART=$(out "$(stack_name artifacts)" Bucket)
DISCOVERY=$(out "$(stack_name identity)" IssuerDiscoveryUrl)
CLIENT=$(out "$(stack_name identity)" ClientId)
if [ -z "$ART" ] || [ -z "$DISCOVERY" ] || [ -z "$CLIENT" ]; then
  echo "Deploy the artifacts and identity stacks first: infra/deploy.sh --only artifacts identity" >&2
  exit 1
fi
PACKAGED=$(mktemp)
trap 'rm -f "$PACKAGED"' EXIT
(cd "$HERE" && aws cloudformation package --template-file template.yaml --s3-bucket "$ART" --s3-prefix sam \
  --output-template-file "$PACKAGED" >/dev/null)
aws cloudformation deploy --stack-name "$STACK" --template-file "$PACKAGED" \
  --capabilities CAPABILITY_IAM CAPABILITY_AUTO_EXPAND --no-fail-on-empty-changeset \
  --parameter-overrides "IssuerUrl=${DISCOVERY%/.well-known/openid-configuration}" "ClientId=$CLIENT" 2>&1 | redact
json_set "$OUTPUTS_JSON" ticketMcpUrl "$(out "$STACK" McpUrl)"
echo "deployed $STACK; ticketMcpUrl written to .deploy/outputs.json"
