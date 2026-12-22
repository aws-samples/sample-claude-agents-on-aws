#!/usr/bin/env bash
# Build and push a harness image with CodeBuild (ARM, no local Docker needed).
# Usage: infra/build-image.sh <claude-code|cma> <tag>
# Needs the artifacts stack and the image stack for the harness (infra/deploy.sh creates both).
# Env: AWS_REGION (required), AWS_PROFILE, PREFIX (default agentpub), PROJECT_DIR (default examples/ticket-canvas).
# The full image URI is written to .deploy/images.json; the terminal shows only the repository name and tag.
set -euo pipefail
HARNESS="${1:?usage: build-image.sh <claude-code|cma> <tag>}"
TAG="${2:?usage: build-image.sh <claude-code|cma> <tag>}"
case "$HARNESS" in claude-code | cma) ;; *) echo "harness must be claude-code or cma" >&2; exit 2 ;; esac
[[ "$TAG" =~ ^[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}$ ]] || { echo "invalid image tag" >&2; exit 2; }

# shellcheck source=infra/_common.sh
source "$(dirname "${BASH_SOURCE[0]}")/_common.sh"
cd "$ROOT"
PROJECT_DIR="${PROJECT_DIR:-examples/ticket-canvas}"
case "$PROJECT_DIR" in /* | *..*) echo "PROJECT_DIR must be a relative path inside the repository" >&2; exit 2 ;; esac
[ -d "$PROJECT_DIR" ] || { echo "PROJECT_DIR not found: $PROJECT_DIR" >&2; exit 2; }

ART=$(out "$(stack_name artifacts)" Bucket)
IMG_STACK=$(stack_name "image-$HARNESS")
REPO=$(out "$IMG_STACK" RepositoryUri)
PROJECT=$(out "$IMG_STACK" ProjectName)
REPO_NAME=$(out "$IMG_STACK" RepositoryName)
if [ -z "$ART" ] || [ -z "$REPO" ] || [ -z "$PROJECT" ]; then
  echo "Missing stack outputs. Deploy first: infra/deploy.sh --only artifacts image-$HARNESS" >&2
  exit 1
fi

# The repository's tags are immutable. A tag that already exists is reused as it is: build from a changed tree under a new tag.
if aws ecr describe-images --repository-name "$REPO_NAME" --image-ids "imageTag=$TAG" >/dev/null 2>&1; then
  json_set "$IMAGES_JSON" "$HARNESS" "$REPO:$TAG"
  echo "image $PREFIX-$HARNESS:$TAG already exists and tags are immutable; reusing it. Use a new tag to rebuild." >&2
  exit 0
fi

CTX=$(mktemp -d)
trap 'rm -rf "$CTX"' EXIT
mkdir -p "$CTX/$(dirname "$PROJECT_DIR")"
cp -R "$PROJECT_DIR" "$CTX/$PROJECT_DIR"
mkdir -p "$CTX/harnesses/$HARNESS"
# Build files generated from the project's agent.yaml: its checks, the per-session workspace setup and its skills folder.
[ -f "$PROJECT_DIR/agent.yaml" ] || { echo "$PROJECT_DIR has no agent.yaml. Run: python -m agentpub init $PROJECT_DIR --write" >&2; exit 2; }
if command -v uv >/dev/null 2>&1; then
  PYTHONPATH="$ROOT/src" uv run --quiet --with pyyaml==6.0.5 python -m agentpub stage "$PROJECT_DIR" "$CTX/agentpub-build" >&2
else
  PYTHONPATH="$ROOT/src" python3 -m agentpub stage "$PROJECT_DIR" "$CTX/agentpub-build" >&2
fi
if [ "$HARNESS" = claude-code ]; then
  cp -R src "$CTX/src"
  cp harnesses/claude-code/Dockerfile harnesses/claude-code/app.py harnesses/claude-code/requirements.txt "$CTX/harnesses/claude-code/"
else
  B=harnesses/cma/bundle/tool-runner
  if [ ! -d "$B" ]; then
    echo "The tool runner bundle is missing at $B. See docs/cma-bundle.md." >&2
    exit 1
  fi
  cp harnesses/cma/Dockerfile "$CTX/harnesses/cma/"
  # Build context named "bundle" in the Dockerfile: the runner binary and the staged mount-s3 files.
  # Layout follows the prototype's use of the bundle; check it against your bundle version (docs/cma-bundle.md).
  mkdir -p "$CTX/bundle-ctx"
  cp "$B/bin/cma-tool-runner-linux-arm64" "$CTX/bundle-ctx/cma-tool-runner"
  for f in LICENSE NOTICE THIRD-PARTY-NOTICES; do [ -f "$B/$f" ] && cp "$B/$f" "$CTX/bundle-ctx/"; done
  BUNDLE_ABS="$(cd "$B" && pwd)"
  (cd "$CTX/bundle-ctx" && python3 -I "$BUNDLE_ABS/image/stage-mountpoint.py" . >/dev/null)
fi
find "$CTX" \( -name node_modules -o -name __pycache__ -o -name dist \) -prune -exec rm -rf {} + 2>/dev/null || true
(cd "$CTX" && zip -qr ctx.zip . -x ctx.zip)
KEY="image-context/$HARNESS-$TAG.zip"
aws s3 cp --quiet "$CTX/ctx.zip" "s3://$ART/$KEY"

ID=$(aws codebuild start-build --project-name "$PROJECT" --query build.id --output text \
  --environment-variables-override "name=CONTEXT_BUCKET,value=$ART" "name=CONTEXT_KEY,value=$KEY" \
  "name=IMAGE_TAG,value=$TAG" "name=PROJECT_DIR,value=$PROJECT_DIR")
echo "codebuild: started $PROJECT" >&2
while :; do
  S=$(aws codebuild batch-get-builds --ids "$ID" --query "builds[0].buildStatus" --output text)
  [ "$S" != IN_PROGRESS ] && break
  sleep 15
done
if [ "$S" != SUCCEEDED ]; then
  echo "codebuild: $S" >&2
  G=$(aws codebuild batch-get-builds --ids "$ID" --query "builds[0].logs.[groupName,streamName]" --output text)
  aws logs get-log-events --log-group-name "$(cut -f1 <<<"$G")" --log-stream-name "$(cut -f2 <<<"$G")" \
    --limit 60 --query "events[].message" --output text 2>&1 | redact >&2
  exit 1
fi
json_set "$IMAGES_JSON" "$HARNESS" "$REPO:$TAG"
echo "image pushed: $PREFIX-$HARNESS:$TAG (URI recorded in .deploy/images.json)"
