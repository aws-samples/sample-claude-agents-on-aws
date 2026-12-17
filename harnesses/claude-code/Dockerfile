# Claude Code harness image. Build context: the repository root, with PROJECT_DIR set to the project folder
# (default examples/ticket-canvas). Built in AWS CodeBuild (ARM), so no local Docker is needed; see infra/.
FROM --platform=linux/arm64 public.ecr.aws/docker/library/python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64

ARG NODE_MAJOR=22
ARG CLAUDE_CODE_VERSION=2.1.312
ARG PROJECT_DIR=examples/ticket-canvas

# apt-get upgrade takes Debian's security fixes on top of the pinned base image. git is not installed: the agent works
# in a plain folder, and git pulls in curl, krb5 and perl with their own advisories.
RUN apt-get update && apt-get upgrade -y \
 && apt-get install -y --no-install-recommends ca-certificates curl gnupg ripgrep \
 && curl -fsSL https://deb.nodesource.com/setup_${NODE_MAJOR}.x | bash - \
 && apt-get install -y --no-install-recommends nodejs \
 && npm install -g "@anthropic-ai/claude-code@${CLAUDE_CODE_VERSION}" \
 && apt-get purge -y curl gnupg && apt-get autoremove -y && rm -rf /var/lib/apt/lists/*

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

# npm is needed only to install the CLI and the project's packages. Remove it from the runtime image so its bundled
# modules (tar, cross-spawn, ...) are not shipped. Node itself stays: the CLI and the project check run on it.
RUN rm -rf /usr/lib/node_modules/npm /usr/lib/node_modules/corepack /usr/bin/npm /usr/bin/npx /usr/bin/corepack \
 && node --version

ENV PYTHONPATH=/opt/agent AGENT_MANIFEST=/opt/project/agent.yaml
WORKDIR /mnt/workspace
USER agent
CMD ["python", "/opt/agent/app.py"]
