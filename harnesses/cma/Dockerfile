# Tool runner image for Claude Managed Agents on AgentCore Runtime: the AWS CMA tool runner plus Node and the project.
#
# The tool runner bundle (claude-managed-agents-tool-runner.zip) is AWS's, and is not redistributed here. Download it
# per docs/cma-bundle.md into harnesses/cma/bundle/ and build with that folder as extra context:
#   docker buildx build --platform linux/arm64 -f harnesses/cma/Dockerfile \
#     --build-context bundle=harnesses/cma/bundle/tool-runner --build-arg PROJECT_DIR=examples/ticket-canvas .
# Use CodeBuild (infra/) if you have no local Docker. File names inside the bundle follow its own Dockerfile.s3-mounts;
# adjust the three COPY lines below if a later bundle renames them.
# Same base image and digest as the AWS bundle's Dockerfile.s3-mounts (the tool runner binary is built against it).
FROM --platform=linux/arm64 public.ecr.aws/docker/library/debian:bookworm-20261104-slim@sha256:734a72b3d6142a71993b4bc580ca01d8ca687f77a2c422d96a961d3376b179bc

ARG NODE_VERSION=22.21.1
ARG PROJECT_DIR=examples/ticket-canvas
# apt-get upgrade takes Debian's security fixes on top of the base image AWS pins (same bookworm release, same glibc ABI).
RUN apt-get update && apt-get upgrade -y \
 && apt-get install -y --no-install-recommends ca-certificates curl xz-utils ripgrep \
 && curl -fsSL "https://nodejs.org/dist/v${NODE_VERSION}/node-v${NODE_VERSION}-linux-arm64.tar.xz" | tar -xJ -C /usr/local --strip-components=1 \
 && apt-get purge -y curl xz-utils && apt-get autoremove -y && rm -rf /var/lib/apt/lists/*

COPY --from=public.ecr.aws/amazonlinux/amazonlinux:2023 /etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem /etc/ssl/certs/ca-certificates.crt
COPY --from=bundle --chmod=755 cma-tool-runner /opt/cma/bin/cma-tool-runner
COPY --from=bundle --chmod=755 mountpoint/mount-s3 /usr/local/bin/mount-s3
COPY --from=bundle --chmod=644 mountpoint/libfuse.so.2 /usr/lib/aarch64-linux-gnu/libfuse.so.2

# The project, owned by root; tools run as nobody (65534), so a session can read the model files but not edit them.
COPY ${PROJECT_DIR}/ /opt/project/
WORKDIR /opt/project
RUN chmod -R a+rX . && chmod 755 bin/*.sh 2>/dev/null; \
    if [ -f package.json ]; then npm ci --no-audit --no-fund; fi; \
    node scripts/check.mjs
RUN mkdir -p /mnt/workspace /workspace && chown 65534:65534 /mnt/workspace /workspace \
 && rm -rf /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/corepack /usr/local/bin/npm /usr/local/bin/npx /usr/local/bin/corepack \
 && node --version   # npm is not needed at run time; removing it drops its bundled modules from the image

ENV CMA_TOOL_RUNNER_BIND=0.0.0.0:8080 HOME=/workspace npm_config_cache=/tmp/npm-cache PROJECT_DIR=/opt/project
USER 0:0
WORKDIR /workspace
EXPOSE 8080
ENTRYPOINT ["/opt/cma/bin/cma-tool-runner", "agentcore", "--tool-user=65534:65534"]
