# Claude Code harness image. Build context: the repository root, with PROJECT_DIR set to the project folder
# (default examples/ticket-canvas). Built in AWS CodeBuild (ARM), so no local Docker is needed; see infra/.
FROM --platform=linux/arm64 public.ecr.aws/docker/library/python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64

ARG NODE_VERSION=22.21.1
ARG CLAUDE_CODE_VERSION=2.1.312
ARG PROJECT_DIR=examples/ticket-canvas

# apt-get upgrade takes Debian's security fixes on top of the pinned base image. Node comes from the official tarball
# (as in the Managed Agents image), not a distribution package, so no system Python or extra libraries come with it.
# git is not installed: the agent works in a plain folder.
RUN apt-get update && apt-get upgrade -y \
 && apt-get install -y --no-install-recommends ca-certificates curl xz-utils ripgrep \
 && curl -fsSL "https://nodejs.org/dist/v${NODE_VERSION}/node-v${NODE_VERSION}-linux-arm64.tar.xz" | tar -xJ -C /usr/local --strip-components=1 \
 && npm install -g "@anthropic-ai/claude-code@${CLAUDE_CODE_VERSION}" \
 && apt-get purge -y curl xz-utils && apt-get autoremove -y && rm -rf /var/lib/apt/lists/* /root/.npm

COPY harnesses/claude-code/requirements.txt /opt/agent/requirements.txt
RUN pip install --no-cache-dir -r /opt/agent/requirements.txt
COPY src/agentpub /opt/agent/agentpub

# The project folder, owned by root: the agent can read it but not change it. The project's own check must pass at build time.
COPY ${PROJECT_DIR}/ /opt/project/
WORKDIR /opt/project
RUN chmod -R a+rX . && chmod 755 bin/*.sh 2>/dev/null; \
    if [ -f package.json ]; then npm ci --no-audit --no-fund; fi; \
    node scripts/check.mjs

RUN useradd -m -u 10001 agent && mkdir -p /mnt/workspace /mnt/outputs /home/agent/.claude/skills /opt/agent \
 && chown agent /mnt/workspace /mnt/outputs
COPY --chown=root:root ${PROJECT_DIR}/skills/ /home/agent/.claude/skills/
COPY harnesses/claude-code/app.py /opt/agent/app.py
# Manifest of every project file's SHA-256, so a session can prove it runs the same files (still in /opt/project).
RUN find . -type f -not -path './node_modules/*' | sort | xargs sha256sum > /opt/agent/files.sha256

# npm and pip are needed only to install the CLI, the Python packages and the project's packages. Remove them from the runtime image so their bundled
# modules (tar, cross-spawn, ...) are not shipped. Node itself stays: the CLI and the project check run on it.
RUN rm -rf /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/corepack /usr/local/bin/npm /usr/local/bin/npx /usr/local/bin/corepack \
 && python -m pip uninstall -y pip \
 && node --version && python -c "import bedrock_agentcore, yaml, boto3"

ENV PYTHONPATH=/opt/agent AGENT_MANIFEST=/opt/project/agent.yaml
WORKDIR /mnt/workspace
USER agent
CMD ["python", "/opt/agent/app.py"]
