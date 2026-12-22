#!/usr/bin/env bash
# Deploy the stacks in order and write .deploy/outputs.json (git-ignored).
# Usage: infra/deploy.sh [--only STEP...] [--skip STEP...] [--image-tag TAG]
# Steps, in order: artifacts identity outputs image-claude-code build-claude-code claude-code-runtime
#                  cma-base image-cma build-cma cma-runtime
# Default: every step except the four CMA steps (cma-base image-cma build-cma cma-runtime), which need the downloaded
# tool runner bundle (docs/cma-bundle.md). Include them by naming them with --only.
# Env: AWS_REGION (required), AWS_PROFILE, PREFIX (default agentpub), PROJECT_DIR, MODEL_ID, AGENT_MCP_URL,
#      IMAGE_TAG, CMA_RUNTIME_ARN_KEY / CMA_SESSION_ROLE_ARN_KEY (output names in the CMA template).
set -euo pipefail

STEPS="artifacts identity outputs image-claude-code build-claude-code claude-code-runtime cma-base image-cma build-cma cma-runtime"
ONLY="" SKIP="" TAG="${IMAGE_TAG:-}"
MODE=""
while [ $# -gt 0 ]; do
  case "$1" in
    --only) MODE=only ;;
    --skip) MODE=skip ;;
    --image-tag) TAG="${2:?--image-tag needs a value}"; shift ;;
    -h | --help) sed -n '2,10p' "$0"; exit 0 ;;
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
cd "$ROOT"

# The CMA steps run only when named with --only, because they need the downloaded bundle.
if [ -z "$ONLY" ]; then SKIP="$SKIP cma-base image-cma build-cma cma-runtime"; fi

PROJECT_DIR="${PROJECT_DIR:-examples/ticket-canvas}"
MODEL_ID="${MODEL_ID:-us.anthropic.claude-sonnet-5-5}"
if [ -z "$TAG" ]; then
  TAG="$(git rev-parse --short=10 HEAD 2>/dev/null || echo v1)"
  # Image tags are immutable: a tree with uncommitted changes gets its own tag instead of reusing the commit's.
  if [ -n "$(git status --porcelain 2>/dev/null)" ]; then TAG="$TAG-$(date +%s)"; fi
fi
export PROJECT_DIR

S_ART=$(stack_name artifacts)
S_ID=$(stack_name identity)
S_OUT=$(stack_name outputs)
S_CC=$(stack_name claude-code-runtime)
S_CMA=$(stack_name cma-runtime)

if step_selected artifacts; then
  cfn_deploy "$S_ART" infra/artifacts.yaml --parameter-overrides "Prefix=$PREFIX"
fi

if step_selected identity; then
  cfn_deploy "$S_ID" infra/identity.yaml --capabilities CAPABILITY_IAM --parameter-overrides "Prefix=$PREFIX"
fi

if step_selected outputs; then
  cfn_deploy "$S_OUT" infra/outputs.yaml --parameter-overrides "Prefix=$PREFIX"
fi

CMA_TEMPLATE=harnesses/cma/bundle/tool-runner/cma-account.yaml
cma_deploy() {  # $1 = image URI ("" creates only the roles and repository)
  [ -f "$CMA_TEMPLATE" ] || { echo "Missing $CMA_TEMPLATE. See docs/cma-bundle.md." >&2; exit 1; }
  # The template is large, so it is uploaded through the artifacts bucket (--s3-bucket).
  cfn_deploy "$S_CMA" "$CMA_TEMPLATE" --capabilities CAPABILITY_IAM CAPABILITY_NAMED_IAM \
    --s3-bucket "$(out "$S_ART" Bucket)" --s3-prefix cfn-templates --parameter-overrides \
    "S3Bucket=$(out "$S_OUT" SessionsBucket)" "ImageUri=$1" "GatewayArn=$(json_get "$OUTPUTS_JSON" gatewayArn)" \
    "RepositoryName=$PREFIX-cma-tool-runner" "RuntimeName=${PREFIX}_cma_tool_runner" \
    "SessionRoleName=$PREFIX-ClaudeManagedAgentsSessionRole"
}

# The CMA template creates its own ECR repository and the runtime must pull from it, so the order is:
# cma-base (roles and repository, no runtime), image-cma (CodeBuild pushes into that repository), build-cma, cma-runtime.
if step_selected cma-base; then
  CUR=""
  if stack_exists "$S_CMA"; then CUR=$(aws cloudformation describe-stacks --stack-name "$S_CMA" \
    --query "Stacks[0].Parameters[?ParameterKey=='ImageUri'].ParameterValue | [0]" --output text); [ "$CUR" = None ] && CUR=""; fi
  cma_deploy "$CUR"
fi

for H in claude-code cma; do
  if step_selected "image-$H"; then
    EXISTING=""
    if [ "$H" = cma ]; then EXISTING=$(out "$S_CMA" RepositoryUri); EXISTING="${EXISTING##*/}"; fi
    cfn_deploy "$(stack_name "image-$H")" infra/image-build.yaml --capabilities CAPABILITY_IAM \
      --parameter-overrides "Prefix=$PREFIX" "Harness=$H" "ArtifactBucket=$(out "$S_ART" Bucket)" "ProjectDir=$PROJECT_DIR" \
      "ExistingRepositoryName=$EXISTING"
  fi
  if step_selected "build-$H"; then
    bash "$ROOT/infra/build-image.sh" "$H" "$TAG"
  fi
done

if step_selected claude-code-runtime; then
  IMG=$(json_get "$IMAGES_JSON" claude-code)
  [ -n "$IMG" ] || { echo "No claude-code image recorded. Run the build-claude-code step first." >&2; exit 1; }
  # The agent reaches the data tools through the gateway when there is one, so the gateway's policies apply to the agent too.
  GW_URL=$(json_get "$OUTPUTS_JSON" gatewayUrl)
  if [ -n "${AGENT_MCP_URL:-}" ]; then TICKET="$AGENT_MCP_URL"
  elif [ -n "$GW_URL" ]; then TICKET="${GW_URL%/}/tickets/mcp"
  else TICKET="$(json_get "$OUTPUTS_JSON" ticketMcpUrl)"; fi
  cfn_deploy "$S_CC" infra/claude-code-runtime.yaml --capabilities CAPABILITY_IAM --parameter-overrides \
    "Prefix=$PREFIX" "ImageUri=$IMG" "RepositoryArn=$(out "$(stack_name image-claude-code)" RepositoryArn)" \
    "DiscoveryUrl=$(out "$S_ID" IssuerDiscoveryUrl)" "AllowedClients=$(out "$S_ID" ClientId)" \
    "OutputsBucket=$(out "$S_OUT" SessionsBucket)" "ModelId=$MODEL_ID" "TicketMcpUrl=$TICKET"
fi

if step_selected cma-runtime; then
  IMG=$(json_get "$IMAGES_JSON" cma)
  [ -n "$IMG" ] || { echo "No cma image recorded. Run the build-cma step first." >&2; exit 1; }
  cma_deploy "$IMG"
fi

# outputs.json: values this script owns are re-read from the stacks; gatewayArn, gatewayUrl and ticketMcpUrl are
# kept from the previous file because the gateway script writes them. A stack that does not exist leaves "".
CMA_RUNTIME_KEY="${CMA_RUNTIME_ARN_KEY:-RuntimeArn}"
CMA_ROLE_KEY="${CMA_SESSION_ROLE_ARN_KEY:-SessionRoleArn}"
python3 - "$OUTPUTS_JSON" <<PY
import json, os, sys
path = sys.argv[1]
try:
    old = json.load(open(path))
except (OSError, ValueError):
    old = {}
new = {
    "region": "$AWS_REGION",
    "prefix": "$PREFIX",
    "userPoolId": "$(out "$S_ID" UserPoolId)",
    "clientId": "$(out "$S_ID" ClientId)",
    "issuerDiscoveryUrl": "$(out "$S_ID" IssuerDiscoveryUrl)",
    "sessionsBucket": "$(out "$S_OUT" SessionsBucket)",
    "siteUrl": "$(out "$S_OUT" SiteUrl)",
    "claudeCodeRuntimeArn": "$(out "$S_CC" RuntimeArn)",
    "cmaRuntimeArn": "$(out "$S_CMA" "$CMA_RUNTIME_KEY")",
    "cmaSessionRoleArn": "$(out "$S_CMA" "$CMA_ROLE_KEY")",
}
for k in ("gatewayArn", "gatewayUrl", "ticketMcpUrl"):
    new[k] = old.get(k, "")
with open(path, "w") as f:
    json.dump(new, f, indent=2)
    f.write("\n")
PY
echo "wrote .deploy/outputs.json"
